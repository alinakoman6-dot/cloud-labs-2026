#!/usr/bin/env bash
# Перевірка «усе в акаунті описано в Terraform» (лише читання, нічого не змінює).
# Проходить усі регіони і показує платні або помітні ресурси. Корисно і після
# terraform destroy — переконатися, що нічого не залишилось.
#   scripts/audit_account.sh            # усі регіони
#   REGIONS="eu-central-1" scripts/audit_account.sh
set -uo pipefail
REGIONS=${REGIONS:-$(aws ec2 describe-regions --query 'Regions[].RegionName' --output text)}

q() { aws "$@" --output text 2>/dev/null | tr '\t' ' ' | sed '/^None$/d;/^$/d'; }

for r in $REGIONS; do
  out=$(
    q ec2 describe-instances --region "$r" --filters Name=instance-state-name,Values=pending,running,stopping,stopped \
        --query 'Reservations[].Instances[].[`ec2`,InstanceId,InstanceType]'
    q ec2 describe-vpcs --region "$r" --filters Name=is-default,Values=false --query 'Vpcs[].[`vpc`,VpcId,Tags[?Key==`Name`]|[0].Value]'
    q ec2 describe-nat-gateways --region "$r" --filter Name=state,Values=pending,available --query 'NatGateways[].[`nat`,NatGatewayId]'
    q ec2 describe-addresses --region "$r" --query 'Addresses[].[`eip`,PublicIp,AssociationId]'
    q ec2 describe-volumes --region "$r" --query 'Volumes[].[`ebs`,VolumeId,Size]'
    q rds describe-db-instances --region "$r" --query 'DBInstances[].[`rds`,DBInstanceIdentifier,DBInstanceClass]'
    q rds describe-db-snapshots --region "$r" --snapshot-type manual --query 'DBSnapshots[].[`rds-snapshot`,DBSnapshotIdentifier]'
    q ecs list-clusters --region "$r" --query 'clusterArns[].[`ecs`,@]'
    q ecr describe-repositories --region "$r" --query 'repositories[].[`ecr`,repositoryName]'
    q elbv2 describe-load-balancers --region "$r" --query 'LoadBalancers[].[`alb`,LoadBalancerName]'
    q lambda list-functions --region "$r" --query 'Functions[].[`lambda`,FunctionName]'
    q apigateway get-rest-apis --region "$r" --query 'items[].[`apigw`,name,id]'
    q apigatewayv2 get-apis --region "$r" --query 'Items[].[`apigw-v2`,Name,ApiId]'
    q sqs list-queues --region "$r" --query 'QueueUrls[].[`sqs`,@]'
    q dynamodb list-tables --region "$r" --query 'TableNames[].[`dynamodb`,@]'
    q elasticache describe-cache-clusters --region "$r" --query 'CacheClusters[].[`elasticache`,CacheClusterId]'
    q secretsmanager list-secrets --region "$r" --query 'SecretList[].[`secret`,Name]'
    q logs describe-log-groups --region "$r" --query 'logGroups[].[`log`,logGroupName,storedBytes]'
    q sns list-topics --region "$r" --query 'Topics[].[`sns`,TopicArn]'
  )
  [ -n "$out" ] && { echo "## $r"; echo "$out"; }
done

echo "## global"
q cloudwatch list-dashboards --query 'DashboardEntries[].[`dashboard`,DashboardName]'   # дашборди глобальні
q s3api list-buckets --query 'Buckets[].[`s3`,Name]'
q iam list-users --query 'Users[].[`iam-user`,UserName]'
q iam list-roles --query 'Roles[?!starts_with(Path,`/aws-service-role/`) && !starts_with(Path,`/service-role/`)].[`iam-role`,RoleName]'
q iam list-open-id-connect-providers --query 'OpenIDConnectProviderList[].[`oidc`,Arn]'
q budgets describe-budgets --account-id "$(aws sts get-caller-identity --query Account --output text)" \
  --query 'Budgets[].[`budget`,BudgetName]'
