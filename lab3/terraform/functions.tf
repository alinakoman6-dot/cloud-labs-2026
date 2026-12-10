# ---------------- Пакети функцій (каталоги збирає ../functions/build.sh) ----------------
data "archive_file" "fn" {
  for_each    = toset(["processor", "history", "upload_url", "migrate"])
  type        = "zip"
  source_dir  = "${local.build_dir}/${each.key}"
  output_path = "${path.module}/.dist/${each.key}.zip"
}

locals {
  # Пароля бази в змінних середовища немає: processor і history входять через IAM-автентифікацію RDS
  # (короткоживучий токен, підписаний роллю функції), migrate отримує пароль адміністратора в тілі виклику.
  db_env = {
    DB_HOST = aws_db_instance.main.address
    DB_PORT = tostring(aws_db_instance.main.port)
    DB_NAME = aws_db_instance.main.db_name
  }
  db_user_arn = "arn:aws:rds-db:${var.aws_region}:${local.account_id}:dbuser:${aws_db_instance.main.resource_id}"
}

data "aws_iam_policy_document" "lambda_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

# ---------------- Ролі (найменші привілеї: кожна функція — своя роль) ----------------
resource "aws_iam_role" "processor" {
  name               = "${local.name}-processor"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

resource "aws_iam_role_policy_attachment" "processor_vpc" {
  role       = aws_iam_role.processor.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaVPCAccessExecutionRole"
}

resource "aws_iam_role_policy" "processor" {
  name = "queue-and-raw-table"
  role = aws_iam_role.processor.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes", "sqs:ChangeMessageVisibility"],
      Resource = aws_sqs_queue.measurements.arn },
      { Effect = "Allow", Action = ["dynamodb:PutItem"], Resource = aws_dynamodb_table.raw.arn },
      # вхід у PostgreSQL IAM-токеном лише як користувач iot_writer
      { Effect = "Allow", Action = ["rds-db:connect"], Resource = "${local.db_user_arn}/iot_writer" },
    ]
  })
}

resource "aws_iam_role" "history" {
  name               = "${local.name}-history"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

resource "aws_iam_role_policy_attachment" "history_vpc" {
  role       = aws_iam_role.history.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaVPCAccessExecutionRole"
}

resource "aws_iam_role_policy" "history" {
  name = "read-raw-and-images"
  role = aws_iam_role.history.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["dynamodb:Query"], Resource = aws_dynamodb_table.raw.arn },
      # підписаний URL діє з правами того, хто його підписав, — тому роль має право читати знімки
      { Effect = "Allow", Action = ["s3:GetObject"], Resource = "${aws_s3_bucket.images.arn}/camera/*" },
      # вхід у PostgreSQL IAM-токеном лише як користувач iot_reader (тільки читання)
      { Effect = "Allow", Action = ["rds-db:connect"], Resource = "${local.db_user_arn}/iot_reader" },
    ]
  })
}

resource "aws_iam_role" "upload_url" {
  name               = "${local.name}-upload-url"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

resource "aws_iam_role_policy_attachment" "upload_url_logs" {
  role       = aws_iam_role.upload_url.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

resource "aws_iam_role_policy" "upload_url" {
  name = "put-camera-images"
  role = aws_iam_role.upload_url.id
  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = ["s3:PutObject"], Resource = "${aws_s3_bucket.images.arn}/camera/*" }]
  })
}

