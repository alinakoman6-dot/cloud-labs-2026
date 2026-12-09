# Збереження і читання історії (завдання 4)

## Схема таблиць

Реляційна база — **Amazon RDS for PostgreSQL 17** (`db.t4g.micro`, база `telemetry`, приватні підмережі, доступ лише від security group функцій). Схему створює функція `iot-migrate`, яку викликає Terraform (`aws_lambda_invocation.migrate`) під час `apply`. SQL — у [`functions/common/schema.sql`](../functions/common/schema.sql).

```mermaid
erDiagram
    sensors ||--o{ measurements : "sensor_id"
    sensors {
        varchar sensor_id PK
        varchar sensor_type "CHECK in (temperature, humidity, light, camera)"
        float8 lat
        float8 lon
        timestamptz first_seen
        timestamptz last_seen
    }
    measurements {
        bigserial id PK
        varchar sensor_id FK
        varchar sensor_type
        timestamptz measured_at
        float8 value
        varchar unit
        float8 lat
        float8 lon
        boolean is_anomaly
        jsonb details "результат обробки за типом"
        varchar object_key "лише camera"
        varchar message_id "id повідомлення SQS"
        timestamptz processed_at
    }
```

Індекси:
- `uq_measurement UNIQUE (sensor_id, measured_at)` — **головний індекс для запиту історії** (датчик + часовий діапазон + сортування за часом) і водночас гарантія ідемпотентності.
- `ix_measurements_type_time (sensor_type, measured_at DESC)` — для запитів за типом (наприклад, «усі аномалії температури за добу»).

### Чому одна таблиця з полем типу, а не таблиця на кожен тип

- Усі типи мають однаковий набір основних полів (датчик, час, значення, одиниця, координати, аномалія). Відрізняється лише результат обробки, і він лягає в `details JSONB`: `{"celsius", "fahrenheit", "kelvin", "delta_from_previous", "spike"}` для температури, `{"comfort", …}` для вологості тощо.
- Запит історії однаковий для будь-якого датчика: один SQL і один індекс. З таблицями на тип функція історії мала б спочатку з'ясувати тип датчика, а запити «по всіх датчиках» вимагали б `UNION ALL`.
- Новий тип датчика не потребує міграції схеми (лише значення в `CHECK` і обробник у коді).
- Недоліки (і чому вони прийнятні): специфічні для типу поля не мають строгих SQL-типів і обмежень (валідацію робить функція); таблиця росте швидше, і при великих обсягах її варто партиціювати за `measured_at` (декларативне партиціювання PostgreSQL), а не за типом.

## Запит історії

`GET /sensors/{sensor_id}/history?from=<ISO 8601>&to=<ISO 8601>&limit=<1..1000>[&source=rds|dynamodb]` через той самий API Gateway, заголовок `x-api-key`. Обробляє функція [`iot-history`](../functions/history/handler.py). Без `from`/`to` повертається остання година, без `limit` — 100 записів. Відповідь — масив `items` у **зворотному хронологічному порядку**. Некоректні параметри дають `400`.

SQL:

```sql
SELECT measured_at, sensor_type, value, unit, lat, lon, is_anomaly, details, object_key
FROM measurements
WHERE sensor_id = :sid AND measured_at >= :t_from AND measured_at <= :t_to
ORDER BY measured_at DESC
LIMIT :lim
```

### Приклад запиту історії

```bash
lab3/scripts/history.sh temp-01 3 rds 30     # датчик, limit, джерело, хвилин назад
# GET https://27ql6mmjg2.execute-api.eu-central-1.amazonaws.com/v1/sensors/temp-01/history?from=2026-12-09T15:31:10Z&to=2026-12-09T16:01:10Z&limit=3&source=rds
#     заголовок x-api-key: <ключ>
```

Відповідь (реальна, скорочено до двох елементів; повний вивід трьох запитів — [evidence/history.txt](evidence/history.txt)):

```json
{
  "sensor_id": "temp-01",
  "source": "rds",
  "from": "2026-12-09T15:31:10.000Z",
  "to": "2026-12-09T16:01:10.000Z",
  "count": 3,
  "items": [
    {
      "measured_at": "2026-12-09T16:00:39.225Z",
      "sensor_type": "temperature",
      "value": 17.33,
      "unit": "°C",
      "location": {"lat": 49.8397, "lon": 24.0297},
      "is_anomaly": false,
      "details": {"spike": false, "kelvin": 290.48, "celsius": 17.33, "fahrenheit": 63.19,
                  "in_valid_range": true, "delta_from_previous": -0.04}
    },
    {
      "measured_at": "2026-12-09T16:00:39.175Z",
      "sensor_type": "temperature",
      "value": 17.37,
      "unit": "°C",
      "...": "..."
    }
  ]
}
```

Елементи йдуть від нових до старих (`…39.225Z`, потім `…39.175Z`: інтервал датчика — 50 мс). Для камери кожен елемент має `object_key` і `image_url` — підписаний GET URL на 10 хв. Перевірка: за підписаним URL `HTTP 200, image/png, 186430 bytes`, той самий URL без підпису — `HTTP 403`.

## Як функція підключається до бази

- Функції `iot-processor`, `iot-history`, `iot-migrate` підключені до VPC (`vpc_config`): працюють у тих самих приватних підмережах, що й RDS, з security group `iot-lambda-sg`. Security group бази `iot-db-sg` дозволяє порт 5432 лише з цієї групи.
- Параметри підключення (`DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`) задаються змінними середовища функції в Terraform. Пароль генерує `random_password`, він лише у змінних середовища функцій (зашифровані KMS) і в зашифрованому state у S3, а в репозиторії його немає. Кращий варіант для продакшену — IAM-автентифікація RDS (токен замість пароля) або читання з Secrets Manager через VPC endpoint.
- Драйвер — чистий Python `pg8000`, тож пакет не потребує нативних бібліотек.
- З'єднання створюється **поза обробником** (модуль `common/db.py`) і перевикористовується між викликами в тому самому середовищі виконання. Після помилки воно закривається й відкривається заново.

## Чому кількість одночасних з'єднань — обмеження для serverless

- Кожен одночасний екземпляр функції — окреме середовище виконання зі **своїм** з'єднанням до бази. Lambda масштабується до сотень і тисяч екземплярів за секунди, а PostgreSQL на `db.t4g.micro` має `max_connections` ≈ 80. Кожне з'єднання — окремий процес PostgreSQL з кількома МБ пам'яті.
- Під піком функції отримають `FATAL: too many connections`, виклики почнуть падати, повідомлення — повторюватися, а база деградує і для інших клієнтів.
- Екземпляри функцій, що «заснули», можуть ще якийсь час тримати відкриті з'єднання.

Як це вирішено тут і як можна інакше:
1. **Обмеження одночасності** обробника: `scaling_config { maximum_concurrency = 5 }` в event source mapping SQS. Не більше 5 одночасних викликів `iot-processor`, тобто не більше 5 з'єднань від нього, а черга буферизує решту.
2. **Пакетна обробка** (`batch_size = 10`): одне з'єднання обслуговує 10 повідомлень.
3. **Перевикористання з'єднання** між викликами (warm start).
4. Альтернативи: **RDS Proxy** (пул з'єднань між функціями і базою, мультиплексування; ~$0.015/vCPU·год, тому не використано), **Aurora Serverless v2 + Data API** (HTTP-запити без постійних з'єднань), або запис сирого потоку в **DynamoDB**, якому з'єднання не потрібні (зроблено в бонусі 6, див. [NOSQL.md](NOSQL.md)).
