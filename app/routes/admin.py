from flask import Blueprint, jsonify, request

from app import cache, metrics
from app.auth import jwt_required
from app.config import Config

bp = Blueprint("admin", __name__)


@bp.get("/cache/stats")
def cache_stats():
    """Статистика кешу: влучання, промахи, частка влучань, запити до бази
    ---
    tags: [cache]
    responses:
      200: {description: Лічильники (спільні для всіх екземплярів, зберігаються в Redis)}
    """
    return jsonify(enabled=cache.is_enabled(), ttl_seconds=Config.CACHE_TTL_SECONDS,
                   invalidate_on_write=Config.CACHE_INVALIDATE_ON_WRITE, **metrics.snapshot())


@bp.post("/cache/stats/reset")
@jwt_required
def cache_stats_reset():
    """Обнулити лічильники перед прогоном тесту
    ---
    tags: [cache]
    security: [{Bearer: []}]
    responses:
      204: {description: Обнулено}
    """
    metrics.reset()
    return "", 204


@bp.put("/cache/config")
@jwt_required
def cache_config():
    """Увімкнути або вимкнути кеш для всіх екземплярів без перезапуску
    ---
    tags: [cache]
    security: [{Bearer: []}]
    parameters:
      - in: body
        name: body
        required: true
        schema:
          type: object
          properties:
            enabled: {type: boolean}
    responses:
      200: {description: Новий стан}
    """
    body = request.get_json(silent=True) or {}
    if not isinstance(body.get("enabled"), bool):
        return jsonify(error="field 'enabled' (boolean) is required"), 400
    cache.set_enabled(body["enabled"])
    cache.invalidate_prefix("children:list:")
    return jsonify(enabled=body["enabled"])
