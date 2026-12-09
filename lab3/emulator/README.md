# Емулятор IoT-датчиків (завдання 1)

Python 3.12 + `aiohttp` (asyncio). Кожен датчик — окрема корутина, яка з власною частотою формує вимірювання і надсилає його окремим HTTP `POST {INGEST_URL}/measurements` із заголовком `x-api-key`. Запити не блокують одне одного: одночасно до `max_in_flight` запитів на датчик.

## Датчики (за замовчуванням, `config.json`)

| sensor_id | sensor_type | Параметр | Одиниця | Інтервал | Координати |
|---|---|---|---|---|---|
| `temp-01` | `temperature` | температура повітря | `°C` | 50 мс | 49.8397, 24.0297 |
| `hum-01` | `humidity` | відносна вологість | `%` | 80 мс | 49.8419, 24.0315 |
| `light-01` | `light` | освітленість | `lx` | 100 мс | 49.8355, 24.0142 |
| `cam-01` | `camera` (бонус 7) | знімок PNG | `bytes` | 10–30 с | 49.8410, 24.0260 |

Значення — плавний сигнал (добовий синус + випадкове блукання) з рідкісними стрибками-аномаліями (≈0.2 %), щоб обробник мав що позначати. Інтервал звичайних датчиків перевіряється при старті: лише 20–100 мс.

Приклад повідомлення:

```json
{
  "sensor_id": "temp-01",
  "sensor_type": "temperature",
  "value": 21.37,
  "unit": "°C",
  "location": {"lat": 49.8397, "lon": 24.0297},
  "measured_at": "2026-12-09T15:42:10.123Z"
}
```

## Конфігурація

Файл `config.json` (шлях змінюється `CONFIG_FILE`) і змінні середовища. Змінні мають пріоритет:

| Змінна | Значення |
|---|---|
| `INGEST_URL` | адреса приймача, наприклад `https://xxxx.execute-api.eu-central-1.amazonaws.com/v1` |
| `API_KEY` | ключ доступу (заголовок `x-api-key`); у файл конфігурації в репозиторії не записується |
| `TEMP_01_INTERVAL_MS`, `HUM_01_INTERVAL_MS`, `LIGHT_01_INTERVAL_MS` | інтервал конкретного датчика, 20–100 мс |
| `CAMERA_ENABLED` | `true` — увімкнути камеру |
| `DURATION_SECONDS` | тривалість роботи (за замовчуванням 300 с; для демонстрації 300–600) |
| `STATS_INTERVAL_SECONDS` | як часто писати статистику в журнал (10 с) |
| `MAX_IN_FLIGHT` | максимум одночасних запитів на датчик (16) |

## Журнал

Кожні 10 с і в кінці емулятор пише кількість надісланих повідомлень і помилок, загалом і по кожному датчику, та швидкість:

```
INFO t=   10s sent=429 errors=0 rate=42.6 msg/s | temp-01: sent=201 err=0, hum-01: sent=126 err=0, light-01: sent=101 err=0, cam-01: sent=1 err=0
WARNING last error temp-01: HTTP 403: {"message": "Forbidden"}
```

## Запуск

```bash
# локально, без хмари: приймач, що імітує API Gateway (перевіряє x-api-key і поля)
pip install -r requirements.txt
API_KEY=local-key python local_receiver.py &
API_KEY=local-key DURATION_SECONDS=30 python emulator.py

# проти розгорнутого приймача (адреса і ключ — з terraform output)
INGEST_URL=$(terraform -chdir=../terraform output -raw ingest_url) \
API_KEY=$(terraform -chdir=../terraform output -raw api_key) \
python emulator.py

# у Docker
docker build -t iot-emulator .
docker run --rm -e INGEST_URL -e API_KEY -e DURATION_SECONDS=300 -e CAMERA_ENABLED=true iot-emulator

# або однією командою з кореня репозиторію
lab3/scripts/run-emulator.sh          # USE_DOCKER=1 — у контейнері
```

Зупинка — `Ctrl+C` (SIGINT/SIGTERM): емулятор дочікується відповідей на вже надіслані запити і друкує підсумок.
