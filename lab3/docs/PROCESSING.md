# Обробка даних функціями (завдання 3)

## Потік даних

```mermaid
sequenceDiagram
    autonumber
    participant E as Емулятор
    participant G as API Gateway
    participant Q as SQS iot-measurements
    participant L as Lambda iot-processor
    participant D as DynamoDB (сирі)
    participant P as PostgreSQL (оброблені)
    participant X as SQS DLQ

    E->>G: POST /measurements + x-api-key
    G->>G: перевірка ключа і JSON-схеми
    G->>Q: SendMessage(body, атрибут sensor_type)
    G-->>E: 202 {message_id}
    Q->>L: пачка до 10 повідомлень (event source mapping)
    loop кожне повідомлення пачки
        L->>L: розбір + валідація
        L->>D: PutItem, якщо такого ключа ще немає
        L->>P: попереднє значення датчика
        L->>L: обробка за sensor_type
        L->>P: INSERT … ON CONFLICT (sensor_id, measured_at) DO NOTHING
    end
    L-->>Q: batchItemFailures = [невдалі id]
    Q->>Q: успішні видаляються, невдалі повертаються після visibility timeout
    Q->>X: після 3 невдалих спроб
```

## Дизайн: одна функція-диспетчер

Обрано **одну функцію-диспетчер** `iot-processor` ([`functions/processor/handler.py`](../functions/processor/handler.py)) з таблицею обробників `HANDLERS` за `sensor_type` ([`processors.py`](../functions/processor/processors.py)), а не окрему функцію на кожен тип із маршрутизацією в SNS/кількох чергах.

Чому:
- **Спільна логіка більша за специфічну.** Валідація, запис сирих даних, пошук попереднього значення, ідемпотентна вставка і обробка помилок однакові для всіх типів; різниться лише функція з 10–20 рядків. Окремі функції дублювали б код і ресурси (три ролі, три event source mapping, три черги або SNS з фільтрами).
- **Одне джерело з'єднань до БД.** Кількість з'єднань до PostgreSQL обмежена одним параметром `maximum_concurrency = 5`. З трьома функціями довелося б ділити ліміт між ними.
- **Простіше масштабування і моніторинг**: одна черга, одна DLQ, один журнал.
- **Новий тип датчика** — нова функція в `HANDLERS` і значення в enum схеми, без нової інфраструктури.

Коли краще окремі функції: якщо типи мають дуже різні вимоги (наприклад, камера потребує 2 ГБ пам'яті і хвилину на розпізнавання образів, а температура — 128 МБ і 50 мс), різні команди-власники або різні SLA. Тоді — SNS-тема з фільтрами підписок за атрибутом `sensor_type` (ми вже кладемо його в атрибути повідомлення на шлюзі) → окрема черга і функція на тип.

## Обробка для кожного типу

| Тип | Перевірка одиниці | Діапазон | Перерахунок | Аномалія |
|---|---|---|---|---|
| `temperature` | `°C` | −40…85 °C | °F, K | вихід за діапазон або стрибок > 5 °C від попереднього |
| `humidity` | `%` | 0…100 % | рівень комфорту `dry / comfortable / humid` | вихід за діапазон або стрибок > 15 п.п. |
| `light` | `lx` | 0…120 000 lx | фут-кандели, рівень `dark / indoor / overcast / daylight` | вихід за діапазон або зміна > 300 % |
| `camera` (бонус 7) | `bytes` | `object_key` має префікс `camera/` | — | знімок > 1 МБ |

Результат обробки зберігається в колонках `is_anomaly` і `details` (JSONB). Відхилення від попереднього вимірювання `delta_from_previous` обчислюється за останнім записом цього датчика з меншим `measured_at`; для пошуку використовується індекс `(sensor_id, measured_at)`.

## Ідемпотентність

SQS гарантує доставку «щонайменше один раз», тому те саме повідомлення може прийти повторно (наприклад, функція записала в базу, але впала до видалення повідомлення з черги).
- Природний ключ вимірювання — `(sensor_id, measured_at)`: датчик не може зробити два вимірювання в одну мілісекунду.
- **PostgreSQL:** `CONSTRAINT uq_measurement UNIQUE (sensor_id, measured_at)` і `INSERT … ON CONFLICT (sensor_id, measured_at) DO NOTHING RETURNING id`. Якщо рядок не повернувся, це дубль: він рахується як `duplicate`, а в базі нічого не змінюється.
- **DynamoDB:** той самий ключ є первинним, а запис іде з умовою `attribute_not_exists(sensor_id)`. На повторі `ConditionalCheckFailedException` ігнорується.
- Довідник `sensors` оновлюється через `ON CONFLICT (sensor_id) DO UPDATE`, тож повтор лише оновлює `last_seen`.
- Запис у `sensors` і `measurements` виконується в одній транзакції.

Ідемпотентність за ключем вимірювання, а не за `messageId` SQS, обрано свідомо: якщо емулятор повторить HTTP-запит після тайм-ауту, SQS створить *нове* повідомлення з новим `messageId`, але з тим самим вимірюванням. Дубля все одно не буде.

### Перевірка ідемпотентності в хмарі

9 грудня 2026, 22:03 UTC: те саме вимірювання (`temp-01`, однаковий `measured_at`) надіслано на приймач двічі. SQS створив два різні повідомлення, і функція отримала обидва ([`evidence/idempotency-check.txt`](evidence/idempotency-check.txt)):

```text
POST #1 -> {"status": "accepted", "message_id": "08954754-…"}
POST #2 -> {"status": "accepted", "message_id": "394d0d04-…"}
{"event": "batch_processed", "received": 1, "inserted": 1, "duplicate": 0, "failed": 0, …}
{"event": "batch_processed", "received": 1, "inserted": 0, "duplicate": 1, "failed": 0, …}
GET /sensors/temp-01/history?from=…22:03:35.000Z&to=…22:03:35.000Z  ->  {"count": 1}
```

Друге повідомлення розпізнано як дубль, і в базі один запис.

## Що буває з повідомленням, яке не вдалося обробити

1. Функція повертає його `messageId` у `batchItemFailures` (partial batch response, `function_response_types = ["ReportBatchItemFailures"]`). Решта повідомлень пачки вважаються успішними і видаляються з черги.
2. Невдале повідомлення знову стає видимим після `visibility_timeout_seconds = 120` і обробляється повторно. Тимчасові збої (база перезавантажується, мережа) зазвичай проходять з другої спроби.
3. Після `maxReceiveCount = 3` невдалих спроб SQS переносить повідомлення в DLQ `iot-measurements-dlq`, де воно зберігається 14 днів. Тривога `iot-dlq-not-empty` надсилає лист. Деталі й демонстрацію див. у [DLQ.md](DLQ.md).

Помилки розрізняються в журналі: `invalid_message` — дані некоректні, повтор не допоможе; `processing_failed` — збій інфраструктури, з'єднання з БД скидається і перевідкривається.

## Перевірка

- Обробка в реальному часі під час 5-хвилинного прогону емулятора — [знімок журналу функції](img/03-processor-logs-live.jpg). Функція отримувала пачки по 10 повідомлень (`inserted: 10, failed: 0`), черга не накопичувалась.
- Нічого не загубилось і не задвоїлось. Кількість сирих записів у DynamoDB точно збігається з кількістю надісланих емулятором: temp-01 — 6 000, hum-01 — 3 750, light-01 — 3 000, cam-01 — 15 ([`evidence/storage-check.txt`](evidence/storage-check.txt)).
- Ідемпотентність — розділ вище. Некоректне повідомлення і DLQ — [DLQ.md](DLQ.md).