resource "aws_iam_role" "migrate" {
  name               = "${local.name}-migrate"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

resource "aws_iam_role_policy_attachment" "migrate_vpc" {
  role       = aws_iam_role.migrate.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaVPCAccessExecutionRole"
}

# ---------------- Логи ----------------
resource "aws_cloudwatch_log_group" "fn" {
  for_each          = toset(["processor", "history", "upload-url", "migrate"])
  name              = "/aws/lambda/${local.name}-${each.key}"
  retention_in_days = 14
}

# ---------------- Функції ----------------
resource "aws_lambda_function" "processor" {
  function_name    = "${local.name}-processor"
  description      = "SQS -> dispatch by sensor_type -> PostgreSQL + DynamoDB"
  role             = aws_iam_role.processor.arn
  runtime          = "python3.12"
  handler          = "handler.handler"
  filename         = data.archive_file.fn["processor"].output_path
  source_code_hash = data.archive_file.fn["processor"].output_base64sha256
  timeout          = 20
  memory_size      = 256

  vpc_config {
    subnet_ids         = aws_subnet.private[*].id
    security_group_ids = [aws_security_group.lambda.id]
  }
  environment {
    variables = merge(local.db_env, { DB_USER = "iot_writer", RAW_TABLE = aws_dynamodb_table.raw.name })
  }
  # користувач iot_writer створюється функцією migrate
  depends_on = [aws_cloudwatch_log_group.fn, aws_iam_role_policy_attachment.processor_vpc, aws_lambda_invocation.migrate]
}

# Тригер: нові повідомлення в черзі
resource "aws_lambda_event_source_mapping" "processor" {
  event_source_arn                   = aws_sqs_queue.measurements.arn
  function_name                      = aws_lambda_function.processor.arn
  batch_size                         = 10 # скільки повідомлень отримує один виклик
  maximum_batching_window_in_seconds = 1
  function_response_types            = ["ReportBatchItemFailures"] # повторюються лише невдалі повідомлення пачки

  scaling_config {
    maximum_concurrency = var.processor_max_concurrency # обмежує одночасні з'єднання до БД
  }
  depends_on = [aws_lambda_invocation.migrate]
}

resource "aws_lambda_function" "history" {
  function_name    = "${local.name}-history"
  description      = "GET /sensors/{sensor_id}/history"
  role             = aws_iam_role.history.arn
  runtime          = "python3.12"
  handler          = "handler.handler"
  filename         = data.archive_file.fn["history"].output_path
  source_code_hash = data.archive_file.fn["history"].output_base64sha256
  timeout          = 10
  memory_size      = 256

  vpc_config {
    subnet_ids         = aws_subnet.private[*].id
    security_group_ids = [aws_security_group.lambda.id]
  }
  environment {
    variables = merge(local.db_env, {
      DB_USER          = "iot_reader"
      RAW_TABLE        = aws_dynamodb_table.raw.name
      IMAGES_BUCKET    = aws_s3_bucket.images.bucket
      DOWNLOAD_URL_TTL = "600"
    })
  }
  depends_on = [aws_cloudwatch_log_group.fn, aws_iam_role_policy_attachment.history_vpc, aws_lambda_invocation.migrate]
}

resource "aws_lambda_function" "upload_url" {
  function_name    = "${local.name}-upload-url"
  description      = "POST /camera/upload-url -> presigned S3 PUT URL"
  role             = aws_iam_role.upload_url.arn
  runtime          = "python3.12"
  handler          = "handler.handler"
  filename         = data.archive_file.fn["upload_url"].output_path
  source_code_hash = data.archive_file.fn["upload_url"].output_base64sha256
  timeout          = 5
  memory_size      = 128
  environment {
    variables = { IMAGES_BUCKET = aws_s3_bucket.images.bucket, UPLOAD_URL_TTL = "300" }
  }
  depends_on = [aws_cloudwatch_log_group.fn]
}

resource "aws_lambda_function" "migrate" {
  function_name    = "${local.name}-migrate"
  description      = "Creates DB schema (invoked by Terraform)"
  role             = aws_iam_role.migrate.arn
  runtime          = "python3.12"
  handler          = "handler.handler"
  filename         = data.archive_file.fn["migrate"].output_path
  source_code_hash = data.archive_file.fn["migrate"].output_base64sha256
  timeout          = 60
  memory_size      = 128

  vpc_config {
    subnet_ids         = aws_subnet.private[*].id
    security_group_ids = [aws_security_group.lambda.id]
  }
  environment {
    variables = merge(local.db_env, { DB_USER = aws_db_instance.main.username, DB_AUTH = "password" })
  }
  depends_on = [aws_cloudwatch_log_group.fn, aws_iam_role_policy_attachment.migrate_vpc]
}

# Схема БД створюється під час apply (і перезапускається при зміні schema.sql)
# Пароль адміністратора передається в тілі виклику (у налаштуваннях функції його не видно);
# у state Terraform він і так є, бо Terraform створює RDS.
resource "aws_lambda_invocation" "migrate" {
  function_name = aws_lambda_function.migrate.function_name
  input = jsonencode({
    trigger = sha256(join("", [
      filesha256("${path.module}/../functions/common/schema.sql"),
      filesha256("${path.module}/../functions/migrate/handler.py"),
    ]))
    master_password = random_password.db.result
  })
  depends_on = [aws_db_instance.main]
}
