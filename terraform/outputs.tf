output "public_url" {
  description = "Публічна адреса API (ALB)"
  value       = "http://${aws_lb.main.dns_name}"
}

output "swagger_url" {
  value = "http://${aws_lb.main.dns_name}/apidocs/"
}

output "ecr_repository_url" {
  value = aws_ecr_repository.app.repository_url
}

output "ecs_cluster" {
  value = aws_ecs_cluster.main.name
}

output "ecs_service" {
  value = aws_ecs_service.app.name
}

output "ecs_worker_service" {
  value = aws_ecs_service.worker.name
}

output "github_deploy_role_arn" {
  description = "Записати у змінну репозиторію AWS_DEPLOY_ROLE_ARN (Settings → Variables)"
  value       = aws_iam_role.github_deploy.arn
}

output "dashboard_url" {
  value = "https://${var.aws_region}.console.aws.amazon.com/cloudwatch/home?region=${var.aws_region}#dashboards/dashboard/${aws_cloudwatch_dashboard.main.dashboard_name}"
}

output "rds_endpoint" {
  value = aws_db_instance.main.address
}

output "app_secret_arn" {
  description = "Пароль адміністратора API: aws secretsmanager get-secret-value --secret-id <arn>"
  value       = aws_secretsmanager_secret.app.arn
}

output "sns_topic_arn" {
  value = aws_sns_topic.alerts.arn
}
