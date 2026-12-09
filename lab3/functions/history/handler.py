"""GET /sensors/{sensor_id}/history?from=&to=&limit=&source=rds|dynamodb (Lab 3, завдання 4, бонус 6).

Повертає вимірювання датчика за проміжок часу у зворотному хронологічному
порядку. Для камери (бонус 7) кожен елемент містить підписаний URL для
читання зображення з S3 з обмеженим терміном дії.
"""
import datetime as dt
import json
import os
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key

from common import db
from common.schema import ValidationError, parse_time

RAW_TABLE = os.environ.get("RAW_TABLE", "")
BUCKET = os.environ.get("IMAGES_BUCKET", "")
URL_TTL = int(os.environ.get("DOWNLOAD_URL_TTL", "600"))
MAX_LIMIT = 1000

_s3 = boto3.client("s3", config=boto3.session.Config(signature_version="s3v4",
                                                      s3={"addressing_style": "virtual"}))
_dynamo = boto3.resource("dynamodb").Table(RAW_TABLE) if RAW_TABLE else None

HISTORY_SQL = (
    "SELECT measured_at, sensor_type, value, unit, lat, lon, is_anomaly, details, object_key "
    "FROM measurements WHERE sensor_id = :sid AND measured_at >= :t_from AND measured_at <= :t_to "
    "ORDER BY measured_at DESC LIMIT :lim"
)


def _resp(status, body):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json; charset=utf-8"},
        "body": json.dumps(body, ensure_ascii=False, default=_json_default),
    }


def _json_default(o):
    if isinstance(o, Decimal):
        return float(o)
    if isinstance(o, dt.datetime):
        return o.astimezone(dt.timezone.utc).isoformat().replace("+00:00", "Z")
    raise TypeError(type(o))


def _iso(ts):
    return ts.astimezone(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _image_url(key):
    if not key or not BUCKET:
        return None
    return _s3.generate_presigned_url("get_object", Params={"Bucket": BUCKET, "Key": key}, ExpiresIn=URL_TTL)


def _parse_params(event):
    params = event.get("queryStringParameters") or {}
    now = dt.datetime.now(dt.timezone.utc)
    t_to = parse_time(params["to"]) if params.get("to") else now
    t_from = parse_time(params["from"]) if params.get("from") else t_to - dt.timedelta(hours=1)
    if t_from > t_to:
        raise ValidationError("'from' must be earlier than 'to'")
    try:
        limit = int(params.get("limit", "100"))
    except ValueError as exc:
        raise ValidationError("'limit' must be an integer") from exc
    if not 1 <= limit <= MAX_LIMIT:
        raise ValidationError(f"'limit' must be between 1 and {MAX_LIMIT}")
    source = params.get("source", "rds")
    if source not in ("rds", "dynamodb"):
        raise ValidationError("'source' must be 'rds' or 'dynamodb'")
    return t_from, t_to, limit, source


def from_rds(sensor_id, t_from, t_to, limit):
    rows = db.get_conn().run(HISTORY_SQL, sid=sensor_id, t_from=t_from, t_to=t_to, lim=limit)
    items = []
    for measured_at, stype, value, unit, lat, lon, anomaly, details, okey in rows:
        item = {"measured_at": _iso(measured_at), "sensor_type": stype, "value": value, "unit": unit,
                "location": {"lat": lat, "lon": lon}, "is_anomaly": anomaly,
                "details": details if isinstance(details, dict) else json.loads(details or "{}")}
        if okey:
            item["object_key"] = okey
            item["image_url"] = _image_url(okey)
        items.append(item)
    return items


def from_dynamodb(sensor_id, t_from, t_to, limit):
    # Query за ключем розділу + діапазон ключа сортування; ScanIndexForward=False — від нових до старих.
    # ISO-рядки однакового формату сортуються лексикографічно так само, як за часом.
    resp = _dynamo.query(
        KeyConditionExpression=Key("sensor_id").eq(sensor_id)
        & Key("measured_at").between(_iso(t_from), _iso(t_to)),
        ScanIndexForward=False,
        Limit=limit,
    )
    items = []
    for it in resp["Items"]:
        item = {"measured_at": it["measured_at"], "sensor_type": it.get("sensor_type"),
                "value": float(it["value"]), "unit": it.get("unit"),
                "location": {k: float(v) for k, v in it.get("location", {}).items()},
                "message_id": it.get("message_id")}
        if it.get("object_key"):
            item["object_key"] = it["object_key"]
            item["image_url"] = _image_url(it["object_key"])
        items.append(item)
    return items


def handler(event, _context):
    sensor_id = (event.get("pathParameters") or {}).get("sensor_id")
    if not sensor_id:
        return _resp(400, {"error": "sensor_id is required"})
    try:
        t_from, t_to, limit, source = _parse_params(event)
    except ValidationError as exc:
        return _resp(400, {"error": "validation_failed", "message": str(exc)})

    try:
        if source == "dynamodb":
            items = from_dynamodb(sensor_id, t_from, t_to, limit)
        else:
            items = from_rds(sensor_id, t_from, t_to, limit)
    except Exception as exc:  # noqa: BLE001
        db.reset()
        print(json.dumps({"level": "ERROR", "event": "history_failed", "error": repr(exc)}))
        return _resp(500, {"error": "internal error"})

    return _resp(200, {"sensor_id": sensor_id, "source": source, "from": _iso(t_from), "to": _iso(t_to),
                       "count": len(items), "items": items})
