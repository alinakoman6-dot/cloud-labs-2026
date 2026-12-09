"""Спільна схема повідомлення датчика і перевірка полів (дзеркалить модель API Gateway).

API Gateway відсікає некоректні запити ще до черги (400), але функція
перевіряє повідомлення повторно: у чергу можна написати й в обхід шлюзу,
а обробник не має довіряти вхідним даним.
"""
import datetime as dt

SENSOR_TYPES = ("temperature", "humidity", "light", "camera")


class ValidationError(ValueError):
    """Повідомлення некоректне — повторна обробка не допоможе."""


def parse_time(value: str) -> dt.datetime:
    if not isinstance(value, str) or not value.endswith("Z"):
        raise ValidationError("measured_at must be ISO 8601 UTC string ending with 'Z'")
    try:
        ts = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValidationError(f"measured_at is not ISO 8601: {value}") from exc
    return ts.astimezone(dt.timezone.utc)


def validate(msg: dict) -> dict:
    if not isinstance(msg, dict):
        raise ValidationError("message must be a JSON object")
    missing = [f for f in ("sensor_id", "sensor_type", "value", "unit", "location", "measured_at") if f not in msg]
    if missing:
        raise ValidationError(f"missing fields: {', '.join(missing)}")
    if not isinstance(msg["sensor_id"], str) or not 1 <= len(msg["sensor_id"]) <= 64:
        raise ValidationError("sensor_id must be a non-empty string up to 64 chars")
    if msg["sensor_type"] not in SENSOR_TYPES:
        raise ValidationError(f"sensor_type must be one of {SENSOR_TYPES}")
    if isinstance(msg["value"], bool) or not isinstance(msg["value"], (int, float)):
        raise ValidationError("value must be a number")
    if not isinstance(msg["unit"], str):
        raise ValidationError("unit must be a string")
    loc = msg["location"]
    if not isinstance(loc, dict) or not all(isinstance(loc.get(k), (int, float)) for k in ("lat", "lon")):
        raise ValidationError("location must be an object with numeric lat and lon")
    if not (-90 <= loc["lat"] <= 90 and -180 <= loc["lon"] <= 180):
        raise ValidationError("location out of range")
    parse_time(msg["measured_at"])
    return msg
