# Лабораторна робота 3: опрацювання даних IoT-сенсорів serverless-технологіями

Конвеєр подій на AWS без постійно запущених серверів чи контейнерів: **емулятор датчиків → API Gateway → SQS → Lambda → RDS PostgreSQL (+ DynamoDB) → історія через API**. Усі хмарні ресурси описано в Terraform ([`terraform/`](terraform)).

**Публічна адреса приймача:** _INGEST_URL_
(ключ для заголовка `x-api-key`: `terraform -chdir=lab3/terraform output -raw api_key`)

> Після захисту ресурси видаляються (`lab3/scripts/deploy.sh destroy`), тому адреса може не відповідати.

## Архітектура

Повна схема з призначенням кожного компонента — [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

```mermaid
flowchart LR
    EMU["emulator/<br/>3 датчики + камера"] -->|"POST /measurements<br/>x-api-key"| GW["API Gateway REST<br/>валідація схеми"]
    GW -->|SendMessage| Q[("SQS")]
    Q -->|"пачки по 10"| FN["Lambda processor<br/>диспетчер за типом"]
    Q -.->|"3 невдачі"| DLQ[("SQS DLQ")]
    FN --> PG[("RDS PostgreSQL")]
    FN --> DDB[("DynamoDB raw")]
    EMU -->|"PUT за підписаним URL"| S3[("S3 знімки")]
    U["Клієнт"] -->|"GET /sensors/{id}/history"| GW --> H["Lambda history"] --> PG
```

## Завдання і де шукати

| # | Завдання | Реалізація | Документ |
|---|---|---|---|
| 1 | Емулятор датчиків (3 б.) | [`emulator/`](emulator): температура (°C), вологість (%), освітленість (lx); інтервал 20–100 мс на датчик у `config.json` або змінних середовища; адреса і ключ — у конфігурації; журнал надісланих і помилок; `Dockerfile` | [emulator/README.md](emulator/README.md) |
| 2 | Приймання в чергу (2 б.) | API Gateway REST → пряма інтеграція з SQS, перевірка `x-api-key` і JSON-схеми, `202` з `message_id` / `400` з описом | [docs/INGEST.md](docs/INGEST.md) |
| 3 | Обробка функціями (3 б.) | Lambda `iot-processor` з тригером SQS: диспетчер за `sensor_type`, діапазони, перерахунок одиниць, відхилення від попереднього, аномалії; ідемпотентність | [docs/PROCESSING.md](docs/PROCESSING.md) |
| 4 | Збереження й історія (2 б.) | RDS PostgreSQL 17, таблиці `sensors` і `measurements`, індекс `(sensor_id, measured_at)`; Lambda `iot-history` для `GET /sensors/{sensor_id}/history?from&to&limit` | [docs/DATA.md](docs/DATA.md) |
| 5* | DLQ (1 б.) | `iot-measurements-dlq`, `maxReceiveCount = 3`, тривога на email | [docs/DLQ.md](docs/DLQ.md) |
| 6* | NoSQL для сирих даних (2 б.) | DynamoDB `iot-raw-measurements` (PK `sensor_id`, SK `measured_at`), `?source=dynamodb` | [docs/NOSQL.md](docs/NOSQL.md) |
| 7* | Бінарні дані в S3 (2 б.) | камера `cam-01`, `POST /camera/upload-url` → підписаний PUT, у базі — ключ об'єкта, в історії — підписаний GET | [docs/BLOB.md](docs/BLOB.md) |

Відповіді на теоретичні питання — [docs/THEORY.md](docs/THEORY.md).

## Структура

```
lab3/
├── emulator/              # емулятор (Python asyncio + aiohttp), Dockerfile, config.json, локальний приймач
├── functions/
│   ├── common/            # спільне: валідація повідомлення, підключення до БД, schema.sql
│   ├── processor/         # тригер SQS: диспетчер + обробники типів
│   ├── history/           # GET /sensors/{sensor_id}/history
│   ├── upload_url/        # POST /camera/upload-url (підписаний URL)
│   ├── migrate/           # створення схеми БД (викликається з Terraform)
│   └── build.sh           # збирає пакети функцій із залежностями
├── terraform/             # VPC, RDS, SQS+DLQ, Lambda, API Gateway, DynamoDB, S3, тривоги
├── scripts/               # deploy.sh, run-emulator.sh, history.sh, dlq-demo.sh
└── docs/                  # ARCHITECTURE, INGEST, PROCESSING, DATA, DLQ, NOSQL, BLOB, THEORY, img/
```

## Як запустити

```bash
# розгорнути (збірка функцій + terraform apply); бакет для state — зі стеку ../bootstrap
cp lab3/terraform/terraform.tfvars.example lab3/terraform/terraform.tfvars   # alert_email
lab3/scripts/deploy.sh

# емулятор на 5 хвилин (адреса і ключ беруться з terraform output)
DURATION_SECONDS=300 CAMERA_ENABLED=true lab3/scripts/run-emulator.sh
#   або в контейнері:  USE_DOCKER=1 lab3/scripts/run-emulator.sh

# журнали функції обробки в реальному часі
aws logs tail /aws/lambda/iot-processor --follow

# історія
lab3/scripts/history.sh temp-01 5            # з PostgreSQL
lab3/scripts/history.sh temp-01 5 dynamodb   # з DynamoDB
lab3/scripts/history.sh cam-01 2             # з підписаними URL знімків

# демонстрація DLQ
lab3/scripts/dlq-demo.sh

# прибрати все
lab3/scripts/deploy.sh destroy
```

## Демонстрація

<!--LAB3-DEMO-->
