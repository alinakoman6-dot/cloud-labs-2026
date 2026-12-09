"""Обробник черги SQS (Lab 2, бонус 6). Запускається окремим ECS-сервісом:

    python -m app.worker

Доставка SQS — «щонайменше один раз», тому обробка ідемпотентна: op_id
записується в таблицю async_operations в тій самій транзакції, що і вихованець;
повторне повідомлення з тим самим op_id просто підтверджується.
SIGTERM (зупинка задачі ECS) обробляється коректно: поточна пачка
дообробляється, нові повідомлення не забираються.
"""
import json
import logging
import signal
import time

import boto3

from app import db
from app.config import Config
from app.redis_client import get_redis

logging.basicConfig(level="INFO", format="%(asctime)s %(levelname)s worker %(message)s")
log = logging.getLogger("worker")
running = True


def _stop(signum, _frame):
    global running
    log.info("got signal %s, finishing current batch", signum)
    running = False


def process(message: dict):
    op_id = message["op_id"]
    p = message["payload"]
    conn = db.get_conn()
    try:
        conn.begin()
        with conn.cursor() as cur:
            cur.execute("SELECT child_id FROM async_operations WHERE op_id = %s FOR UPDATE", (op_id,))
            row = cur.fetchone()
            if row:
                conn.rollback()
                log.info("duplicate delivery of %s ignored (child_id=%s)", op_id, row["child_id"])
                return row["child_id"]
            cur.execute("INSERT INTO children (first_name, last_name, birth_date) VALUES (%s, %s, %s)",
                        (p["first_name"], p["last_name"], p["birth_date"]))
            child_id = cur.lastrowid
            cur.execute("INSERT INTO async_operations (op_id, child_id) VALUES (%s, %s)", (op_id, child_id))
        conn.commit()
        return child_id
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def main():
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    sqs = boto3.client("sqs", region_name=Config.AWS_REGION)
    r = get_redis()
    log.info("worker started, queue=%s", Config.QUEUE_URL)
    while running:
        resp = sqs.receive_message(QueueUrl=Config.QUEUE_URL, MaxNumberOfMessages=10,
                                   WaitTimeSeconds=10, VisibilityTimeout=60)
        for msg in resp.get("Messages", []):
            body = json.loads(msg["Body"])
            try:
                child_id = process(body)
                if r is not None:
                    r.set(f"op:{body['op_id']}", json.dumps({"status": "done", "child_id": child_id}), ex=86400)
                sqs.delete_message(QueueUrl=Config.QUEUE_URL, ReceiptHandle=msg["ReceiptHandle"])
            except Exception as exc:  # noqa: BLE001 — повідомлення повернеться в чергу після VisibilityTimeout
                log.exception("failed to process %s: %s", body.get("op_id"), exc)
                time.sleep(1)
    log.info("worker stopped")


if __name__ == "__main__":
    main()
