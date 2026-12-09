#!/usr/bin/env bash
# Lab 2, бонус 7: два однакові POST /children з тим самим Idempotency-Key
# -> одна і та сама відповідь і рівно ОДИН новий запис у базі.
#   BASE_URL=http://... ADMIN_PASSWORD=... tests/idempotency_test.sh
set -euo pipefail
BASE=${BASE_URL:?set BASE_URL}
TOKEN=$(curl -fsS -X POST "$BASE/auth/login" -H 'Content-Type: application/json' \
          -d "{\"username\":\"admin\",\"password\":\"${ADMIN_PASSWORD:?set ADMIN_PASSWORD}\"}" | jq -r .access_token)
KEY="idem-$(date +%s)-$RANDOM"
LAST="Idem$(date +%H%M%S)"
BODY="{\"first_name\":\"Повтор\",\"last_name\":\"$LAST\",\"birth_date\":\"2021-05-05\"}"

post() {
  curl -sS -D - -o /tmp/idem_body_$1 -X POST "$BASE/children" \
    -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
    -H "Idempotency-Key: $KEY" -d "$BODY" | grep -iE '^HTTP/|^idempotent-replayed' | tr -d '\r'
  cat /tmp/idem_body_$1; echo
}

echo "Idempotency-Key: $KEY"
echo "--- request 1"; post 1
echo "--- request 2 (same key, same body)"; post 2

if cmp -s /tmp/idem_body_1 /tmp/idem_body_2; then echo "responses are identical: YES"; else echo "responses are identical: NO"; fi
# унікальний limit -> новий ключ кешу -> свіже читання з бази (X-Cache: MISS)
LIMIT=$((150 + RANDOM % 49))
COUNT=$(curl -fsS "$BASE/children?limit=$LIMIT" | jq --arg l "$LAST" '[.[] | select(.last_name == $l)] | length')
echo "records with last_name=$LAST in DB: $COUNT"
ID=$(jq -r .child_id /tmp/idem_body_1)
echo "child_id from both responses: $(jq -r .child_id /tmp/idem_body_1) / $(jq -r .child_id /tmp/idem_body_2)"
echo "GET /children/$ID -> $(curl -fsS "$BASE/children/$ID" | jq -c '{child_id, last_name}')"
echo "--- request 3 (same key, DIFFERENT body) -> expected 422"
curl -sS -o /dev/null -w "HTTP %{http_code}\n" -X POST "$BASE/children" -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -H "Idempotency-Key: $KEY" \
  -d "{\"first_name\":\"Інший\",\"last_name\":\"$LAST\",\"birth_date\":\"2021-05-05\"}"
