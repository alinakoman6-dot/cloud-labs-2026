"""POST /camera/upload-url — видає одноразовий підписаний URL для завантаження знімка в S3 (бонус 7).

Тіло запиту: {"sensor_id": "cam-01", "content_type": "image/png"}.
Відповідь: {"upload_url", "object_key", "expires_in", "headers"}.
URL дозволяє лише PUT одного конкретного об'єкта протягом UPLOAD_URL_TTL секунд;
розмір обмежується перевіркою в обробнику (camera.size <= 1 МБ) і в емуляторі.
"""
import datetime as dt
import json
import os
import re
import uuid

import boto3

BUCKET = os.environ["IMAGES_BUCKET"]
TTL = int(os.environ.get("UPLOAD_URL_TTL", "300"))
ALLOWED_TYPES = {"image/png": "png", "image/jpeg": "jpg"}
_s3 = boto3.client("s3", config=boto3.session.Config(signature_version="s3v4",
                                                      s3={"addressing_style": "virtual"}))


def _resp(status, body):
    return {"statusCode": status, "headers": {"Content-Type": "application/json"}, "body": json.dumps(body)}


def handler(event, _context):
    try:
        body = json.loads(event.get("body") or "{}")
    except json.JSONDecodeError:
        return _resp(400, {"error": "body must be JSON"})
    sensor_id = body.get("sensor_id", "")
    content_type = body.get("content_type", "image/png")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", sensor_id or ""):
        return _resp(400, {"error": "sensor_id must match [A-Za-z0-9_-]{1,64}"})
    if content_type not in ALLOWED_TYPES:
        return _resp(400, {"error": f"content_type must be one of {sorted(ALLOWED_TYPES)}"})

    now = dt.datetime.now(dt.timezone.utc)
    key = f"camera/{sensor_id}/{now:%Y/%m/%d}/{now:%H%M%S}-{uuid.uuid4().hex[:8]}.{ALLOWED_TYPES[content_type]}"
    url = _s3.generate_presigned_url(
        "put_object",
        Params={"Bucket": BUCKET, "Key": key, "ContentType": content_type},
        ExpiresIn=TTL,
    )
    return _resp(200, {"upload_url": url, "object_key": key, "expires_in": TTL,
                       "headers": {"Content-Type": content_type}})
