#!/usr/bin/env bash
# Використання: tests/compose_smoke.sh create|verify
set -euo pipefail
BASE=${BASE:-http://localhost:8000}
ADMIN_PASSWORD=$( (grep ^ADMIN_PASSWORD .env 2>/dev/null || echo "ADMIN_PASSWORD=local-dev-admin") | cut -d= -f2)
MARK_FILE=/tmp/compose_child_id

curl -fsS "$BASE/health/db"; echo
if [ "$1" = "create" ]; then
  TOKEN=$(curl -fsS -X POST "$BASE/auth/login" -H 'Content-Type: application/json' \
            -d "{\"username\":\"admin\",\"password\":\"$ADMIN_PASSWORD\"}" | jq -r .access_token)
  ID=$(curl -fsS -X POST "$BASE/children" -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
         -d '{"first_name":"Persist","last_name":"Check","birth_date":"2021-01-01"}' | jq -r .child_id)
  echo "created child_id=$ID"; echo "$ID" > "$MARK_FILE"
else
  ID=$(cat "$MARK_FILE")
  curl -fsS "$BASE/children/$ID" | tee /dev/stderr | jq -e '.last_name == "Check"' > /dev/null
  echo "child $ID survived docker compose down/up"
fi
