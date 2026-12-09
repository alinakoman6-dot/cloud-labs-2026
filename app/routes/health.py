from flask import Blueprint, jsonify

from app import db
from app.config import Config

bp = Blueprint("health", __name__)


@bp.get("/")
def index():
    """Інформація про сервіс
    ---
    tags: [service]
    responses:
      200:
        description: Назва, версія (хеш коміту) і посилання на документацію
    """
    return jsonify(
        service="kindergarten-api",
        version=Config.APP_VERSION,
        message="Kindergarten REST API v2: deployed automatically by GitHub Actions (CD demo)",
        docs="/apidocs/",
    )


@bp.get("/health")
def health():
    """Liveness-перевірка для балансувальника (не звертається до бази)
    ---
    tags: [service]
    responses:
      200:
        description: Сервіс живий
    """
    return jsonify(status="ok", version=Config.APP_VERSION)


@bp.get("/health/db")
def health_db():
    """Перевірка з'єднання з базою даних
    ---
    tags: [service]
    responses:
      200:
        description: База доступна
      503:
        description: База недоступна
    """
    try:
        row = db.fetch_one("SELECT VERSION() AS version, NOW() AS db_time")
        return jsonify(status="ok", mysql=row["version"], db_time=str(row["db_time"]))
    except Exception as exc:  # noqa: BLE001
        return jsonify(status="error", error=str(exc)), 503
