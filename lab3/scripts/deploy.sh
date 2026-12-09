#!/usr/bin/env bash
# Розгортання Lab 3 однією командою: збірка пакетів функцій + terraform apply.
#   lab3/scripts/deploy.sh            (apply)
#   lab3/scripts/deploy.sh destroy    (прибрати все)
set -euo pipefail
cd "$(dirname "$0")/.."
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
BUCKET=${STATE_BUCKET:-tfstate-${ACCOUNT}-cloud-labs}
./functions/build.sh
cd terraform
[ -f .terraform/terraform.tfstate ] || terraform init -input=false -backend-config="bucket=${BUCKET}"
if [ "${1:-apply}" = "destroy" ]; then
  terraform destroy -auto-approve
else
  terraform apply -auto-approve
  terraform output
fi
