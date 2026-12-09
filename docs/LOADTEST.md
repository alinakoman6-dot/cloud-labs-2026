# Навантажувальне тестування (Lab 2, завдання 2)

## Сценарій

[`loadtest/script.js`](../loadtest/script.js) (k6). Профіль **«мало записів, багато читань»** — кожен віртуальний користувач у циклі виконує:

| # | Запит | Тип |
|---|---|---|
| 1 | `POST /children` (з JWT) — створити вихованця | **запис** |
| 2 | `GET /children` — список | читання |
| 3 | `GET /children/{id}` — **щойно створений** запис | читання |
| 4 | `GET /children` — список | читання |
| 5 | `GET /children/{random}` — існуючий запис | читання |
| 6 | `GET /children/{random}/parents` — пов'язані дані | читання |
| 7 | `GET /kindergartens/{random}` — дані «автора» (садочка) | читання |
| 8 | `GET /children` — список | читання |
| 9 | `GET /employees` — список працівників | читання |
| 10 | `GET /kindergartens/{random}/groups` — групи садочка | читання |

Тобто 1 запис + 9 читань, потім пауза 0.3 с (`THINK`). Токен отримується один раз у `setup()`.

**Фази** (`ramping-vus`): наростання 0 → N за **3 хв**, стале навантаження N протягом **5 хв**, спад N → 0 за **2 хв**. Разом 10 хв.

## Запуск однією командою

```bash
./loadtest/run.sh                                   # N=40, адреса і пароль — з terraform output / Secrets Manager
VUS=60 LABEL=n60 ./loadtest/run.sh                  # інший N
CACHE=off LABEL=no-cache ./loadtest/run.sh          # з вимкненим кешем (завдання 5)
BASE_URL=http://... ADMIN_PASSWORD=... ./loadtest/run.sh   # без AWS CLI
```

`run.sh` перемикає кеш (якщо задано `CACHE`), обнуляє лічильники `/cache/stats`, запускає `k6 run` (локальний k6 або Docker-образ `grafana/k6`), а після тесту зберігає підсумок у `loadtest/results/<LABEL>-summary.json` і статистику кешу в `<LABEL>-cache-stats.json`. Тести запускались з AWS CloudShell в `eu-central-1`, тобто в тому самому регіоні, що й сервіс, тож мережева затримка до ALB становить ~1–2 мс.

## Вибір N

<!--N-CHOICE-->

## Результати

<!--LOADTEST-RESULTS-->
