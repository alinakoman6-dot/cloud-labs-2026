#!/usr/bin/env bash
# Обгортка над terraform для стеку lab1-2 (terraform/):
#   scripts/tf.sh init | plan | apply | destroy | output [...]
# - підключає S3 backend (бакет зі стеку bootstrap/);
# - підставляє в image_tag тег образу, який зараз працює в ECS, щоб `apply`
#   не відкотив версію, задеплоєну з GitHub Actions.
set -euo pipefail
cd "$(dirname "$0")/../terraform"

REGION=${AWS_REGION:-eu-central-1}
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
BUCKET=${STATE_BUCKET:-tfstate-${ACCOUNT}-cloud-labs}
CMD=${1:-plan}; shift || true

if [ ! -f .terraform/terraform.tfstate ] || [ "$CMD" = "init" ]; then
  terraform init -input=false -reconfigure -backend-config="bucket=${BUCKET}"
  [ "$CMD" = "init" ] && exit 0
fi

TAG=$(aws ecs describe-services --region "$REGION" --cluster kindergarten-cluster \
        --services kindergarten-api --query 'services[0].taskDefinition' --output text 2>/dev/null \
      | xargs -r -I{} aws ecs describe-task-definition --region "$REGION" --task-definition {} \
          --query 'taskDefinition.containerDefinitions[0].image' --output text 2>/dev/null \
      | awk -F: '{print $NF}' || true)
case "$CMD" in
  plan|apply|destroy|import|refresh)
    TAG=${IMAGE_TAG:-${TAG:-bootstrap}}
    [ "$TAG" = "None" ] && TAG=bootstrap
    echo "image_tag=${TAG}"
    terraform "$CMD" -var "image_tag=${TAG}" "$@" ;;
  *)
    terraform "$CMD" "$@" ;;
esac
