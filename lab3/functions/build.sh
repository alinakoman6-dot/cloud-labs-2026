#!/usr/bin/env bash
# Збирає каталоги для пакетів функцій: build/<function>/ = код функції + common/ + залежності.
# Terraform (archive_file) пакує кожен каталог у zip. Запускати перед terraform plan/apply.
set -euo pipefail
cd "$(dirname "$0")"
rm -rf build && mkdir -p build/deps
python3 -m pip install --quiet --target build/deps -r requirements.txt \
  --platform manylinux2014_x86_64 --only-binary=:all: --python-version 3.12 --implementation cp
# CA-бандл RDS: функції перевіряють сертифікат бази (SSL обов'язковий для IAM-автентифікації)
REGION=${AWS_REGION:-eu-central-1}
curl -fsSL "https://truststore.pki.rds.amazonaws.com/${REGION}/${REGION}-bundle.pem" -o build/rds-ca.pem
for fn in processor history upload_url migrate; do
  mkdir -p "build/$fn"
  cp "$fn"/*.py "build/$fn/"
  cp -r common "build/$fn/common"
  if [ "$fn" != "upload_url" ]; then
    cp -r build/deps/. "build/$fn/"
    cp build/rds-ca.pem "build/$fn/common/rds-ca.pem"
  fi
  find "build/$fn" -name '__pycache__' -prune -exec rm -rf {} +
  echo "built build/$fn"
done
rm -rf build/deps build/rds-ca.pem
