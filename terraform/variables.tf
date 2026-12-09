variable "aws_region" {
  type    = string
  default = "eu-central-1"
}

variable "project_name" {
  type    = string
  default = "kindergarten"
}

variable "alert_email" {
  type        = string
  description = "Email для сповіщень CloudWatch (SNS). Після apply треба підтвердити підписку з листа."
}

variable "github_repo" {
  type        = string
  description = "Репозиторій GitHub у форматі owner/name, якому дозволено деплой через OIDC"
  default     = "alinakoman6-dot/cloud-labs-2026"
}

variable "github_immutable_sub_prefix" {
  type        = string
  description = "Префікс OIDC subject з ID: gh api repos/<owner>/<repo>/actions/oidc/customization/sub --jq .sub_claim_prefix"
  default     = "repo:alinakoman6-dot@333127692/cloud-labs-2026@1489891379"
}

variable "create_github_oidc_provider" {
  type        = bool
  description = "false, якщо OIDC-провайдер token.actions.githubusercontent.com уже існує в акаунті"
  default     = true
}

variable "image_tag" {
  type        = string
  description = "Тег образу в ECR (хеш коміту). Скрипт scripts/tf.sh підставляє тег, який зараз працює в ECS."
  default     = "bootstrap"
}

# ---- Lab 2: масштабування ----
variable "app_min_capacity" {
  type    = number
  default = 1
}

variable "app_max_capacity" {
  type    = number
  default = 4
}

variable "cpu_target_percent" {
  type    = number
  default = 60
}

variable "scale_out_cooldown" {
  type    = number
  default = 60
}

variable "scale_in_cooldown" {
  type    = number
  default = 300
}

# ---- Lab 2, бонус 8: масштабування за розкладом ----
variable "enable_scheduled_scaling" {
  type    = bool
  default = false
}

variable "schedule_day_cron" {
  type    = string
  default = "cron(0 8 * * ? *)" # 08:00 за Києвом — удень мінімум 2 екземпляри
}

variable "schedule_night_cron" {
  type    = string
  default = "cron(0 22 * * ? *)" # 22:00 за Києвом — уночі мінімум 1 екземпляр
}

# ---- Lab 2, завдання 5: кеш ----
variable "cache_ttl_seconds" {
  type    = number
  default = 45
}
