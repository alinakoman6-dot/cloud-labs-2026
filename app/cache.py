"""Кешування за схемою cache-aside (Lab 2, завдання 5).

1. Сервіс шукає значення в Redis за ключем.
2. Якщо воно є (TTL ще не сплив) — повертає його (cache hit).
3. Інакше читає з бази, кладе в Redis з TTL і повертає (cache miss).

Кеш можна вмикати/вимикати під час роботи (PUT /cache/config) без
перезапуску: прапорець зберігається в Redis і перечитується кожним екземпляром
не частіше ніж раз на 5 секунд.
"""
import json
import logging
import time

from app import metrics
from app.config import Config
from app.redis_client import get_redis

log = logging.getLogger(__name__)

FLAG_KEY = "config:cache_enabled"
_flag_cache = {"value": None, "read_at": 0.0}


def is_enabled() -> bool:
    r = get_redis()
    if r is None:
        return False
    now = time.monotonic()
    if _flag_cache["value"] is None or now - _flag_cache["read_at"] > 5:
        try:
            raw = r.get(FLAG_KEY)
            _flag_cache["value"] = Config.CACHE_ENABLED_DEFAULT if raw is None else raw == "1"
        except Exception:  # noqa: BLE001
            _flag_cache["value"] = False
        _flag_cache["read_at"] = now
    return bool(_flag_cache["value"])


def set_enabled(enabled: bool):
    r = get_redis()
    if r is None:
        raise RuntimeError("Redis is not configured")
    r.set(FLAG_KEY, "1" if enabled else "0")
    _flag_cache["value"] = enabled
    _flag_cache["read_at"] = time.monotonic()


def get_or_load(key: str, loader, ttl: int | None = None):
    """Повертає (дані, 'HIT'|'MISS'|'BYPASS')."""
    ttl = ttl or Config.CACHE_TTL_SECONDS
    if not is_enabled():
        return loader(), "BYPASS"
    r = get_redis()
    try:
        cached = r.get(key)
        if cached is not None:
            metrics.count_hit()
            return json.loads(cached), "HIT"
    except Exception as exc:  # noqa: BLE001 — Redis недоступний: працюємо без кешу
        log.warning("cache read failed: %s", exc)
        return loader(), "BYPASS"

    metrics.count_miss()
    data = loader()
    try:
        r.set(key, json.dumps(data, default=str), ex=ttl)
    except Exception as exc:  # noqa: BLE001
        log.warning("cache write failed: %s", exc)
    return data, "MISS"


def invalidate_prefix(prefix: str):
    """Видалити всі ключі з префіксом (інвалідація після запису)."""
    r = get_redis()
    if r is None:
        return
    try:
        keys = list(r.scan_iter(match=f"{prefix}*", count=100))
        if keys:
            r.delete(*keys)
    except Exception as exc:  # noqa: BLE001
        log.warning("cache invalidation failed: %s", exc)
