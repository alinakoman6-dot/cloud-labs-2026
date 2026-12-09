"""JWT-автентифікація (Lab 1, бонусне завдання 6).

POST /auth/login видає токен HS256; декоратор @jwt_required перевіряє підпис,
термін дії та видавця на стороні сервісу і повертає 401 без валідного токена.
Секрет підпису і пароль адміністратора приходять зі змінних середовища
(у хмарі — з AWS Secrets Manager через ECS).
"""
import datetime as dt
import hmac
from functools import wraps

import jwt
from flask import g, jsonify, request

from app.config import Config

ISSUER = "kindergarten-api"


def issue_token(username: str) -> str:
    now = dt.datetime.now(dt.timezone.utc)
    payload = {
        "sub": username,
        "iss": ISSUER,
        "iat": now,
        "exp": now + dt.timedelta(minutes=Config.JWT_TTL_MINUTES),
    }
    return jwt.encode(payload, Config.JWT_SECRET, algorithm="HS256")


def check_credentials(username: str, password: str) -> bool:
    if not Config.ADMIN_PASSWORD or not username or not password:
        return False
    user_ok = hmac.compare_digest(username, Config.ADMIN_USERNAME)
    pass_ok = hmac.compare_digest(password, Config.ADMIN_PASSWORD)
    return user_ok and pass_ok


def jwt_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            return jsonify(error="unauthorized", message="Bearer token is missing"), 401
        token = header.removeprefix("Bearer ").strip()
        try:
            claims = jwt.decode(
                token, Config.JWT_SECRET, algorithms=["HS256"], issuer=ISSUER,
                options={"require": ["exp", "iat", "sub"]},
            )
        except jwt.ExpiredSignatureError:
            return jsonify(error="unauthorized", message="Token expired"), 401
        except jwt.InvalidTokenError:
            return jsonify(error="unauthorized", message="Invalid token"), 401
        g.user = claims["sub"]
        return view(*args, **kwargs)

    return wrapper
