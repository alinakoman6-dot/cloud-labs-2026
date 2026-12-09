# Лабораторна робота 1: розгортання застосунку в AWS

Покроковий звіт за завданнями. Публічна адреса, команди та структура проєкту — у кореневому [README.md](../README.md).

## Передумови

| Вимога | Як виконано |
|---|---|
| Робота від IAM-користувача, а не від root | Усі команди (`terraform`, `aws`) виконувались від IAM-користувача `alina-admin` в AWS CloudShell: `aws sts get-caller-identity` → `arn:aws:iam::960976041713:user/alina-admin` ([знімок](img/lab1/00-iam-identity.jpg)). |
| MFA на root | Увімкнено власницею акаунта (IAM → Security credentials). Перевірка: `aws iam get-account-summary` → `AccountMFAEnabled = 1` ([docs/evidence/00-account.txt](evidence/00-account.txt)). |
| Бюджет зі сповіщенням — перше в акаунті | Стек [`bootstrap/`](../bootstrap/main.tf): `aws_budgets_budget.monthly` ($15/міс, листи при 50 %, 80 %, 100 % фактичних і 100 % прогнозованих витрат). Створюється першим, разом із S3-бакетом для Terraform state. |
| Один репозиторій: код, Dockerfile, Terraform, CI/CD, документи | Цей репозиторій. |
| Секрети не в коді/образі/репозиторії | Пароль RDS генерує і зберігає RDS у Secrets Manager; JWT-ключ і пароль адміністратора API генерує Terraform у Secrets Manager; ECS передає їх у змінні середовища. `.env`, `*.tfvars`, `*.tfstate` — у `.gitignore`. |
| CI/CD через OIDC | `aws_iam_openid_connect_provider.github` + роль `kindergarten-github-deploy`; у GitHub немає жодних ключів AWS. |
| Нічого вручну в консолі | Усі ресурси — у Terraform (`bootstrap/`, `terraform/`, `lab3/terraform/`). Консоль використовувалась лише для перегляду і знімків. Перевірка всіх 17 регіонів скриптом [`scripts/audit_account.sh`](../scripts/audit_account.sh) (лише читання): [docs/evidence/07-account-audit.txt](evidence/07-account-audit.txt). Поза Terraform — лише IAM-користувач `alina-admin`, з-під якого запускається Terraform, і службові об'єкти, які AWS створює сам: секрет `rds!db-…` для пароля RDS, IP-адреси ALB і журнал Container Insights. Журнал Container Insights прибирає `scripts/tf.sh destroy`. |

## 1. Застосунок у контейнері (2 б.)

- **Застосунок** — REST API дитячих садочків на Flask (схема БД з курсу «Бази даних і знань»: `db/01_init.sql`, `db/02_routines.sql`). Ендпоінти — у README і Swagger UI (`/apidocs/`).
- **[`Dockerfile`](../Dockerfile)**:
  - базовий образ із зафіксованою версією `python:3.12.8-slim-bookworm`;
  - `COPY requirements.txt` + `RUN pip install` — окремим шаром **до** копіювання коду, тож зміна коду не перевстановлює залежності;
  - процес працює від непривілейованого користувача `app` (uid 10001): `USER app`;
  - `HEALTHCHECK` на `/health`; версія образу (`APP_VERSION`) = хеш коміту з CI.
- **[`compose.yaml`](../compose.yaml)** піднімає застосунок разом із MySQL 8.4 і Redis однією командою:

  ```bash
  docker compose up --build
  ```

  Файл `.env` не обов'язковий. Без нього діють локальні значення `local-dev-*`, які працюють лише на цьому комп'ютері. Власні паролі можна задати так: `cp .env.example .env`. Хмарні секрети з цими значеннями не пов'язані: їх генерує Terraform у Secrets Manager.

  Дані MySQL лежать в іменованому volume `db_data` і переживають `docker compose down` (видаляються лише `docker compose down -v`). Порт бази назовні не публікується.
