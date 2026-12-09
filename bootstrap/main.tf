# Bootstrap — перше, що створюється в акаунті (виконується один раз):
#   1. бюджет зі сповіщенням на email (вимога: «перше, що робиться в акаунті»);
#   2. S3-бакет для Terraform state основних стеків (lab1-2, lab3).
# State самого bootstrap — локальний (bootstrap/terraform.tfstate, у .gitignore):
# це класична проблема «курки та яйця» — бакета для state ще не існує.

terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 6.0" }
  }
}

provider "aws" {
  region = var.aws_region
  default_tags { tags = { Project = "cloud-labs-2026", Stack = "bootstrap", ManagedBy = "terraform" } }
}

variable "aws_region" {
  type    = string
  default = "eu-central-1"
}

variable "alert_email" {
  type        = string
  description = "Email для сповіщень бюджету"
}

variable "monthly_budget_usd" {
  type    = number
  default = 15
}

data "aws_caller_identity" "current" {}

# ---------------- Бюджет ----------------
resource "aws_budgets_budget" "monthly" {
  name         = "cloud-labs-2026-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.monthly_budget_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  dynamic "notification" {
    for_each = [50, 80, 100]
    content {
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value
      threshold_type             = "PERCENTAGE"
      notification_type          = "ACTUAL"
      subscriber_email_addresses = [var.alert_email]
    }
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_email_addresses = [var.alert_email]
  }
}

# ---------------- Бакет для Terraform state ----------------
resource "aws_s3_bucket" "tfstate" {
  bucket        = "tfstate-${data.aws_caller_identity.current.account_id}-cloud-labs"
  force_destroy = true
}

resource "aws_s3_bucket_versioning" "tfstate" {
  bucket = aws_s3_bucket.tfstate.id
  versioning_configuration { status = "Enabled" }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "tfstate" {
  bucket = aws_s3_bucket.tfstate.id
  rule {
    apply_server_side_encryption_by_default { sse_algorithm = "AES256" }
  }
}

resource "aws_s3_bucket_public_access_block" "tfstate" {
  bucket                  = aws_s3_bucket.tfstate.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

output "state_bucket" {
  value = aws_s3_bucket.tfstate.bucket
}

output "budget_name" {
  value = aws_budgets_budget.monthly.name
}
