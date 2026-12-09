#!/usr/bin/env bash
# Запуск навантажувального тесту однією командою:
#
#   ./loadtest/run.sh                       # BASE_URL і пароль беруться з terraform output / Secrets Manager
#   BASE_URL=http://... VUS=40 ./loadtest/run.sh
#   CACHE=off LABEL=no-cache ./loadtest/run.sh   # прогін з вимкненим кешем (завдання 5)
#
# Змінні: BASE_URL, VUS (N, за замовчуванням 40), RAMP/STEADY/DOWN (3m/5m/2m),
#         CACHE=on|off (перемкнути кеш перед тестом), LABEL (назва звіту),
#         ADMIN_PASSWORD (якщо не задано — читається з AWS Secrets Manager).
set -euo pipefail
cd "$(dirname "$0")/.."

: "${VUS:=40}"
: "${LABEL:=run-$(date -u +%Y%m%dT%H%M%SZ)}"
if [ -z "${BASE_URL:-}" ]; then
  BASE_URL=$(terraform -chdir=terraform output -raw public_url)
fi
if [ -z "${ADMIN_PASSWORD:-}" ]; then
  SECRET_ARN=$(terraform -chdir=terraform output -raw app_secret_arn)
  ADMIN_PASSWORD=$(aws secretsmanager get-secret-value --secret-id "$SECRET_ARN" \
                     --query SecretString --output text | jq -r .admin_password)
fi
export BASE_URL VUS LABEL ADMIN_PASSWORD

TOKEN=$(curl -fsS -X POST "$BASE_URL/auth/login" -H 'Content-Type: application/json' \
          -d "{\"username\":\"admin\",\"password\":\"$ADMIN_PASSWORD\"}" | jq -r .access_token)
AUTH="Authorization: Bearer $TOKEN"
if [ -n "${CACHE:-}" ]; then
  ENABLED=$([ "$CACHE" = "on" ] && echo true || echo false)
  curl -fsS -X PUT "$BASE_URL/cache/config" -H "$AUTH" -H 'Content-Type: application/json' -d "{\"enabled\":$ENABLED}"; echo
  sleep 6   # екземпляри перечитують прапорець кешу раз на 5 с
fi
curl -fsS -X POST "$BASE_URL/cache/stats/reset" -H "$AUTH" > /dev/null

mkdir -p loadtest/results
START=$(date -u +%Y-%m-%dT%H:%M:%SZ)
echo "== k6: $LABEL, N=$VUS, $BASE_URL, start $START"
if command -v k6 > /dev/null; then
  k6 run loadtest/script.js
else
  docker run --rm -i --user "$(id -u)" -v "$PWD:/work" -w /work \
    -e BASE_URL -e VUS -e LABEL -e ADMIN_PASSWORD -e RAMP -e STEADY -e DOWN -e THINK \
    grafana/k6:0.57.0 run loadtest/script.js
fi
END=$(date -u +%Y-%m-%dT%H:%M:%SZ)

curl -fsS "$BASE_URL/cache/stats" | jq . | tee "loadtest/results/$LABEL-cache-stats.json"
jq --arg s "$START" --arg e "$END" '. + {started_at: $s, finished_at: $e}' \
   "loadtest/results/$LABEL-summary.json" > "loadtest/results/$LABEL.tmp" \
   && mv "loadtest/results/$LABEL.tmp" "loadtest/results/$LABEL-summary.json"
echo "== done: loadtest/results/$LABEL-summary.json ($START .. $END)"
