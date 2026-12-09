# Архітектура конвеєра IoT-телеметрії

```mermaid
flowchart LR
    subgraph local["Локально / CloudShell / контейнер"]
        EMU["Емулятор датчиків<br/>emulator/emulator.py<br/>temp-01 · hum-01 · light-01 · cam-01"]
    end

    subgraph aws["AWS eu-central-1 (усе в Terraform)"]
        APIGW["API Gateway (REST) iot-ingest, стадія v1<br/>x-api-key + JSON-схема"]
        SQS[("SQS iot-measurements")]
        DLQ[("SQS iot-measurements-dlq")]
        PROC["Lambda iot-processor<br/>диспетчер за sensor_type"]
        HIST["Lambda iot-history"]
        UPL["Lambda iot-upload-url"]
        MIG["Lambda iot-migrate"]
        S3[("S3 iot-camera-images-*")]
        DDB[("DynamoDB iot-raw-measurements<br/>PK sensor_id · SK measured_at")]
        subgraph vpc["VPC 10.30.0.0/16, лише приватні підмережі"]
            RDS[("RDS PostgreSQL 17<br/>telemetry: sensors, measurements")]
        end
        ALARM["CloudWatch alarm → SNS → email"]
    end

    CLIENT["Клієнт / curl"]

    EMU -- "POST /measurements (JSON)" --> APIGW
    EMU -- "POST /camera/upload-url" --> APIGW
    APIGW -- "SendMessage, без функції" --> SQS
    APIGW --> UPL
    UPL -. "підписаний PUT URL" .-> EMU
    EMU -- "PUT знімка напряму" --> S3
    SQS -- "event source mapping, пачки по 10" --> PROC
    SQS -- "після 3 невдалих спроб" --> DLQ
    DLQ --> ALARM
    PROC -- "INSERT … ON CONFLICT DO NOTHING" --> RDS
    PROC -- "PutItem (умовний)" --> DDB
    CLIENT -- "GET /sensors/{id}/history" --> APIGW
    APIGW --> HIST
    HIST --> RDS
    HIST --> DDB
    HIST -. "підписаний GET URL" .-> S3
    MIG -- "CREATE TABLE IF NOT EXISTS (під час terraform apply)" --> RDS
```

| Компонент | Ресурс | Призначення |
|---|---|---|
| Емулятор | `emulator/` | Єдиний «звичайний» процес. Емулює 3 датчики (температура °C, вологість %, освітленість lx) з інтервалами 20–100 мс і камеру (бонус 7). Пише в журнал кількість надісланих повідомлень і помилок. |
| Приймач | `aws_api_gateway_rest_api.iot` | Публічна адреса. Перевіряє `x-api-key` (usage plan) і тіло за JSON-схемою `Measurement`. Валідне повідомлення кладе в SQS прямою інтеграцією і відповідає `202` з `message_id`, невалідне — `400` з описом, без ключа — `403`. |
| Черга | `aws_sqs_queue.measurements` | Буфер між прийманням і обробкою: згладжує піки, зберігає повідомлення при збоях обробки, гарантує доставку «щонайменше один раз». |
| Черга недоставлених | `aws_sqs_queue.dlq` | Сюди SQS переносить повідомлення після 3 невдалих спроб обробки (бонус 5). Тривога надсилає лист, щойно в DLQ щось з'являється. |
| Обробник | `aws_lambda_function.processor` | Тригер — нові повідомлення в черзі. Диспетчер за `sensor_type`: перевірка діапазону, перерахунок одиниць, відхилення від попереднього, позначка аномалії. Ідемпотентний запис у PostgreSQL і DynamoDB. |
| Реляційна база | `aws_db_instance.main` (PostgreSQL 17) | Оброблені вимірювання (`measurements`) і довідник датчиків (`sensors`). Лише приватні підмережі; доступ лише від SG функцій. |
| NoSQL | `aws_dynamodb_table.raw` | Сирі повідомлення в первинному вигляді (бонус 6), ключ `sensor_id` + `measured_at`, TTL 30 днів. |
| Історія | `aws_lambda_function.history` | `GET /sensors/{sensor_id}/history?from&to&limit[&source=dynamodb]`, зворотний хронологічний порядок. Для камери повертає підписані URL на читання. |
| Знімки | `aws_s3_bucket.images` + `aws_lambda_function.upload_url` | Бінарні дані камери (бонус 7): емулятор отримує підписаний PUT URL і завантажує знімок напряму в S3, а в чергу йде лише посилання. |
| Міграція | `aws_lambda_function.migrate` + `aws_lambda_invocation.migrate` | Створює таблиці під час `terraform apply`, тож після розгортання база одразу готова. |

Постійно запущених контейнерів чи серверів немає: усі обчислення — функції, які запускаються подіями і оплачуються за виклик. Мережа: VPC без NAT; функції, яким потрібна база, працюють у приватних підмережах, а до DynamoDB і S3 ходять через безкоштовні gateway-endpoints.
