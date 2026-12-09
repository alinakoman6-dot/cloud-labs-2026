"""Спільний клієнт Redis (кеш, лічильники, ідемпотентність, статуси операцій)."""
import logging

import redis

from app.config import Config

log = logging.getLogger(__name__)
_client = None


def get_redis():
    """Повертає клієнт Redis або None, якщо Redis не налаштований."""
    global _client
    if not Config.REDIS_URL:
        return None
    if _client is None:
        _client = redis.Redis.from_url(
            Config.REDIS_URL,
            socket_timeout=0.5,
            socket_connect_timeout=0.5,
            health_check_interval=30,
            decode_responses=True,
        )
    return _client
