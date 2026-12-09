#!/usr/bin/env bash
# Lab 2, завдання 5: скільки часу клієнт бачить застарілий список після запису.
# 1) вмикає кеш і «прогріває» GET /children (ключ потрапляє в Redis з TTL),
# 2) створює вихованця (POST /children),
# 3) щосекунди читає GET /children і вимірює, через скільки секунд новий запис з'явиться у списку.
#   BASE_URL=http://... ADMIN_PASSWORD=... tests/staleness_test.sh
set -euo pipefail
BASE=${BASE_URL:?set BASE_URL}
TOKEN=$(curl -fsS -X POST "$BASE/auth/login" -H 'Content-Type: application/json' \
          -d "{\"username\":\"admin\",\"password\":\"${ADMIN_PASSWORD:?set ADMIN_PASSWORD}\"}" | jq -r .access_token)
AUTH="Authorization: Bearer $TOKEN"
LIMIT=${LIMIT:-37}   # окремий ключ кешу children:list:37, який не чіпає ніхто інший

curl -fsS -X PUT "$BASE/cache/config" -H "$AUTH" -H 'Content-Type: application/json' -d '{"enabled":true}' > /dev/null
sleep 6   # екземпляри перечитують прапорець раз на 5 с
curl -fsS "$BASE/cache/stats" | jq -c '{enabled, ttl_seconds, invalidate_on_write}'

get_list() {  # друкує "<X-Cache> <чи є запис з прізвищем $1>"
  local h
  h=$(curl -fsS -D - -o /tmp/stale_body "$BASE/children?limit=$LIMIT" | tr -d '\r' | awk -F': ' 'tolower($1)=="x-cache"{print $2}')
  echo "$h $(jq --arg l "$1" '[.[] | select(.last_name == $l)] | length' /tmp/stale_body)"
}

LAST="Stale$(date +%H%M%S)"
echo "warm-up: $(get_list "$LAST")   ($(date -u +%T))"
sleep "${DELAY:-5}"   # запис робиться через кілька секунд після того, як список потрапив у кеш
T0=$(date +%s.%N)
ID=$(curl -fsS -X POST "$BASE/children" -H "$AUTH" -H 'Content-Type: application/json' \
       -d "{\"first_name\":\"Кеш\",\"last_name\":\"$LAST\",\"birth_date\":\"2021-02-02\"}" | jq -r .child_id)
echo "POST /children -> child_id=$ID   ($(date -u +%T))"
echo "GET /children/$ID -> HTTP $(curl -s -o /dev/null -w '%{http_code}' "$BASE/children/$ID") (окремий запис не кешується)"
for _ in $(seq 1 70); do
  read -r XC FOUND < <(get_list "$LAST")
  EL=$(awk -v a="$(date +%s.%N)" -v b="$T0" 'BEGIN{printf "%.1f", a-b}')
  echo "t+${EL}s  X-Cache=$XC  у списку: $FOUND"
  if [ "$FOUND" = "1" ]; then echo "== новий запис з'явився у GET /children через ${EL} с після запису"; exit 0; fi
  sleep 1
done
echo "== запис не з'явився за 70 с"; exit 1
