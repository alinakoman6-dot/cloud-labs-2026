# ---------------- HTTP-приймач: API Gateway (REST API) ----------------
# POST /measurements          -> перевірка x-api-key + JSON-схеми -> напряму в SQS (без функції)
# GET  /sensors/{id}/history  -> Lambda history
# POST /camera/upload-url     -> Lambda upload_url (бонус 7)

resource "aws_api_gateway_rest_api" "iot" {
  name        = "${local.name}-ingest"
  description = "IoT telemetry ingest API"
  endpoint_configuration { types = ["REGIONAL"] }
}

resource "aws_api_gateway_model" "measurement" {
  rest_api_id  = aws_api_gateway_rest_api.iot.id
  name         = "Measurement"
  content_type = "application/json"
  schema = jsonencode({
    "$schema" = "http://json-schema.org/draft-04/schema#"
    title     = "Measurement"
    type      = "object"
    required  = ["sensor_id", "sensor_type", "value", "unit", "location", "measured_at"]
    properties = {
      sensor_id   = { type = "string", minLength = 1, maxLength = 64, pattern = "^[A-Za-z0-9_-]+$" }
      sensor_type = { type = "string", enum = ["temperature", "humidity", "light", "camera"] }
      value       = { type = "number" }
      unit        = { type = "string", minLength = 1, maxLength = 16 }
      location = {
        type     = "object"
        required = ["lat", "lon"]
        properties = {
          lat = { type = "number", minimum = -90, maximum = 90 }
          lon = { type = "number", minimum = -180, maximum = 180 }
        }
        additionalProperties = false
      }
      measured_at = { type = "string", pattern = "^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\\.[0-9]{1,6})?Z$" }
      object_key  = { type = "string", maxLength = 512 }
    }
    additionalProperties = false
  })
}

resource "aws_api_gateway_request_validator" "body" {
  rest_api_id           = aws_api_gateway_rest_api.iot.id
  name                  = "validate-body"
  validate_request_body = true
}

# ---- /measurements ----
resource "aws_api_gateway_resource" "measurements" {
  rest_api_id = aws_api_gateway_rest_api.iot.id
  parent_id   = aws_api_gateway_rest_api.iot.root_resource_id
  path_part   = "measurements"
}

resource "aws_api_gateway_method" "measurements_post" {
  rest_api_id          = aws_api_gateway_rest_api.iot.id
  resource_id          = aws_api_gateway_resource.measurements.id
  http_method          = "POST"
  authorization        = "NONE"
  api_key_required     = true # заголовок x-api-key
  request_validator_id = aws_api_gateway_request_validator.body.id
  request_models       = { "application/json" = aws_api_gateway_model.measurement.name }
}

resource "aws_iam_role" "apigw_sqs" {
  name = "${local.name}-apigw-to-sqs"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = "sts:AssumeRole", Principal = { Service = "apigateway.amazonaws.com" } }]
  })
}

resource "aws_iam_role_policy" "apigw_sqs" {
  name = "send-to-measurements-queue"
  role = aws_iam_role.apigw_sqs.id
  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = "sqs:SendMessage", Resource = aws_sqs_queue.measurements.arn }]
  })
}

resource "aws_api_gateway_integration" "measurements_sqs" {
  rest_api_id             = aws_api_gateway_rest_api.iot.id
  resource_id             = aws_api_gateway_resource.measurements.id
  http_method             = aws_api_gateway_method.measurements_post.http_method
  type                    = "AWS"
  integration_http_method = "POST"
  uri                     = "arn:aws:apigateway:${var.aws_region}:sqs:path/${local.account_id}/${aws_sqs_queue.measurements.name}"
  credentials             = aws_iam_role.apigw_sqs.arn
  passthrough_behavior    = "NEVER"

  request_parameters = {
    "integration.request.header.Content-Type" = "'application/x-www-form-urlencoded'"
    "integration.request.header.Accept"       = "'application/json'"
  }
  # Тіло запиту кладеться в чергу як є; sensor_type — ще й атрибутом повідомлення
  request_templates = {
    "application/json" = join("&", [
      "Action=SendMessage",
      "MessageBody=$util.urlEncode($input.body)",
      "MessageAttribute.1.Name=sensor_type",
      "MessageAttribute.1.Value.DataType=String",
      "MessageAttribute.1.Value.StringValue=$util.urlEncode($input.path('$.sensor_type'))",
      "MessageAttribute.2.Name=request_id",
      "MessageAttribute.2.Value.DataType=String",
      "MessageAttribute.2.Value.StringValue=$context.requestId",
    ])
  }
}

