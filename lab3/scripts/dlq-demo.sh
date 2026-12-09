#!/usr/bin/env bash
# Бонус 5: надсилає навмисно некоректне повідомлення (проходить схему шлюзу,
# але має неправильну одиницю виміру), яке функція не зможе обробити.
# Після 3 невдалих спроб (visibility timeout 120 с між ними) воно опиниться в DLQ.
set -euo pipefail
cd "$(dirname "$0")/.."
URL=$(terraform -chdir=terraform output -raw ingest_url)
KEY=$(terraform -chdir=terraform output -raw api_key)
DLQ=$(terraform -chdir=terraform output -raw dlq_url)
TS=$(date -u +%Y-%m-%dT%H:%M:%S.000Z)
echo "== bad message (temperature in Kelvin, sensor bad-01) at $TS"
curl -sS -X POST "$URL/measurements" -H "x-api-key: $KEY" -H 'Content-Type: application/json' \
  -d "{\"sensor_id\":\"bad-01\",\"sensor_type\":\"temperature\",\"value\":295.15,\"unit\":\"K\",\"location\":{\"lat\":49.84,\"lon\":24.03},\"measured_at\":\"$TS\"}"
echo
echo "== waiting for 3 receive attempts (~4-5 min), then checking DLQ"
for i in $(seq 1 40); do
  N=$(aws sqs get-queue-attributes --queue-url "$DLQ" --attribute-names ApproximateNumberOfMessages \
        --query 'Attributes.ApproximateNumberOfMessages' --output text)
  echo "$(date -u +%H:%M:%S) DLQ messages: $N"
  [ "$N" -gt 0 ] && break
  sleep 15
done
aws sqs receive-message --queue-url "$DLQ" --attribute-names All --message-attribute-names All \
  --visibility-timeout 0 --max-number-of-messages 1 --output json
