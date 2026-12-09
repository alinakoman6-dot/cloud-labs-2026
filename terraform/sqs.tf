# Lab 2, бонус 6: черга для асинхронного створення записів
resource "aws_sqs_queue" "children_dlq" {
  name                      = "${local.name}-children-dlq"
  message_retention_seconds = 1209600
}

resource "aws_sqs_queue" "children" {
  name                       = "${local.name}-children"
  visibility_timeout_seconds = 60
  receive_wait_time_seconds  = 10 # long polling
  message_retention_seconds  = 345600
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.children_dlq.arn
    maxReceiveCount     = 5
  })
}
