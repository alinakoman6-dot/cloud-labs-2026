# Бінарні дані в об'єктному сховищі (бонус 7)

Четвертий датчик `cam-01` (тип `camera`) раз на 10–30 с робить «знімок» — PNG 256×256 приблизно 190 КБ (генерується емулятором). Зображення не проходить ні через чергу, ні через базу.

## Послідовність

```mermaid
sequenceDiagram
    autonumber
    participant C as Емулятор (cam-01)
    participant G as API Gateway
    participant U as Lambda iot-upload-url
    participant S as S3 iot-camera-images-*
    participant Q as SQS → iot-processor
    participant P as PostgreSQL / DynamoDB
    participant H as Lambda iot-history
    participant K as Клієнт

    C->>G: POST /camera/upload-url {sensor_id, content_type} + x-api-key
    G->>U: виклик
    U->>U: генерує ключ camera/cam-01/2026/12/09/150102-ab12cd34.png<br/>і підписаний PUT URL (5 хв)
    U-->>C: {upload_url, object_key, expires_in: 300}
    C->>S: PUT upload_url (тіло = PNG), напряму, без API Gateway
    S-->>C: 200 OK
    C->>G: POST /measurements {sensor_type: camera, value: розмір, unit: bytes, object_key}
    G->>Q: звичайне повідомлення лише з посиланням
    Q->>P: зберігається ключ об'єкта (object_key), не байти
    K->>G: GET /sensors/cam-01/history
    G->>H: виклик
    H->>P: читає object_key
    H->>H: підписаний GET URL на кожен знімок (10 хв)
    H-->>K: items[].image_url
    K->>S: GET image_url (прямо з S3)
```

## Реалізація

- **Бакет** `aws_s3_bucket.images`: повністю закритий (`block_public_access` на всі 4 параметри), шифрування SSE-S3, правило життєвого циклу видаляє знімки через 30 днів. Доступ до об'єктів — лише через IAM-ролі функцій і підписані ними URL.
- **`iot-upload-url`** ([код](../functions/upload_url/handler.py)): роль має лише `s3:PutObject` на `camera/*`. Перевіряє `sensor_id` і `content_type`, генерує унікальний ключ і `generate_presigned_url("put_object", ExpiresIn=300)` із зафіксованим `ContentType`.
- **Емулятор** (`run_camera` у [emulator.py](../emulator/emulator.py)) отримує URL, робить `PUT` знімка і лише після успішної відповіді S3 надсилає повідомлення з `object_key`.
- **`iot-processor`** перевіряє, що `object_key` починається з `camera/`, а розмір ≤ 1 МБ, і зберігає ключ у колонці `measurements.object_key` та в DynamoDB.
- **`iot-history`**: роль має лише `s3:GetObject` на `camera/*`; для кожного елемента з `object_key` додає `image_url` — підписаний GET URL на 10 хв.

## Чому бінарні дані не передають через чергу і не зберігають у базі

- **Черга:** розмір повідомлення SQS обмежений (256 КБ, тарифікується кожен шматок 64 КБ), а фото й відео легко його перевищують. Великі повідомлення сповільнюють прийом і обробку всього потоку, кожен повтор і кожне потрапляння в DLQ копіює мегабайти, а обробникам здебільшого потрібні лише метадані.
- **База даних:** BLOB-и роздувають таблиці, бекапи і реплікацію, витісняють «гарячі» дані з кешу (shared buffers), сповільнюють запити й копіювання, а сховище бази коштує приблизно в 5 разів дорожче за S3 (gp3 $0.115/ГБ проти S3 Standard ~$0.023/ГБ).
- **Об'єктне сховище** створене саме для цього: дешеве, надійне (11 дев'яток), без обмежень на кількість об'єктів, з прямим HTTP-доступом, правилами життєвого циклу і класами зберігання. У базі й черзі достатньо ключа об'єкта (кілька десятків байтів).

Додатковий виграш схеми з підписаним URL: байти знімка не проходять через API Gateway (ліміт 10 МБ) і Lambda (ліміт 6 МБ, оплата за час), тому завантаження не навантажує обчислення.

## Що таке підписаний URL

Звичайна адреса об'єкта S3 з доданими параметрами запиту Signature V4: `X-Amz-Algorithm`, `X-Amz-Credential` (ідентифікатор ключа і дата), `X-Amz-Date`, `X-Amz-Expires` (термін дії), `X-Amz-SignedHeaders` і `X-Amz-Signature` (HMAC-SHA256 від методу, шляху, заголовків і терміну дії, підписаний секретом ролі). Для тимчасових облікових даних додається ще `X-Amz-Security-Token`.

Властивості:
- дозволяє **одну конкретну дію** (PUT або GET) над **одним конкретним ключем** — інший ключ, метод або `Content-Type` зламають підпис;
- діє лише до `X-Amz-Expires` (у нас 5 хв для завантаження, 10 хв для читання), але не довше, ніж живуть облікові дані ролі, що підписала URL;
- клієнту не потрібні облікові дані AWS, а бакет залишається приватним;
- права URL не перевищують прав того, хто його підписав (тому ролі функцій мають `s3:PutObject` / `s3:GetObject`).

Протягом терміну дії будь-хто, хто має URL, може ним скористатися. Тому термін короткий, а URL не логуються.

## Перевірка

Під час прогону емулятора камера `cam-01` завантажила 15 знімків (PNG, кожен до 1 МБ). Скрипт [`lab3/scripts/verify_storage.sh`](../scripts/verify_storage.sh) перевіряє сховище в хмарі і лише читає дані. Вивід — у [`evidence/storage-check.txt`](evidence/storage-check.txt); підпис, сесійний токен і ключ у ньому замасковано:

```text
## S3 iot-camera-images-960976041713: знімки камери
об'єктів у camera/cam-01/: 15
{"BlockPublicAcls":true,"IgnorePublicAcls":true,"BlockPublicPolicy":true,"RestrictPublicBuckets":true}

## Історія камери: GET /sensors/cam-01/history?limit=1 → підписаний URL на читання
{"source":"rds","item":{"measured_at":"2026-12-09T16:00:36.875Z","object_key":"camera/cam-01/2026/12/09/160036-db3a0e3f.png",
 "image_url":"https://iot-camera-images-960976041713.s3.eu-central-1.amazonaws.com/camera/cam-01/…png?X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Credential=***&X-Amz-Date=…&X-Amz-Expires=600&X-Amz-SignedHeaders=host&X-Amz-Security-Token=***&X-Amz-Signature=***"}}

## GET за підписаним URL
HTTP 200, image/png, 186430 байт
## GET того самого об'єкта без підпису (бакет приватний)
HTTP 403
```

Отже:
- у базі лежить лише ключ об'єкта;
- запит історії повертає підписаний URL на 10 хв, і за ним знімок завантажується напряму з S3;
- той самий об'єкт без підпису недоступний (`403`).

Щоб відкрити знімок у браузері, виконайте `RAW=1 lab3/scripts/history.sh cam-01 1 rds 720`.
