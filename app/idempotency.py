"""Ідемпотентність операцій запису за заголовком Idempotency-Key (Lab 2, бонус 7).

- Перший запит із ключем виконується, а його відповідь (код + тіло) зберігається
  в Redis на 24 години.
- Повторний запит із тим самим ключем і тим самим тілом отримує збережену
  відповідь без повторного виконання (заголовок Idempotent-Replayed: true).
- Той самий ключ з іншим тілом -> 422; запит, поки перший ще виконується -> 409.
"""
import hashlib
import json
from functools import wraps

from flask import g, jsonify, make_response, request

from app.redis_client import get_redis

TTL_SECONDS = 24 * 60 * 60


def _replay(stored):
    resp = make_response(stored["body"], stored["status"])
    resp.headers["Content-Type"] = "application/json"
    resp.headers["Idempotent-Replayed"] = "true"
    return resp


def idempotent(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        key = request.headers.get("Idempotency-Key")
        r = get_redis()
        if not key or r is None:
            return view(*args, **kwargs)

        user = getattr(g, "user", "anonymous")
        redis_key = "idem:" + hashlib.sha256(f"{user}|{request.path}|{key}".encode()).hexdigest()
        fingerprint = hashlib.sha256(request.get_data()).hexdigest()

        placeholder = json.dumps({"state": "in_progress", "fingerprint": fingerprint})
        if not r.set(redis_key, placeholder, nx=True, ex=TTL_SECONDS):
            stored = json.loads(r.get(redis_key) or "{}")
            if stored.get("fingerprint") != fingerprint:
                return jsonify(error="Idempotency-Key was already used with a different request body"), 422
            if stored.get("state") == "done":
                return _replay(stored)
            return jsonify(error="A request with this Idempotency-Key is still in progress"), 409

        try:
            resp = make_response(view(*args, **kwargs))
        except Exception:
            r.delete(redis_key)  # дозволяємо повторити запит після збою
            raise
        if resp.status_code >= 500:
            r.delete(redis_key)
        else:
            r.set(redis_key, json.dumps({
                "state": "done",
                "fingerprint": fingerprint,
                "status": resp.status_code,
                "body": resp.get_data(as_text=True),
            }), ex=TTL_SECONDS)
        return resp

    return wrapper
