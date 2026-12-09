"""Обробка вимірювань за типом датчика (Lab 3, завдання 3).

Кожна функція отримує сире повідомлення і попереднє значення цього датчика
(або None) і повертає (is_anomaly, details). Якщо повідомлення неможливо
обробити (наприклад, неочікувана одиниця виміру) — кидає ValidationError,
і повідомлення після 3 спроб опиниться в черзі недоставлених (DLQ).
"""
from common.schema import ValidationError


def _delta(value, previous):
    return None if previous is None else round(value - previous, 3)


def temperature(msg, previous):
    if msg["unit"] not in ("°C", "C", "celsius"):
        raise ValidationError(f"temperature unit must be °C, got {msg['unit']!r}")
    c = float(msg["value"])
    in_range = -40.0 <= c <= 85.0  # робочий діапазон типового датчика (наприклад, DS18B20 / BME280)
    delta = _delta(c, previous)
    spike = delta is not None and abs(delta) > 5.0  # стрибок > 5 °C між сусідніми вимірюваннями
    return (not in_range) or spike, {
        "celsius": round(c, 2),
        "fahrenheit": round(c * 9 / 5 + 32, 2),  # перерахунок одиниць
        "kelvin": round(c + 273.15, 2),
        "delta_from_previous": delta,
        "in_valid_range": in_range,
        "spike": spike,
    }


def humidity(msg, previous):
    if msg["unit"] not in ("%", "percent", "%RH"):
        raise ValidationError(f"humidity unit must be %, got {msg['unit']!r}")
    h = float(msg["value"])
    in_range = 0.0 <= h <= 100.0
    delta = _delta(h, previous)
    spike = delta is not None and abs(delta) > 15.0
    if h < 30:
        comfort = "dry"
    elif h <= 60:
        comfort = "comfortable"
    else:
        comfort = "humid"
    return (not in_range) or spike, {
        "relative_humidity": round(h, 2),
        "comfort": comfort,
        "delta_from_previous": delta,
        "in_valid_range": in_range,
        "spike": spike,
    }


def light(msg, previous):
    if msg["unit"] not in ("lx", "lux"):
        raise ValidationError(f"light unit must be lx, got {msg['unit']!r}")
    lux = float(msg["value"])
    in_range = 0.0 <= lux <= 120000.0
    if lux < 10:
        level = "dark"
    elif lux < 500:
        level = "indoor"
    elif lux < 10000:
        level = "overcast"
    else:
        level = "daylight"
    delta = _delta(lux, previous)
    # відносна зміна > 300 % — підозріло різкий стрибок освітленості
    spike = previous not in (None, 0) and abs(lux - previous) / abs(previous) > 3.0
    return (not in_range) or spike, {
        "lux": round(lux, 1),
        "foot_candles": round(lux / 10.7639, 2),  # перерахунок одиниць
        "level": level,
        "delta_from_previous": delta,
        "in_valid_range": in_range,
        "spike": spike,
    }


def camera(msg, previous):
    key = msg.get("object_key")
    if not isinstance(key, str) or not key.startswith("camera/"):
        raise ValidationError("camera message must contain object_key starting with 'camera/'")
    if msg["unit"] != "bytes":
        raise ValidationError(f"camera unit must be bytes, got {msg['unit']!r}")
    size = int(msg["value"])
    too_big = size > 1024 * 1024
    return too_big, {"size_bytes": size, "object_key": key, "too_big": too_big}


HANDLERS = {
    "temperature": temperature,
    "humidity": humidity,
    "light": light,
    "camera": camera,
}
