# Асинхронна обробка через чергу (Lab 2, бонус 6)

## Схема

```mermaid
sequenceDiagram
    autonumber
    participant C as Клієнт
    participant A as API (ECS)
    participant R as Redis
    participant Q as SQS kindergarten-children
    participant W as Worker (ECS, 1-3 задачі)
    participant D as RDS MySQL
    C->>A: POST /children/async + JWT
    A->>A: валідація
    A->>R: op:{op_id} = queued
    A->>Q: SendMessage {op_id, payload}
    A-->>C: 202 Accepted, Location: /operations/{op_id}
    W->>Q: ReceiveMessage (long polling 10 с)
    W->>D: BEGIN; SELECT … FOR UPDATE async_operations; INSERT children; INSERT async_operations; COMMIT
    W->>R: op:{op_id} = done, child_id
    W->>Q: DeleteMessage
    C->>A: GET /operations/{op_id}
    A-->>C: {"status": "done", "child_id": …}
```

- Черга `kindergarten-children`: `visibility_timeout = 60 с`, long polling, DLQ `kindergarten-children-dlq` після 5 невдалих спроб ([`terraform/sqs.tf`](../terraform/sqs.tf)).
- Обробник `kindergarten-worker` — той самий образ, що й API, з командою `python -m app.worker` ([`app/worker.py`](../app/worker.py)), окремий ECS-сервіс з окремою task role (лише `ReceiveMessage/DeleteMessage` для цієї черги).
- **Масштабування обробника від довжини черги** ([`terraform/autoscaling.tf`](../terraform/autoscaling.tf)): step scaling за `ApproximateNumberOfMessagesVisible`. ≥ 50 повідомлень → +1 задача, ≥ 200 → +2 (максимум 3); < 5 повідомлень протягом 3 хв → −1 (мінімум 1).

## Демонстрація

<!--QUEUE-DEMO-->

## Що змінилося для клієнта

- Замість `201 Created` з готовим `child_id` клієнт отримує **`202 Accepted`** з `op_id` і посиланням на статус (тіло і заголовок `Location: /operations/{op_id}`). Запит лише прийнято, результату ще немає, і він теоретично може бути неуспішним.
- Відповідь приходить за мілісекунди і не залежить від навантаження на базу. Під час піку запити накопичуються в черзі, а не тримають з'єднання з API.
- Запис стає видимим у `GET /children` не одразу, а через затримку обробки (зазвичай < 1 с, під піком — довше).

## Як клієнт дізнається результат

Опитуванням (polling) `GET /operations/{op_id}`: `queued` → `done` з `child_id` (статус зберігається в Redis 24 год, а остаточний результат — ще й у таблиці `async_operations`). Альтернативи, не реалізовані тут: webhook (сервер викликає URL клієнта після обробки), WebSocket/SSE-сповіщення, або подія в іншій черзі чи темі (SNS), на яку підписаний клієнт.

## Доставка «щонайменше один раз» і повторна обробка

SQS гарантує, що кожне повідомлення буде доставлене, але не гарантує, що рівно один раз. Якщо обробник не видалив повідомлення протягом `visibility_timeout` (впав після запису в базу, але до `DeleteMessage`, або обробка тривала довше 60 с), повідомлення знову стане видимим, і його отримає той самий або інший обробник. Крім того, стандартна черга зрідка може доставити копію через свою розподілену природу.

Без захисту повторна обробка створила б **другого вихованця** з тими самими даними. Тому обробник ідемпотентний: у транзакції спочатку `SELECT … FROM async_operations WHERE op_id = ? FOR UPDATE`; якщо `op_id` уже оброблено, транзакція відкочується, повідомлення просто видаляється, а в лог пишеться `duplicate delivery … ignored`. Інакше вихованець і рядок `async_operations(op_id PRIMARY KEY)` вставляються **в одній транзакції**: або обидва, або жоден. Навіть якщо два обробники одночасно отримали те саме повідомлення, `PRIMARY KEY` не дасть вставити `op_id` двічі, і другий обробник отримає помилку та повторить спробу, яка вже знайде існуючий `op_id`.
