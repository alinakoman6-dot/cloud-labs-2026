terraform {
  required_version = ">= 1.10"
  required_providers {
    aws     = { source = "hashicorp/aws", version = "~> 6.0" }
    random  = { source = "hashicorp/random", version = "~> 3.6" }
    archive = { source = "hashicorp/archive", version = "~> 2.7" }
  }
  # terraform init -backend-config="bucket=<state_bucket зі стеку bootstrap>"
  backend "s3" {
    key          = "lab3/terraform.tfstate"
    region       = "eu-central-1"
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = var.aws_region
  default_tags {
    tags = { Project = "cloud-labs-2026", Stack = "lab3-iot", ManagedBy = "terraform" }
  }
}

data "aws_caller_identity" "current" {}
data "aws_availability_zones" "available" { state = "available" }

locals {
  name       = "iot"
  azs        = slice(data.aws_availability_zones.available.names, 0, 2)
  account_id = data.aws_caller_identity.current.account_id
  build_dir  = "${path.module}/../functions/build"
}

variable "aws_region" {
  type    = string
  default = "eu-central-1"
}

variable "alert_email" {
  type        = string
  description = "Email для сповіщення про повідомлення в DLQ"
}

variable "processor_max_concurrency" {
  type        = number
  description = "Максимум одночасних екземплярів функції обробки (= максимум з'єднань до БД від неї)"
  default     = 5
}
