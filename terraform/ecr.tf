# Приватний реєстр образів (Lab 1, завдання 2)
resource "aws_ecr_repository" "app" {
  name                 = "${local.name}-api"
  image_tag_mutability = "IMMUTABLE" # тег = хеш коміту, перезаписувати не можна
  force_delete         = true        # щоб terraform destroy прибирав репозиторій разом з образами

  image_scanning_configuration { scan_on_push = true }
  encryption_configuration { encryption_type = "AES256" }
}

resource "aws_ecr_lifecycle_policy" "app" {
  repository = aws_ecr_repository.app.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Keep last 30 images"
      selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 30 }
      action       = { type = "expire" }
    }]
  })
}
