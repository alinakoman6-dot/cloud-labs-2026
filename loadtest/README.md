# Навантажувальне тестування (Lab 2)

| Файл | Що це |
|---|---|
| [`script.js`](script.js) | основний сценарій k6 (завдання 2): 1 запис і 9 читань у циклі, фази 3 хв наростання / 5 хв стале навантаження / 2 хв спад |
| [`run.sh`](run.sh) | запуск основного сценарію однією командою; вмикає або вимикає кеш, скидає й зберігає лічильники кешу і бази |
| [`async.js`](async.js) | навантаження на асинхронний запис `POST /children/async` (бонус 6) |
| [`queue_demo.sh`](queue_demo.sh) | запуск `async.js` разом із журналом довжини черги і кількості обробників |
| [`results/`](results/) | підсумки k6 (JSON), лічильники кешу, поминутні метрики CloudWatch, журнали демонстрацій |

## Що потрібно

- [k6](https://grafana.com/docs/k6/latest/set-up/install-k6/) ≥ 0.50 або Docker (тоді `run.sh` сам запустить образ `grafana/k6`);
- AWS CLI з доступом до акаунта, `jq` і ініціалізований каталог `terraform/`: з нього скрипти беруть публічну адресу і пароль адміністратора API (Secrets Manager). Обидва значення можна передати і явно, через `BASE_URL` і `ADMIN_PASSWORD`.

## Основний сценарій (завдання 2)

```bash
CACHE=on  LABEL=run1-cache-on-n40  ./loadtest/run.sh      # N = 40, кеш увімкнено
CACHE=off LABEL=run2-cache-off-n40 ./loadtest/run.sh      # той самий сценарій без кешу (завдання 5)
VUS=3 RAMP=10s STEADY=20s DOWN=10s LABEL=smoke ./loadtest/run.sh   # короткий пробний прогін
```

Параметри (змінні середовища):

| Змінна | За замовчуванням | Значення |
|---|---|---|
| `VUS` | 40 | N — кількість віртуальних користувачів на сталому навантаженні |
| `RAMP` / `STEADY` / `DOWN` | 3m / 5m / 2m | тривалість фаз |
| `CACHE` | не змінювати | `on` / `off` — вмикає або вимикає кеш через `PUT /cache/config`, без перезапуску сервісу |
| `LABEL` | `run-<час UTC>` | назва прогону у файлах результатів |
| `BASE_URL`, `ADMIN_PASSWORD` | з Terraform і Secrets Manager | адреса API і пароль для `POST /auth/login` |

Результат: `results/<LABEL>-summary.json` (кількість запитів, частка помилок, p50/p90/p95/p99) і `results/<LABEL>-cache-stats.json` (влучання, промахи, запити до бази). Після тесту варто дочекатися, поки кількість задач повернеться до 1 (~30 хв, див. [docs/AUTOSCALING.md](../docs/AUTOSCALING.md)).

## Черга (бонус 6)

```bash
RATE=80 DURATION=6m LABEL=rate80 ./loadtest/queue_demo.sh   # стала частота 80 запитів/с
VUS=60 DURATION=4m ./loadtest/queue_demo.sh                 # максимум, який витримає API
```

Звіти: [docs/LOADTEST.md](../docs/LOADTEST.md), [docs/CACHE.md](../docs/CACHE.md), [docs/QUEUE.md](../docs/QUEUE.md).
