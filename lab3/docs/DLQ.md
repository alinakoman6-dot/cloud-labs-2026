# Черга недоставлених повідомлень (бонус 5)

## Налаштування

[`terraform/queue.tf`](../terraform/queue.tf):

```hcl
resource "aws_sqs_queue" "dlq" {
  name                      = "iot-measurements-dlq"
  message_retention_seconds = 1209600            # 14 днів на розбір
}

resource "aws_sqs_queue" "measurements" {
  name                       = "iot-measurements"
  visibility_timeout_seconds = 120               # >= 6 x timeout функції (20 с)
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq.arn
    maxReceiveCount     = 3                      # після 3 невдалих спроб -> DLQ
  })
}

resource "aws_sqs_queue_redrive_allow_policy" "dlq" { ... }   # DLQ приймає лише з цієї черги
resource "aws_cloudwatch_metric_alarm" "dlq_not_empty" { ... } # лист, щойно в DLQ щось з'явилось
```

Функція повертає невдалі повідомлення через `batchItemFailures` (partial batch response), тому повторюються лише вони, а не вся пачка з 10. Отже, одне погане повідомлення не блокує і не дублює обробку інших.

## Демонстрація

Скрипт [`scripts/dlq-demo.sh`](../scripts/dlq-demo.sh) надсилає повідомлення, яке **проходить** перевірку схеми на API Gateway (усі поля правильних типів), але має одиницю `K` для температури. Обробник `temperature` приймає лише `°C`, тому кидає `ValidationError`.

Хронологія 9 грудня 2026 (UTC), паралельно з роботою емулятора:

| Час | Подія |
|---|---|
| 15:56:42 | `POST /measurements` → `202`, `message_id = 1caf0515-245c-4119-b6b2-ab5a44b68649` |
| 15:56:42 | спроба 1: `invalid_message`, `receive_count: "1"`, `temperature unit must be °C, got 'K'` |
| ~15:58:42 | спроба 2 (після visibility timeout 120 с), `receive_count: "2"` |
| ~16:00:42 | спроба 3, `receive_count: "3"` |
| ~16:02:45 | SQS переносить повідомлення в `iot-measurements-dlq` (`ApproximateReceiveCount: 4`, `DeadLetterQueueSourceArn: …:iot-measurements`) |

Журнал функції з трьома спробами — [знімок](img/05-dlq-three-attempts.jpg); повідомлення в DLQ з атрибутами — [знімок](img/06-dlq-message.jpg).

**Обробка решти не зупинилась.** Протягом цих 6 хвилин емулятор надсилав ~43 повідомлення/с: за 300 с — 12 765 повідомлень, `errors=0`. У журналі функції пачки оброблялись як `"inserted": 10, "failed": 0`, а основна черга не накопичувала повідомлень (`ApproximateNumberOfMessages = 0`). Невдале повідомлення лише тричі поверталось у чергу і пішло в DLQ.

## Хто і як має розбирати DLQ

- **Хто:** черговий інженер або команда, що відповідає за конвеєр. Тривога `iot-dlq-not-empty` (`ApproximateNumberOfMessagesVisible > 0`) надсилає лист на SNS-тему `iot-alerts`. DLQ — сигнал про проблему, а не «смітник».
- **Як:**
  1. Подивитися повідомлення, не видаляючи їх: `aws sqs receive-message --queue-url <dlq> --attribute-names All --message-attribute-names All --visibility-timeout 0`. Причину видно в журналі функції за `message_id` (`aws logs filter-log-events … --filter-pattern '"<message_id>"'`).
  2. Класифікувати причину:
     - **помилка в даних** (як тут: датчик шле кельвіни) — виправити прошивку або конфігурацію датчика, або розширити обробник (перерахунок K → °C);
     - **помилка в коді обробника** — виправити й задеплоїти функцію;
     - **тимчасовий збій** (база була недоступна довше трьох спроб) — нічого не міняти.
  3. Після виправлення повернути повідомлення в основну чергу: **redrive** (консоль SQS → *Start DLQ redrive* або `aws sqs start-message-move-task --source-arn <dlq-arn>`). Обробник ідемпотентний, тому повторна обробка не створить дублів.
  4. Повідомлення, які не мають сенсу обробляти (сміття, тести), видалити (`delete-message` / `purge-queue`) і зафіксувати причину.
- **Термін:** DLQ зберігає повідомлення 14 днів (`message_retention_seconds`), і розбір має відбутися в цей термін, інакше дані будуть втрачені.
