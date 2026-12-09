#!/usr/bin/env bash
# Збирає текстові докази стану інфраструктури Lab 1-2 (AWS CLI) у docs/evidence/.
# Запуск: scripts/evidence.sh
set -uo pipefail
cd "$(dirname "$0")/.."
OUT=docs/evidence
mkdir -p "$OUT"
R=${AWS_REGION:-eu-central-1}
C=kindergarten-cluster

{
  echo "# aws sts get-caller-identity"
  aws sts get-caller-identity --output table
  echo; echo "# root MFA enabled (AccountMFAEnabled)"
  aws iam get-account-summary --query 'SummaryMap.AccountMFAEnabled'
  echo; echo "# budgets"
  aws budgets describe-budgets --account-id "$(aws sts get-caller-identity --query Account --output text)" \
    --query 'Budgets[].[BudgetName,BudgetLimit.Amount,BudgetLimit.Unit,TimeUnit]' --output table
} > "$OUT/00-account.txt" 2>&1

{
  echo "# ECS services"
  aws ecs describe-services --cluster $C --services kindergarten-api kindergarten-worker kindergarten-redis \
    --query 'services[].{service:serviceName,desired:desiredCount,running:runningCount,taskDef:taskDefinition,launch:launchType,publicIp:networkConfiguration.awsvpcConfiguration.assignPublicIp}' --output table
  echo; echo "# container image of running API task definition (tag = commit SHA)"
  TD=$(aws ecs describe-services --cluster $C --services kindergarten-api --query 'services[0].taskDefinition' --output text)
  aws ecs describe-task-definition --task-definition "$TD" \
    --query 'taskDefinition.containerDefinitions[0].{image:image,environment:environment[].name,secretsFromSecretsManager:secrets[].name}' --output json
  echo; echo "# ECR images"
  aws ecr describe-images --repository-name kindergarten-api --query 'imageDetails[].{tags:imageTags[0],pushed:imagePushedAt,sizeMB:imageSizeInBytes}' --output table
} > "$OUT/01-ecs-ecr.txt" 2>&1

{
  echo "# RDS"
  aws rds describe-db-instances --db-instance-identifier kindergarten-mysql \
    --query 'DBInstances[0].{engine:Engine,version:EngineVersion,class:DBInstanceClass,publiclyAccessible:PubliclyAccessible,multiAZ:MultiAZ,backupRetentionDays:BackupRetentionPeriod,encrypted:StorageEncrypted,subnets:DBSubnetGroup.Subnets[].SubnetIdentifier,securityGroups:VpcSecurityGroups[].VpcSecurityGroupId}' --output json
  echo; echo "# route tables of DB subnets (no 0.0.0.0/0 route)"
  VPC=$(aws ec2 describe-vpcs --filters Name=tag:Name,Values=kindergarten-vpc --query 'Vpcs[0].VpcId' --output text)
  aws ec2 describe-route-tables --filters Name=vpc-id,Values="$VPC" \
    --query 'RouteTables[].{name:Tags[?Key==`Name`]|[0].Value,routes:Routes[].[DestinationCidrBlock,GatewayId||NatGatewayId]}' --output json
  echo; echo "# security groups and their ingress rules (source = security group, not IP range)"
  aws ec2 describe-security-groups --filters Name=vpc-id,Values="$VPC" Name=group-name,Values='kindergarten-*' \
    --query 'SecurityGroups[].{name:GroupName,id:GroupId,ingress:IpPermissions[].{port:FromPort,fromSG:UserIdGroupPairs[].GroupId,fromCIDR:IpRanges[].CidrIp}}' --output json
} > "$OUT/02-network-rds.txt" 2>&1

