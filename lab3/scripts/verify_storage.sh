#!/usr/bin/env bash
# Перевірка сховищ Lab 3 (лише читання): DynamoDB (бонус 6) і S3 з підписаними URL (бонус 7).
#   lab3/scripts/verify_storage.sh [minutes_back]
# Вивід придатний для публікації: ключ API, підпис і сесійний токен у URL замасковано.
set -euo pipefail
cd "$(dirname "$0")/.."
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
[ -f terraform/.terraform/terraform.tfstate ] || \
  terraform -chdir=terraform init -input=false -reconfigure -backend-config="bucket=tfstate-${ACCOUNT}-cloud-labs" > /dev/null
URL=$(terraform -chdir=terraform output -raw ingest_url)
KEY=$(terraform -chdir=terraform output -raw api_key)
TABLE=$(terraform -chdir=terraform output -raw raw_table)
BUCKET=$(terraform -chdir=terraform output -raw images_bucket)
MIN=${1:-720}
FROM=$(date -u -d "-${MIN} minutes" +%Y-%m-%dT%H:%M:%SZ); TO=$(date -u +%Y-%m-%dT%H:%M:%SZ)
mask() { sed -E 's/(X-Amz-(Security-Token|Signature|Credential)=)[^&"]+/\1***/g'; }

echo "# $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo
echo "## DynamoDB $TABLE: сирі вимірювання (ключ розділу sensor_id, ключ сортування measured_at)"
for s in temp-01 hum-01 light-01 cam-01; do
  n=$(aws dynamodb query --table-name "$TABLE" --select COUNT \
        --key-condition-expression 'sensor_id = :s AND measured_at BETWEEN :a AND :b' \
        --expression-attribute-values "{\":s\":{\"S\":\"$s\"},\":a\":{\"S\":\"$FROM\"},\":b\":{\"S\":\"$TO\"}}" \
        --query Count --output text | tr -s '\t\n' '\n\n' | awk '{n+=$1} END{print n}')  # Query віддає сторінками по 1 МБ
  echo "$s: $n записів за $FROM .. $TO (один Query за ключем, без сканування таблиці)"
done
echo
echo "## Історія з DynamoDB через API: GET /sensors/light-01/history?source=dynamodb&limit=2"
curl -sS "$URL/sensors/light-01/history?from=$FROM&to=$TO&limit=2&source=dynamodb" -H "x-api-key: $KEY" | jq -c '{source, count: (.items|length), items: [.items[] | {measured_at, value, unit}]}'
echo
echo "## S3 $BUCKET: знімки камери"
echo "об'єктів у camera/cam-01/: $(aws s3 ls "s3://$BUCKET/camera/cam-01/" --recursive | wc -l)"
aws s3api get-public-access-block --bucket "$BUCKET" --query PublicAccessBlockConfiguration --output json | jq -c .
echo
echo "## Історія камери: GET /sensors/cam-01/history?limit=1 → підписаний URL на читання"
RESP=$(curl -sS "$URL/sensors/cam-01/history?from=$FROM&to=$TO&limit=1" -H "x-api-key: $KEY")
IMG=$(echo "$RESP" | jq -r '.items[0].image_url')
echo "$RESP" | jq -c '{source, item: (.items[0] | {measured_at, object_key, image_url})}' | mask
echo "термін дії: $(echo "$IMG" | grep -o 'X-Amz-Expires=[0-9]*')"
echo
echo "## GET за підписаним URL"
curl -s -o /tmp/cam.png -w 'HTTP %{http_code}, %{content_type}, %{size_download} байт\n' "$IMG"
echo "## GET того самого об'єкта без підпису (бакет приватний)"
curl -s -o /dev/null -w 'HTTP %{http_code}\n' "${IMG%%\?*}"
