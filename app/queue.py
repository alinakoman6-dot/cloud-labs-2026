"""Відправлення повідомлень у SQS (Lab 2, бонус 6)."""
import json

import boto3

from app.config import Config

_sqs = None


def _client():
    global _sqs
    if _sqs is None:
        _sqs = boto3.client("sqs", region_name=Config.AWS_REGION)
    return _sqs


def send_message(body: dict):
    _client().send_message(QueueUrl=Config.QUEUE_URL, MessageBody=json.dumps(body, ensure_ascii=False))
