output "ingest_url" {
  description = "Публічна адреса приймача (INGEST_URL для емулятора)"
  value       = aws_api_gateway_stage.v1.invoke_url
}

output "api_key" {
  description = "Ключ для заголовка x-api-key: terraform output -raw api_key"
  value       = aws_api_gateway_api_key.emulator.value
  sensitive   = true
}

output "queue_url" {
  value = aws_sqs_queue.measurements.url
}

output "dlq_url" {
  value = aws_sqs_queue.dlq.url
}

output "raw_table" {
  value = aws_dynamodb_table.raw.name
}

output "images_bucket" {
  value = aws_s3_bucket.images.bucket
}

output "migration_result" {
  value = jsondecode(aws_lambda_invocation.migrate.result)
}

output "db_endpoint" {
  value = aws_db_instance.main.address
}
