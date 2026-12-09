# Хмарні технології 2026: лабораторні роботи 1–3

**Студентка:** Аліна Комар · **Провайдер:** AWS (`eu-central-1`, Франкфурт) · **Акаунт:** IAM-користувач `alina-admin`
**Завдання:** [ovovchak/cloud_labs_2026](https://github.com/ovovchak/cloud_labs_2026)

| Лаба | Що зроблено | Звіт |
|---|---|---|
| **1** | Flask REST API в Docker → ECR → ECS Fargate у приватних підмережах за ALB, RDS MySQL у приватних підмережах, усе в Terraform, CD з GitHub Actions через OIDC; бонуси: JWT, моніторинг з алертами, Swagger UI | [docs/LAB1.md](docs/LAB1.md) |
| **2** | Автомасштабування (target tracking CPU 60 %, 1–4 задачі), сценарій k6, дашборд CloudWatch, email-алерти ALARM/OK, кеш Redis (cache-aside); бонуси: черга SQS + worker, Idempotency-Key, масштабування за розкладом | [docs/AUTOSCALING.md](docs/AUTOSCALING.md), [LOADTEST](docs/LOADTEST.md), [ALERTS](docs/ALERTS.md), [CACHE](docs/CACHE.md), [QUEUE](docs/QUEUE.md), [IDEMPOTENCY](docs/IDEMPOTENCY.md), [SCHEDULE](docs/SCHEDULE.md) |
| **3** | Serverless IoT-конвеєр: емулятор датчиків → API Gateway → SQS → Lambda → RDS PostgreSQL, історія через API; бонуси: DLQ, DynamoDB для сирих даних, знімки камери в S3 через підписані URL | [lab3/README.md](lab3/README.md) |

Відповіді на теоретичні питання: [Lab 1](docs/THEORY-LAB1.md) · [Lab 2](docs/THEORY-LAB2.md) · [Lab 3](lab3/docs/THEORY.md).

---

## Lab 1–2: Kindergarten REST API

REST API дитячих садочків (схема бази з курсу «Бази даних і знань»: садочки, групи, вихованці, батьки, працівники, посади, зарплати, тригери і процедури). Python 3.12, Flask, gunicorn, PyMySQL, Redis.

**Публічна адреса:** http://kindergarten-alb-2101602390.eu-central-1.elb.amazonaws.com ([Swagger UI](http://kindergarten-alb-2101602390.eu-central-1.elb.amazonaws.com/apidocs/))

> Після захисту ресурси видаляються (`terraform destroy`), тому адреса може не відповідати. Розгорнути заново можна командами з розділу [«Розгортання з нуля»](#розгортання-з-нуля).

### Ендпоінти

| Метод | Шлях | Доступ | Опис |
|---|---|---|---|
| GET | `/` | відкритий | назва сервісу і **версія = хеш коміту** (для демонстрації CD) |
| GET | `/health` | відкритий | liveness для health check ALB |
| GET | `/health/db` | відкритий | перевірка з'єднання з RDS |
| POST | `/auth/login` | відкритий | отримати JWT |
| GET | `/children?limit=` | відкритий | список вихованців (кешується в Redis, заголовок `X-Cache`) |
| GET | `/children/{id}` · `/children/{id}/parents` | відкритий | вихованець з групою/садочком, батьки |
| POST | `/children` | JWT | створити (підтримує `Idempotency-Key`) |
| PUT / DELETE | `/children/{id}` | JWT | оновити / видалити |
| POST | `/children/async` | JWT | створити через чергу SQS → `202 Accepted` |
| GET | `/operations/{op_id}` | відкритий | статус асинхронної операції |
| GET | `/employees` · `/employees/{id}` | відкритий | працівники з поточною посадою |
| GET | `/kindergartens` · `/kindergartens/{id}` · `/kindergartens/{id}/groups` | відкритий | садочки, групи |
| GET | `/cache/stats` | відкритий | влучання/промахи кешу, запити до БД |
| PUT | `/cache/config` · POST `/cache/stats/reset` | JWT | увімкнути/вимкнути кеш, обнулити лічильники |
| GET | `/apidocs/` · `/apispec.json` | відкритий | Swagger UI / OpenAPI |

### Архітектура

```mermaid
flowchart LR
    U["Користувач / k6"] -->|HTTP :80| ALB["Application Load Balancer<br/>public subnets"]
    subgraph VPC["VPC 10.20.0.0/16, 2 AZ"]
        ALB -->|":8000, лише від alb-sg"| API["ECS Fargate: kindergarten-api<br/>1-4 задачі, private app subnets"]
        API -->|":6379"| R["ECS Fargate: Redis<br/>redis.kindergarten.internal"]
        API -->|":3306, лише від app-sg"| DB[("RDS MySQL 8.4<br/>isolated db subnets")]
        API -->|SendMessage| Q[("SQS kindergarten-children")]
        Q --> W["ECS Fargate: worker<br/>1-3 задачі"]
        W --> DB
        API -. "вихід через" .-> NAT["NAT Gateway"]
    end
    GH["GitHub Actions"] -->|"OIDC → AssumeRole"| ECR["ECR kindergarten-api<br/>тег = SHA коміту"]
    GH -->|"update-service"| API
    API --> CW["CloudWatch Logs, метрики,<br/>дашборд, тривоги → SNS → email"]
    SM["Secrets Manager"] -->|"DB_PASSWORD, JWT_SECRET"| API
```

### Структура репозиторію

```
.
├── app/                    # Flask-застосунок
│   ├── routes/             #   ендпоінти (children, employees, kindergartens, auth, admin, health)
│   ├── auth.py             #   JWT (бонус Lab 1)
│   ├── cache.py            #   cache-aside у Redis (Lab 2, завд. 5)
│   ├── idempotency.py      #   Idempotency-Key (бонус Lab 2)
│   ├── worker.py           #   обробник черги SQS (бонус Lab 2)
│   └── migrations.py       #   ініціалізація схеми при старті
├── db/                     # SQL-схема і дані з курсу БД + таблиці для хмарних лаб
├── Dockerfile, compose.yaml, .env.example
├── bootstrap/              # Terraform: бюджет + S3-бакет для state (створюється першим)
├── terraform/              # Terraform Lab 1-2: мережа, SG, ECR, RDS, ECS, ALB, автомасштабування, моніторинг, OIDC
├── .github/workflows/      # deploy.yml (CD), ci.yml (тести + compose)
├── loadtest/               # k6: script.js + run.sh (завд. 2), async.js + queue_demo.sh (черга), results/
├── scripts/                # tf.sh (обгортка terraform), metric_images.py і metrics_table.py (графіки й таблиці CloudWatch), audit_account.sh
├── tests/                  # юніт-тести, перевірка compose, тести ідемпотентності й застарілості кешу
├── docs/                   # звіти Lab 1-2, знімки, теорія
└── lab3/                   # Lab 3: emulator/, functions/, terraform/, docs/
```

### Локальний запуск

```bash
docker compose up --build     # API на http://localhost:8000, Swagger: /apidocs/
                              # (необов'язково: cp .env.example .env — власні локальні паролі)
docker compose down           # дані MySQL залишаються у volume db_data
```

### Основні результати Lab 2 (9 грудня 2026, CloudShell → ALB)

| Що перевіряли | Результат | Деталі |
|---|---|---|
| Автомасштабування під k6 (N = 40, 10 хв) | 1 → 2 задачі через 5 хв після старту, 2 → 4 після піку, назад до 1 через ~30 хв; 0 помилок, p95 = 400 мс | [AUTOSCALING.md](docs/AUTOSCALING.md), [LOADTEST.md](docs/LOADTEST.md) |
| Сповіщення | листи ALARM і OK від SNS на пошту | [ALERTS.md](docs/ALERTS.md) |
| Кеш Redis (той самий сценарій без кешу і з ним) | −28 % запитів до бази, частка влучань 99.85 %, +14 % пропускної здатності однієї задачі; застарілість списку до 45 с (виміряно 40 с) | [CACHE.md](docs/CACHE.md) |
| Черга SQS (бонус 6) | за сталих 55 записів/с p95 запису 24 мс на 1 задачі API, поки черга росте до ~400 і обробники масштабуються 1 → 3 → 1; під максимальним навантаженням прийнято 57 295 записів, повторна доставка після deadlock без дубліката | [QUEUE.md](docs/QUEUE.md) |
| Idempotency-Key (бонус 7) | повтор повертає ту саму відповідь з `Idempotent-Replayed: true`, 1 запис у базі, інше тіло → `422` | [IDEMPOTENCY.md](docs/IDEMPOTENCY.md) |
| Розклад (бонус 8) | денна дія підняла мінімум до 2, нічна повернула 1; економія ≈ $4.26/міс | [SCHEDULE.md](docs/SCHEDULE.md) |

### Розгортання з нуля

Інструменти: Terraform ≥ 1.10, AWS CLI v2 (облікові дані IAM-користувача), `gh`, `jq`. Усе виконувалось в AWS CloudShell.

```bash
# 0. Бюджет і бакет для state (один раз на акаунт)
cd bootstrap && terraform init && terraform apply -var alert_email=komar.alina080@gmail.com && cd ..

# 1. Інфраструктура Lab 1-2
cp terraform/terraform.tfvars.example terraform/terraform.tfvars   # alert_email, github_repo
scripts/tf.sh apply
#    підтвердити підписку SNS з листа "AWS Notification - Subscription Confirmation"

# 2. Змінні репозиторію для CD і перший деплой образу
gh variable set AWS_DEPLOY_ROLE_ARN --body "$(terraform -chdir=terraform output -raw github_deploy_role_arn)"
gh variable set PUBLIC_URL --body "$(terraform -chdir=terraform output -raw public_url)"
gh workflow run deploy.yml

# 3. Прибрати все
scripts/tf.sh destroy
```

### Демонстрація автоматичного деплою

```bash
curl -s $URL/ | jq .version               # поточний хеш коміту
# змінити, наприклад, message у app/routes/health.py
git commit -am "Change welcome message" && git push
# GitHub Actions: test → build → push в ECR (тег = SHA) → ECS rolling update → smoke test
curl -s $URL/ | jq '.version, .message'   # новий хеш і нове повідомлення, без ручних дій
```

Результат демонстрації (коміт `0a0b45e`, нова версія на публічній адресі через ~4 хв) — у [docs/LAB1.md](docs/LAB1.md#5-continuous-deployment-з-github-2-б).

---

## Lab 3: serverless IoT-конвеєр

Див. [lab3/README.md](lab3/README.md).
