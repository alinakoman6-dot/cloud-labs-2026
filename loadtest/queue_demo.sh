#!/usr/bin/env bash
# Lab 2, бонус 6: демонстрація черги однією командою.
#   ./loadtest/queue_demo.sh                 # VUS=60, DURATION=4m (замкнена модель, максимум)
#   RATE=80 DURATION=6m ./loadtest/queue_demo.sh   # стала частота 80 запитів/с
# Запускає loadtest/async.js (POST /children/async) і паралельно кожні 15 с
# записує довжину черги SQS, кількість обробників (worker) і задач API
# у loadtest/results/queue-demo-timeline.txt. Підсумок k6 — queue-demo-k6.txt.
set -euo pipefail
cd "$(dirname "$0")/.."

: "${VUS:=60}" "${DURATION:=4m}" "${RATE:=0}"
if [ -z "${BASE_URL:-}" ]; then
  BASE_URL=$(terraform -chdir=terraform output -raw public_url)
fi
if [ -z "${ADMIN_PASSWORD:-}" ]; then
  SECRET_ARN=$(terraform -chdir=terraform output -raw app_secret_arn)
  ADMIN_PASSWORD=$(aws secretsmanager get-secret-value --secret-id "$SECRET_ARN" \
                     --query SecretString --output text | jq -r .admin_password)
fi
export BASE_URL VUS DURATION ADMIN_PASSWORD RATE
CLUSTER=$(terraform -chdir=terraform output -raw ecs_cluster)
API=$(terraform -chdir=terraform output -raw ecs_service)
WORKER=$(terraform -chdir=terraform output -raw ecs_worker_service)
QURL=$(aws sqs get-queue-url --queue-name kindergarten-children --query QueueUrl --output text)

mkdir -p loadtest/results
SUFFIX=${LABEL:+-$LABEL}
TL=loadtest/results/queue-demo${SUFFIX}-timeline.txt
sample() {
  local q svc
  q=$(aws sqs get-queue-attributes --queue-url "$QURL" \
        --attribute-names ApproximateNumberOfMessages ApproximateNumberOfMessagesNotVisible \
        --query 'Attributes.[ApproximateNumberOfMessages,ApproximateNumberOfMessagesNotVisible]' --output text)
  svc=$(aws ecs describe-services --cluster "$CLUSTER" --services "$WORKER" "$API" \
        --query 'services[].[serviceName,desiredCount,runningCount]' --output text | tr '\t\n' ' ,')
  echo "$(date -u +%H:%M:%S) queue(visible inflight)=$(echo $q) $svc"
}
echo "# time UTC | messages visible / in flight | worker desired running | api desired running" > "$TL"
( while :; do sample >> "$TL"; sleep 15; done ) &
SAMPLER=$!
trap 'kill $SAMPLER 2>/dev/null || true' EXIT

START=$(date -u +%Y-%m-%dT%H:%M:%SZ)
echo "== async load: N=$VUS RATE=$RATE, $DURATION, start $START"
if command -v k6 > /dev/null; then
  k6 run -q loadtest/async.js 2>&1 | tee loadtest/results/queue-demo${SUFFIX}-k6.txt | tail -40
else
  docker run --rm -i -v "$PWD:/work" -w /work -e BASE_URL -e VUS -e DURATION -e ADMIN_PASSWORD -e RATE \
    grafana/k6:0.57.0 run -q loadtest/async.js 2>&1 | tee loadtest/results/queue-demo${SUFFIX}-k6.txt | tail -40
fi
echo "== load finished $(date -u +%H:%M:%S); waiting for the queue to drain"
for _ in $(seq 1 80); do
  sample >> "$TL"
  [ "$(tail -1 "$TL" | sed -E 's/.*queue\(visible inflight\)=([0-9]+) ([0-9]+).*/\1\2/')" = "00" ] && break
  sleep 15
done
echo "== drained $(date -u +%H:%M:%S) (start $START)"
cat "$TL"
