from flask import Blueprint, jsonify, request

from app.auth import check_credentials, issue_token
from app.config import Config

bp = Blueprint("auth", __name__)


@bp.post("/auth/login")
def login():
    """Отримати JWT-токен
    ---
    tags: [auth]
    parameters:
      - in: body
        name: body
        required: true
        schema:
          type: object
          required: [username, password]
          properties:
            username: {type: string, example: admin}
            password: {type: string}
    responses:
      200:
        description: Токен доступу
      401:
        description: Невірний логін або пароль
    """
    body = request.get_json(silent=True) or {}
    if not check_credentials(body.get("username", ""), body.get("password", "")):
        return jsonify(error="invalid credentials"), 401
    return jsonify(
        access_token=issue_token(body["username"]),
        token_type="Bearer",
        expires_in=Config.JWT_TTL_MINUTES * 60,
    )
