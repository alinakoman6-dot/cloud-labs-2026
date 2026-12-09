# Приймання даних у чергу (завдання 2)

## Схема повідомлення

`POST {ingest_url}/measurements`, заголовки `x-api-key: <ключ>` і `Content-Type: application/json`. Тіло перевіряє модель API Gateway `Measurement` (JSON Schema draft-04, [`terraform/api.tf`](../terraform/api.tf)):

| Поле | Тип | Обов'язкове | Обмеження |
|---|---|---|---|
| `sensor_id` | string | так | 1–64 символи, `^[A-Za-z0-9_-]+$` |
| `sensor_type` | string | так | одне з `temperature`, `humidity`, `light`, `camera` |
| `value` | number | так | число |
| `unit` | string | так | 1–16 символів |
| `location` | object | так | `{"lat": -90..90, "lon": -180..180}`, інших полів немає |
| `measured_at` | string | так | ISO 8601 в UTC: `YYYY-MM-DDTHH:MM:SS[.ffffff]Z` |
| `object_key` | string | ні | лише для `camera` (бонус 7), до 512 символів |

Інші поля заборонені (`additionalProperties: false`).

## Приклад запиту `curl`

```bash
URL=$(terraform -chdir=lab3/terraform output -raw ingest_url)     # https://27ql6mmjg2.execute-api.eu-central-1.amazonaws.com/v1
KEY=$(terraform -chdir=lab3/terraform output -raw api_key)

curl -i -X POST "$URL/measurements" \
  -H "x-api-key: $KEY" -H 'Content-Type: application/json' \
  -d '{"sensor_id":"temp-01","sensor_type":"temperature","value":21.4,"unit":"°C",
       "location":{"lat":49.84,"lon":24.03},"measured_at":"2026-12-09T15:48:18.000Z"}'
```

Реальні відповіді розгорнутого приймача ([знімок](img/01-ingest-202-400-403.jpg)):

```text
# валідне повідомлення
HTTP 202
{"status": "accepted", "message_id": "43234d3f-0d53-4cb0-a0b1-17e4ad13a32a", "request_id": "efb90dca-66ed-4837-816e-732925bd0438"}

# невідомий sensor_type, value-рядок, бракує полів
HTTP 400
{"error": "validation_failed", "message": "Invalid request body", "details": "[object has missing required properties ([\"location\",\"measured_at\",\"unit\"])]", "request_id": "9d24b953-47e3-4301-aaab-e4599199cd6a"}

# без x-api-key
HTTP 403
{"error": "forbidden", "message": "missing or invalid x-api-key (or unknown route)", "request_id": "aa372f17-baeb-44b8-b6d4-b99941121b6a"}
```

`message_id` — ідентифікатор повідомлення в SQS, який повертає сама черга.

## Як це влаштовано

- **HTTP-шлюз:** API Gateway REST API `iot-ingest`, стадія `v1`, тип `REGIONAL`.
- **Ключ доступу:** `api_key_required = true` на методі; ключ `iot-emulator-key` прив'язаний до usage plan `iot-emulator-plan` з тротлінгом 300 req/s (burst 600) і квотою 3 млн/міс. Значення ключа генерує Terraform (`random_password`), у репозиторії його немає.
- **Валідація:** `aws_api_gateway_request_validator` (`validate_request_body = true`) + модель `Measurement`. Невалідне тіло повертається `400` ще до черги; текст помилки формує `aws_api_gateway_gateway_response.bad_body`.
- **Пряма інтеграція з SQS без функції:** `type = "AWS"`, `uri = arn:aws:apigateway:eu-central-1:sqs:path/<account>/iot-measurements`. Шлюз від імені ролі `iot-apigw-to-sqs` (лише `sqs:SendMessage` на одну чергу) викликає `SendMessage`. Тіло запиту передається в чергу без змін (`MessageBody=$util.urlEncode($input.body)`), а `sensor_type` і `request_id` — ще й атрибутами повідомлення (для можливої маршрутизації за типом). Шаблон відповіді перетворює відповідь SQS на `202 {"status","message_id","request_id"}`; помилки SQS дають `500`.
- **Черга:** стандартна SQS `iot-measurements` (long polling 20 с, зберігання 4 доби, `visibility_timeout = 120 с`, redrive у DLQ після 3 спроб).

## Чому приймач не обробляє дані сам, а лише кладе їх у чергу

1. **Швидка і стабільна відповідь датчику.** Приймання займає мілісекунди й не залежить від того, скільки триває обробка (запит до попереднього значення, запис у дві бази). Датчики з обмеженою пам'яттю й батареєю не тримають з'єднання і не мусять повторювати запити через тайм-аути.
2. **Розв'язання за навантаженням.** Потік від датчиків нерівномірний: сплески (усі датчики прокинулись одночасно) черга поглинає, а обробник читає у своєму темпі. У нас `maximum_concurrency = 5`, щоб не перевищити ліміт з'єднань PostgreSQL.
3. **Надійність.** Якщо база недоступна або функція впала, повідомлення не губляться: вони залишаються в черзі й обробляються пізніше, а «отруйні» потрапляють у DLQ. Без черги збій бази означав би втрату вимірювань.
4. **Незалежне масштабування і розвиток.** Приймач і обробник масштабуються окремо. Обробку можна змінити (додати новий тип, розгалуження на кілька функцій, другу базу), не чіпаючи датчики і їхню адресу.
5. **Менше коду і вартості.** Пряма інтеграція API Gateway → SQS не потребує функції на кожен запит: немає холодних стартів і оплати Lambda за приймання, а валідацію робить шлюз.
