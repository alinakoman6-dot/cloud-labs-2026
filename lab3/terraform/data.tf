# ---------------- Реляційна база: Amazon RDS for PostgreSQL (завдання 4) ----------------
resource "random_password" "db" {
  length  = 32
  special = false
}

resource "aws_db_subnet_group" "main" {
  name       = "${local.name}-db-subnets"
  subnet_ids = aws_subnet.private[*].id
}

resource "aws_db_instance" "main" {
  identifier              = "${local.name}-postgres"
  engine                  = "postgres"
  engine_version          = "17"
  instance_class          = "db.t4g.micro"
  allocated_storage       = 20
  storage_type            = "gp3"
  storage_encrypted       = true
  db_name                 = "telemetry"
  username                = "iot_admin"
  password                = random_password.db.result # лише для адміністратора (migrate); функції входять IAM-токеном
  # IAM-автентифікація: processor і history підключаються без пароля (docs/DATA.md)
  iam_database_authentication_enabled = true
  db_subnet_group_name    = aws_db_subnet_group.main.name
  vpc_security_group_ids  = [aws_security_group.db.id]
  publicly_accessible     = false
  multi_az                = false
  backup_retention_period = 1
  skip_final_snapshot     = true
  deletion_protection     = false
  apply_immediately       = true
}

# ---------------- Нереляційна база для сирих даних: DynamoDB (бонус 6) ----------------
resource "aws_dynamodb_table" "raw" {
  name         = "${local.name}-raw-measurements"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "sensor_id"   # ключ розділу
  range_key    = "measured_at" # ключ сортування (ISO 8601 рядок)

  attribute {
    name = "sensor_id"
    type = "S"
  }
  attribute {
    name = "measured_at"
    type = "S"
  }

  ttl {
    attribute_name = "expires_at"
    enabled        = true
  }
}

# ---------------- Об'єктне сховище для знімків камери (бонус 7) ----------------
resource "aws_s3_bucket" "images" {
  bucket        = "${local.name}-camera-images-${local.account_id}"
  force_destroy = true
}

resource "aws_s3_bucket_public_access_block" "images" {
  bucket                  = aws_s3_bucket.images.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "images" {
  bucket = aws_s3_bucket.images.id
  rule {
    apply_server_side_encryption_by_default { sse_algorithm = "AES256" }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "images" {
  bucket = aws_s3_bucket.images.id
  rule {
    id     = "expire-old-images"
    status = "Enabled"
    filter { prefix = "camera/" }
    expiration { days = 30 }
  }
}