- **Перевірка автоматизована** у [`ci.yml`](../.github/workflows/ci.yml): `docker compose up --wait` → створення запису через API → `docker compose down` → `up` → запис на місці → `id -u` у контейнері ≠ 0. Результат запуску: [Actions → ci](https://github.com/alinakoman6-dot/cloud-labs-2026/actions/workflows/ci.yml).

## 2. Розгортання в хмарі через Terraform (3 б.)

Уся інфраструктура — у [`terraform/`](../terraform) і створюється з порожнього акаунта:

```bash
cd bootstrap && terraform init && terraform apply -var alert_email=...   # бюджет + бакет для state (один раз)
cd .. && cp terraform/terraform.tfvars.example terraform/terraform.tfvars  # alert_email
scripts/tf.sh apply                                                      # усе інше
gh workflow run deploy.yml                                               # перший образ (або push у main)
```

| Вимога | Ресурс |
|---|---|
| Приватний реєстр образів | `aws_ecr_repository.app` (`kindergarten-api`, IMMUTABLE теги, сканування при push) |
| Керована SQL-база | `aws_db_instance.main` — RDS for MySQL 8.4, db.t4g.micro, шифрування, бекапи |
| Сервіс запуску контейнера | `aws_ecs_cluster.main` + `aws_ecs_service.app` — ECS Fargate |
| Рядок підключення через змінні середовища | `DB_HOST/DB_PORT/DB_NAME/DB_USER` у `environment`, `DB_PASSWORD` — у `secrets` з Secrets Manager (`ecs.tf`) |
| Публічна адреса | ALB: `terraform output public_url` |
| Пише в керовану базу | `POST /children` → RDS; `GET /health/db` показує версію MySQL на RDS |
| `terraform destroy` прибирає все | `force_delete` для ECR, `recovery_window_in_days = 0` для секретів, `skip_final_snapshot` для RDS, `force_destroy` для Cloud Map |

Схема бази створюється автоматично при першому старті застосунку (`app/migrations.py`, захищено `GET_LOCK` від одночасного запуску кількох екземплярів).

Знімки: [ECS-сервіс](img/lab1/02-ecs-service.jpg), [RDS](img/lab1/03-rds.jpg), [ECR з тегами-хешами](img/lab1/04-ecr.jpg), [відповідь API](img/lab1/05-api.jpg).

## 3. Мережева ізоляція (2 б.)

[`network.tf`](../terraform/network.tf), [`security.tf`](../terraform/security.tf):

- VPC `10.20.0.0/16` з трьома шарами підмереж у двох AZ:
  - `public` — лише ALB і NAT Gateway;
  - `app` — приватні, задачі ECS без публічних IP (`assign_public_ip = false`), вихід назовні лише через NAT (для ECR, Secrets Manager, CloudWatch);
  - `db` — ізольовані: таблиця маршрутів без маршруту `0.0.0.0/0`.
- RDS: `publicly_accessible = false`, лише в підмережах `db`.
- Security groups посилаються одна на одну, а не на IP:
  - `alb-sg`: вхід 80 з інтернету; вихід — лише на 8000 до `app-sg`;
  - `app-sg`: вхід лише 8000 і лише від `alb-sg`;
  - `db-sg`: вхід лише 3306 і лише від `app-sg`; правил на вихід немає;
  - `redis-sg`: вхід лише 6379 від `app-sg`.
- Застосунок публікує лише порт 8000 і лише для ALB.

Знімки: [правила db-sg: вхід лише з app-sg на 3306](img/lab1/06-db-sg.jpg), [RDS без публічної адреси](img/lab1/03-rds.jpg).

## 4. Load balancer (1 б.)

[`alb.tf`](../terraform/alb.tf): `aws_lb.main` (Application Load Balancer у публічних підмережах) → listener :80 → target group `ip` на порт 8000. Health check: `GET /health`, кожні 15 с, 2 успіхи → healthy, 3 невдачі → unhealthy. Балансувальник — єдиний ресурс із публічною адресою. Знімок: [target group і 4 цілі `healthy` (приватні IP задач Fargate)](img/lab1/07-alb-targets.jpg).

## 5. Continuous deployment з GitHub (2 б.)

[`deploy.yml`](../.github/workflows/deploy.yml): push у `main` (зміни коду) → тести → OIDC-вхід (`aws-actions/configure-aws-credentials`, `role-to-assume`) → `docker build` → push у ECR з тегом = `github.sha` → нові ревізії task definition (API + worker) → `update-service` → очікування стабільності → smoke-тест: `GET /` на публічній адресі повертає `version == github.sha`.

**Демонстрація (9 грудня 2026).** Змінено лише текст `message` в [`app/routes/health.py`](../app/routes/health.py) і зроблено `git push` у `main` (коміт `61a0425`). Більше нічого вручну не виконувалось.

| | До | Після |
|---|---|---|
| Час (UTC) | 20:33:28 | 20:37:42 (через ~4 хв після push) |
| `version` на `GET /` | `dfef974…` | `61a0425518f3…` (= SHA нового коміту) |
| `message` | `Kindergarten REST API is running in AWS ECS Fargate` | `Kindergarten REST API v2: deployed automatically by GitHub Actions (CD demo)` |

Workflow `deploy` #4 запустився автоматично на push: `test` за 15 с, `deploy` за 3 хв 41 с (збірка, push в ECR, rolling update ECS, smoke test).

![Запуск deploy у GitHub Actions](img/lab1/10-cd-demo-actions-run.jpg)

![Нова версія на публічній адресі](img/lab1/09-cd-demo-new-version.jpg)

Попередній ручний запуск того самого workflow (перше розгортання образу): [знімок](img/lab1/08-deploy-run.jpg).

## Бонусні завдання

- **6. Безпека доступу (JWT).** `POST /auth/login` видає JWT (HS256, 2 год). Усі операції запису (`POST/PUT/DELETE /children`, `/children/async`, `/cache/*`) перевіряють підпис, `exp` та `iss` на стороні сервісу (`app/auth.py`) і без токена повертають **401**. Ключ підпису — з Secrets Manager.
- **7. Моніторинг.** Логи контейнерів → CloudWatch Logs (`/ecs/kindergarten/api|worker|redis`), дашборд `kindergarten-dashboard` (запити, 5xx, латентність, CPU/пам'ять, екземпляри, RDS, черга, таблиця Logs Insights), тривоги з доставкою на email: CPU > 70 %, немає здорових цілей ALB, ≥ 10 відповідей 5xx/хв — усе в [`monitoring.tf`](../terraform/monitoring.tf). Детальніше — у [AUTOSCALING.md](AUTOSCALING.md) і [ALERTS.md](ALERTS.md).
- **8. Документація API.** Swagger UI (flasgger) на публічній адресі: `/apidocs/`, специфікація OpenAPI — `/apispec.json`.

Відповіді на теоретичні питання — [THEORY-LAB1.md](THEORY-LAB1.md).