resource "aws_api_gateway_method_response" "measurements_202" {
  rest_api_id     = aws_api_gateway_rest_api.iot.id
  resource_id     = aws_api_gateway_resource.measurements.id
  http_method     = aws_api_gateway_method.measurements_post.http_method
  status_code     = "202"
  response_models = { "application/json" = "Empty" }
}

resource "aws_api_gateway_method_response" "measurements_500" {
  rest_api_id     = aws_api_gateway_rest_api.iot.id
  resource_id     = aws_api_gateway_resource.measurements.id
  http_method     = aws_api_gateway_method.measurements_post.http_method
  status_code     = "500"
  response_models = { "application/json" = "Error" }
}

resource "aws_api_gateway_integration_response" "measurements_202" {
  rest_api_id = aws_api_gateway_rest_api.iot.id
  resource_id = aws_api_gateway_resource.measurements.id
  http_method = aws_api_gateway_method.measurements_post.http_method
  status_code = aws_api_gateway_method_response.measurements_202.status_code
  response_templates = {
    "application/json" = <<-VTL
      {"status": "accepted", "message_id": "$input.path('$.SendMessageResponse.SendMessageResult.MessageId')", "request_id": "$context.requestId"}
    VTL
  }
  depends_on = [aws_api_gateway_integration.measurements_sqs]
}

resource "aws_api_gateway_integration_response" "measurements_500" {
  rest_api_id       = aws_api_gateway_rest_api.iot.id
  resource_id       = aws_api_gateway_resource.measurements.id
  http_method       = aws_api_gateway_method.measurements_post.http_method
  status_code       = aws_api_gateway_method_response.measurements_500.status_code
  selection_pattern = "[45]\\d{2}"
  response_templates = {
    "application/json" = "{\"error\": \"queue_unavailable\", \"request_id\": \"$context.requestId\"}"
  }
  depends_on = [aws_api_gateway_integration.measurements_sqs]
}

# ---- /sensors/{sensor_id}/history ----
resource "aws_api_gateway_resource" "sensors" {
  rest_api_id = aws_api_gateway_rest_api.iot.id
  parent_id   = aws_api_gateway_rest_api.iot.root_resource_id
  path_part   = "sensors"
}

resource "aws_api_gateway_resource" "sensor" {
  rest_api_id = aws_api_gateway_rest_api.iot.id
  parent_id   = aws_api_gateway_resource.sensors.id
  path_part   = "{sensor_id}"
}

resource "aws_api_gateway_resource" "history" {
  rest_api_id = aws_api_gateway_rest_api.iot.id
  parent_id   = aws_api_gateway_resource.sensor.id
  path_part   = "history"
}

resource "aws_api_gateway_method" "history_get" {
  rest_api_id      = aws_api_gateway_rest_api.iot.id
  resource_id      = aws_api_gateway_resource.history.id
  http_method      = "GET"
  authorization    = "NONE"
  api_key_required = true
  request_parameters = {
    "method.request.path.sensor_id"   = true
    "method.request.querystring.from"  = false
    "method.request.querystring.to"    = false
    "method.request.querystring.limit" = false
    "method.request.querystring.source" = false
  }
}

resource "aws_api_gateway_integration" "history" {
  rest_api_id             = aws_api_gateway_rest_api.iot.id
  resource_id             = aws_api_gateway_resource.history.id
  http_method             = aws_api_gateway_method.history_get.http_method
  type                    = "AWS_PROXY"
  integration_http_method = "POST"
  uri                     = aws_lambda_function.history.invoke_arn
}

# ---- /camera/upload-url ----
resource "aws_api_gateway_resource" "camera" {
  rest_api_id = aws_api_gateway_rest_api.iot.id
  parent_id   = aws_api_gateway_rest_api.iot.root_resource_id
  path_part   = "camera"
}

resource "aws_api_gateway_resource" "upload_url" {
  rest_api_id = aws_api_gateway_rest_api.iot.id
  parent_id   = aws_api_gateway_resource.camera.id
  path_part   = "upload-url"
}

