"""Функція-диспетчер: тригер — нові повідомлення в черзі SQS (Lab 3, завдання 3).

Для кожного повідомлення пачки:
  1. розбір і валідація JSON;
  2. збереження сирого повідомлення в DynamoDB (бонус 6), умовний запис —
     повтор не перезаписує дані;
  3. обробка за sensor_type (processors.HANDLERS);
  4. запис у PostgreSQL з ON CONFLICT DO NOTHING — повторна доставка
     того самого вимірювання не створює дубля.

Відповідь у форматі partial batch response: повертаються лише id повідомлень,
які не вдалося обробити; лише вони повернуться в чергу, а після 3 невдалих
спроб SQS перемістить їх у DLQ (бонус 5). Решта пачки вважається успішною.
"""
import json
import os
import time

import boto3
from botocore.exceptions import ClientError

from common import db
from common.schema import ValidationError, parse_time, validate
from processors import HANDLERS

RAW_TABLE = os.environ.get("RAW_TABLE", "")
_dynamo = boto3.resource("dynamodb").Table(RAW_TABLE) if RAW_TABLE else None

PREVIOUS_SQL = (
    "SELECT value FROM measurements WHERE sensor_id = :sid AND measured_at < :ts "
    "ORDER BY measured_at DESC LIMIT 1"
)
UPSERT_SENSOR_SQL = (
    "INSERT INTO sensors (sensor_id, sensor_type, lat, lon) VALUES (:sid, :stype, :lat, :lon) "
    "ON CONFLICT (sensor_id) DO UPDATE SET lat = EXCLUDED.lat, lon = EXCLUDED.lon, last_seen = now()"
)
INSERT_SQL = (
    "INSERT INTO measurements (sensor_id, sensor_type, measured_at, value, unit, lat, lon, "
    "                          is_anomaly, details, object_key, message_id) "
    "VALUES (:sid, :stype, :ts, :value, :unit, :lat, :lon, :anomaly, CAST(:details AS jsonb), :okey, :mid) "
    "ON CONFLICT (sensor_id, measured_at) DO NOTHING RETURNING id"
)


def _save_raw(msg, message_id):
    if _dynamo is None:
        return
    item = json.loads(json.dumps(msg), parse_float=str)  # DynamoDB не приймає float -> зберігаємо як рядок
    item.update({
        "sensor_id": msg["sensor_id"],
        "measured_at": msg["measured_at"],
        "value": str(msg["value"]),
        "message_id": message_id,
        "received_at": int(time.time()),
        "expires_at": int(time.time()) + 30 * 24 * 3600,  # TTL: сирі дані зберігаються 30 днів
    })
    try:
        _dynamo.put_item(Item=item, ConditionExpression="attribute_not_exists(sensor_id)")
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise  # справжня помилка — повідомлення буде повторено


def process_record(record):
    """Повертає 'inserted' | 'duplicate'. Кидає виняток, якщо обробка не вдалась."""
    try:
        msg = validate(json.loads(record["body"]))
    except json.JSONDecodeError as exc:
        raise ValidationError(f"body is not valid JSON: {exc}") from exc

    ts = parse_time(msg["measured_at"])
    _save_raw(msg, record["messageId"])

    conn = db.get_conn()
    prev_rows = conn.run(PREVIOUS_SQL, sid=msg["sensor_id"], ts=ts)
    previous = prev_rows[0][0] if prev_rows else None
    is_anomaly, details = HANDLERS[msg["sensor_type"]](msg, previous)

    conn.run("BEGIN")
    try:
        conn.run(UPSERT_SENSOR_SQL, sid=msg["sensor_id"], stype=msg["sensor_type"],
                 lat=msg["location"]["lat"], lon=msg["location"]["lon"])
        rows = conn.run(INSERT_SQL, sid=msg["sensor_id"], stype=msg["sensor_type"], ts=ts,
                        value=float(msg["value"]), unit=msg["unit"],
                        lat=msg["location"]["lat"], lon=msg["location"]["lon"],
                        anomaly=is_anomaly, details=json.dumps(details), okey=msg.get("object_key"),
                        mid=record["messageId"])
        conn.run("COMMIT")
    except Exception:
        conn.run("ROLLBACK")
        raise
    return ("inserted" if rows else "duplicate"), is_anomaly


def handler(event, _context):
    stats = {"received": len(event.get("Records", [])), "inserted": 0, "duplicate": 0,
             "anomalies": 0, "failed": 0, "by_type": {}}
    failures = []
    for record in event.get("Records", []):
        try:
            result, anomaly = process_record(record)
            stats[result] += 1
            stats["anomalies"] += int(anomaly)
            stype = json.loads(record["body"]).get("sensor_type")
            stats["by_type"][stype] = stats["by_type"].get(stype, 0) + 1
        except ValidationError as exc:
            stats["failed"] += 1
            failures.append({"itemIdentifier": record["messageId"]})
            print(json.dumps({"level": "ERROR", "event": "invalid_message", "message_id": record["messageId"],
                              "receive_count": record.get("attributes", {}).get("ApproximateReceiveCount"),
                              "error": str(exc), "body": record["body"][:500]}, ensure_ascii=False))
        except Exception as exc:  # noqa: BLE001 — збій бази/мережі: повторимо пізніше
            db.reset()
            stats["failed"] += 1
            failures.append({"itemIdentifier": record["messageId"]})
            print(json.dumps({"level": "ERROR", "event": "processing_failed", "message_id": record["messageId"],
                              "error": repr(exc)}))
    print(json.dumps({"level": "INFO", "event": "batch_processed", **stats}))
    return {"batchItemFailures": failures}
