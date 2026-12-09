# Сповіщення (Lab 2, завдання 4)

## Умова і канал доставки

[`terraform/monitoring.tf`](../terraform/monitoring.tf):

```hcl
resource "aws_cloudwatch_metric_alarm" "cpu_high" {
  alarm_name          = "kindergarten-api-cpu-high"
  namespace           = "AWS/ECS"
  metric_name         = "CPUUtilization"          # середній CPU сервісу API
  statistic           = "Average"
  period              = 60                        # точки по 1 хв
  evaluation_periods  = 2                         # оцінюємо 2 останні точки
  datapoints_to_alarm = 2                         # обидві мають бути > 70 %  →  «протягом 2 хвилин»
  threshold           = 70
  comparison_operator = "GreaterThanThreshold"
  alarm_actions       = [aws_sns_topic.alerts.arn]  # лист «ALARM»
  ok_actions          = [aws_sns_topic.alerts.arn]  # лист «OK» при поверненні до норми
}
```

Канал: SNS-тема `kindergarten-alerts` + підписка `email` на `komar.alina080@gmail.com` (`aws_sns_topic_subscription.email`). Після першого `apply` надійшов лист «AWS Notification - Subscription Confirmation»; підписку підтверджено переходом за посиланням з листа.

### Чому саме ця умова

Обрано **CPU > 70 % протягом 2 хвилин**:
- 70 % вище за ціль автомасштабування (60 %). У штатному режимі target tracking тримає CPU біля 60 %, і лист не надходить. Він сигналізує, що масштабування не встигає за ростом або сервіс уже на максимумі 4 задач і далі деградуватиме.
- На 0.25 vCPU вище 70–80 % латентність Python-сервісу починає зростати нелінійно, тобто це ранній індикатор проблем для користувачів.
- Вимога «2 хвилини поспіль» (2 з 2 точок) відсікає короткі піки (старт задачі, GC, разовий важкий запит) і запобігає flapping.
- `treat_missing_data = notBreaching`: відсутність даних (наприклад, коли задача перезапускається) не вважається проблемою.

Додатково налаштовані (бонус Lab 1): `kindergarten-alb-no-healthy-targets` (немає здорових цілей 2 хв) і `kindergarten-api-5xx` (≥ 10 відповідей 5xx за хвилину).

## Листи під час прогону

<!--ALERT-RESULTS-->
