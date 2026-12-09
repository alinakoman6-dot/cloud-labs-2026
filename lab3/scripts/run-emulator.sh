#!/usr/bin/env bash
# Запуск емулятора проти розгорнутого приймача (адреса і ключ — з terraform output).
#   DURATION_SECONDS=300 CAMERA_ENABLED=true lab3/scripts/run-emulator.sh
#   USE_DOCKER=1 lab3/scripts/run-emulator.sh       # те саме в контейнері
set -euo pipefail
cd "$(dirname "$0")/.."
export INGEST_URL=$(terraform -chdir=terraform output -raw ingest_url)
export API_KEY=$(terraform -chdir=terraform output -raw api_key)
export DURATION_SECONDS=${DURATION_SECONDS:-300}
if [ -n "${USE_DOCKER:-}" ]; then
  docker build -q -t iot-emulator emulator
  docker run --rm -e INGEST_URL -e API_KEY -e DURATION_SECONDS -e CAMERA_ENABLED -e STATS_INTERVAL_SECONDS iot-emulator
else
  python3 -c "import aiohttp" 2>/dev/null || python3 -m pip install --quiet -r emulator/requirements.txt
  python3 emulator/emulator.py
fi