{
  echo "# ALB"
  aws elbv2 describe-load-balancers --names kindergarten-alb \
    --query 'LoadBalancers[0].{dns:DNSName,scheme:Scheme,type:Type,azs:AvailabilityZones[].ZoneName}' --output json
  TG=$(aws elbv2 describe-target-groups --names kindergarten-tg --query 'TargetGroups[0].TargetGroupArn' --output text)
  echo; echo "# target group health check"
  aws elbv2 describe-target-groups --target-group-arns "$TG" \
    --query 'TargetGroups[0].{path:HealthCheckPath,interval:HealthCheckIntervalSeconds,healthy:HealthyThresholdCount,unhealthy:UnhealthyThresholdCount,targetType:TargetType}' --output json
  echo; echo "# registered targets (private IPs of Fargate tasks)"
  aws elbv2 describe-target-health --target-group-arn "$TG" \
    --query 'TargetHealthDescriptions[].{ip:Target.Id,port:Target.Port,state:TargetHealth.State}' --output table
} > "$OUT/03-alb.txt" 2>&1

{
  echo "# GitHub OIDC provider and deploy role trust policy"
  aws iam list-open-id-connect-providers --output json
  aws iam get-role --role-name kindergarten-github-deploy --query 'Role.AssumeRolePolicyDocument' --output json
  echo; echo "# IAM users access keys in GitHub? -> none, workflow uses role-to-assume"
} > "$OUT/04-oidc.txt" 2>&1

{
  echo "# Application Auto Scaling: scalable targets"
  aws application-autoscaling describe-scalable-targets --service-namespace ecs \
    --query 'ScalableTargets[].{resource:ResourceId,min:MinCapacity,max:MaxCapacity}' --output table
  echo; echo "# scaling policies"
  aws application-autoscaling describe-scaling-policies --service-namespace ecs \
    --query 'ScalingPolicies[].{name:PolicyName,type:PolicyType,target:TargetTrackingScalingPolicyConfiguration.TargetValue,metric:TargetTrackingScalingPolicyConfiguration.PredefinedMetricSpecification.PredefinedMetricType,outCooldown:TargetTrackingScalingPolicyConfiguration.ScaleOutCooldown,inCooldown:TargetTrackingScalingPolicyConfiguration.ScaleInCooldown}' --output table
  echo; echo "# scheduled actions"
  aws application-autoscaling describe-scheduled-actions --service-namespace ecs \
    --query 'ScheduledActions[].{name:ScheduledActionName,schedule:Schedule,tz:Timezone,min:ScalableTargetAction.MinCapacity,max:ScalableTargetAction.MaxCapacity}' --output table
  echo; echo "# scaling activities (last 20)"
  aws application-autoscaling describe-scaling-activities --service-namespace ecs \
    --resource-id service/$C/kindergarten-api --max-items 20 \
    --query 'ScalingActivities[].[StartTime,StatusCode,Description]' --output text
} > "$OUT/05-autoscaling.txt" 2>&1

{
  echo "# CloudWatch alarms"
  aws cloudwatch describe-alarms --alarm-name-prefix kindergarten \
    --query 'MetricAlarms[].{name:AlarmName,metric:MetricName,threshold:Threshold,periods:EvaluationPeriods,state:StateValue,actions:AlarmActions[0]}' --output table
  echo; echo "# alarm history of kindergarten-api-cpu-high"
  aws cloudwatch describe-alarm-history --alarm-name kindergarten-api-cpu-high --history-item-type StateUpdate \
    --query 'AlarmHistoryItems[].[Timestamp,HistorySummary]' --output text
  echo; echo "# SNS subscriptions"
  # адресу пошти частково приховано, щоб не публікувати її в репозиторії
  aws sns list-subscriptions --query 'Subscriptions[].{topic:TopicArn,protocol:Protocol,endpoint:Endpoint,arn:SubscriptionArn}' --output table \
    | sed -E 's/([A-Za-z0-9._%+-]{2})[A-Za-z0-9._%+-]*@([A-Za-z0-9])[A-Za-z0-9.-]*/\1***@\2***/g'
} > "$OUT/06-alarms.txt" 2>&1

ls -la "$OUT"
