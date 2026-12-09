#!/usr/bin/env bash
# Запит історії:  lab3/scripts/history.sh temp-01 [limit] [source=rds|dynamodb] [minutes_back]
set -euo pipefail
cd "$(dirname "$0")/.."
URL=$(terraform -chdir=terraform output -raw ingest_url)
KEY=$(terraform -chdir=terraform output -raw api_key)
SENSOR=${1:-temp-01}; LIMIT=${2:-5}; SOURCE=${3:-rds}; MIN=${4:-60}
FROM=$(date -u -d "-${MIN} minutes" +%Y-%m-%dT%H:%M:%SZ); TO=$(date -u +%Y-%m-%dT%H:%M:%SZ)
Q="sensors/$SENSOR/history?from=$FROM&to=$TO&limit=$LIMIT&source=$SOURCE"
echo "GET $URL/$Q   (x-api-key: ***)" >&2
curl -sS "$URL/$Q" -H "x-api-key: $KEY" | jq .
