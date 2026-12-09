# Секрети застосунку (JWT-ключ і пароль адміністратора API) генеруються Terraform
# і зберігаються в AWS Secrets Manager. ECS передає їх у контейнер як змінні
# середовища на старті задачі; у task definition і в образі є лише ARN секрету.

resource "random_password" "jwt_secret" {
  length  = 48
  special = false
}

resource "random_password" "admin_password" {
  length  = 20
  special = false
}

resource "aws_secretsmanager_secret" "app" {
  name                    = "${local.name}/app"
  description             = "JWT signing key and API admin password"
  recovery_window_in_days = 0 # щоб terraform destroy видаляв секрет одразу
}

resource "aws_secretsmanager_secret_version" "app" {
  secret_id = aws_secretsmanager_secret.app.id
  secret_string = jsonencode({
    jwt_secret     = random_password.jwt_secret.result
    admin_password = random_password.admin_password.result
  })
}