resource "aws_api_gateway_method" "upload_url_post" {
  rest_api_id      = aws_api_gateway_rest_api.iot.id
  resource_id      = aws_api_gateway_resource.upload_url.id
  http_method      = "POST"
  authorization    = "NONE"
  api_key_required = true
}

resource "aws_api_gateway_integration" "upload_url" {
  rest_api_id             = aws_api_gateway_rest_api.iot.id
  resource_id             = aws_api_gateway_resource.upload_url.id
  http_method             = aws_api_gateway_method.upload_url_post.http_method
  type                    = "AWS_PROXY"
  integration_http_method = "POST"
  uri                     = aws_lambda_function.upload_url.invoke_arn
}

resource "aws_lambda_permission" "apigw" {
  for_each      = { history = aws_lambda_function.history.function_name, upload_url = aws_lambda_function.upload_url.function_name }
  statement_id  = "AllowApiGatewayInvoke"
  action        = "lambda:InvokeFunction"
  function_name = each.value
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_api_gateway_rest_api.iot.execution_arn}/*/*"
}

# ---- Відповіді шлюзу на помилки: JSON замість стандартних ----
resource "aws_api_gateway_gateway_response" "bad_body" {
  rest_api_id   = aws_api_gateway_rest_api.iot.id
  response_type = "BAD_REQUEST_BODY"
  status_code   = "400"
  response_templates = {
    "application/json" = "{\"error\": \"validation_failed\", \"message\": $context.error.messageString, \"details\": \"$context.error.validationErrorString\", \"request_id\": \"$context.requestId\"}"
  }
}

resource "aws_api_gateway_gateway_response" "forbidden" {
  for_each      = toset(["INVALID_API_KEY", "MISSING_AUTHENTICATION_TOKEN"])
  rest_api_id   = aws_api_gateway_rest_api.iot.id
  response_type = each.key
  status_code   = "403"
  response_templates = {
    "application/json" = "{\"error\": \"forbidden\", \"message\": \"missing or invalid x-api-key (or unknown route)\", \"request_id\": \"$context.requestId\"}"
  }
}

# ---- Розгортання, стадія, ключ API ----
resource "aws_api_gateway_deployment" "iot" {
  rest_api_id = aws_api_gateway_rest_api.iot.id
  triggers = {
    redeploy = sha1(jsonencode([
      aws_api_gateway_model.measurement.schema,
      aws_api_gateway_method.measurements_post,
      aws_api_gateway_integration.measurements_sqs,
      aws_api_gateway_integration_response.measurements_202,
      aws_api_gateway_integration_response.measurements_500,
      aws_api_gateway_method.history_get,
      aws_api_gateway_integration.history,
      aws_api_gateway_method.upload_url_post,
      aws_api_gateway_integration.upload_url,
      aws_api_gateway_gateway_response.bad_body,
      aws_api_gateway_gateway_response.forbidden,
    ]))
  }
  lifecycle { create_before_destroy = true }
}

resource "aws_api_gateway_stage" "v1" {
  rest_api_id   = aws_api_gateway_rest_api.iot.id
  deployment_id = aws_api_gateway_deployment.iot.id
  stage_name    = "v1"
}

resource "aws_api_gateway_method_settings" "all" {
  rest_api_id = aws_api_gateway_rest_api.iot.id
  stage_name  = aws_api_gateway_stage.v1.stage_name
  method_path = "*/*"
  settings {
    metrics_enabled        = true
    throttling_rate_limit  = 300
    throttling_burst_limit = 600
  }
}

resource "random_password" "api_key" {
  length  = 40
  special = false
}

resource "aws_api_gateway_api_key" "emulator" {
  name  = "${local.name}-emulator-key"
  value = random_password.api_key.result
}

resource "aws_api_gateway_usage_plan" "emulator" {
  name = "${local.name}-emulator-plan"
  api_stages {
    api_id = aws_api_gateway_rest_api.iot.id
    stage  = aws_api_gateway_stage.v1.stage_name
  }
  throttle_settings {
    rate_limit  = 300
    burst_limit = 600
  }
  quota_settings {
    limit  = 3000000
    period = "MONTH"
  }
}

resource "aws_api_gateway_usage_plan_key" "emulator" {
  key_id        = aws_api_gateway_api_key.emulator.id
  key_type      = "API_KEY"
  usage_plan_id = aws_api_gateway_usage_plan.emulator.id
}
