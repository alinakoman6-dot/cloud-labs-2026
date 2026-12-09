"""Лічильники для звіту про кеш: влучання, промахи, запити до бази.

Лічильники зберігаються в Redis, тому вони спільні для всіх екземплярів
сервісу (локальний лічильник у пам'яті показав би дані лише одного екземпляра).
Будь-яка помилка Redis ігнорується: метрики не мають ламати запит.
"""
from app.redis_client import get_redis

KEY_HITS = "stats:cache_hits"
KEY_MISSES = "stats:cache_misses"
KEY_DB = "stats:db_queries"


def _incr(key):
    r = get_redis()
    if r is None:
        return
    try:
        r.incr(key)
    except Exception:  # noqa: BLE001
        pass


def count_hit():
    _incr(KEY_HITS)


def count_miss():
    _incr(KEY_MISSES)


def count_db_query():
    _incr(KEY_DB)


def snapshot():
    r = get_redis()
    if r is None:
        return {"redis": "not configured"}
    hits, misses, db = (int(v or 0) for v in r.mget(KEY_HITS, KEY_MISSES, KEY_DB))
    total = hits + misses
    return {
        "cache_hits": hits,
        "cache_misses": misses,
        "hit_ratio": round(hits / total, 4) if total else None,
        "db_queries": db,
    }


def reset():
    r = get_redis()
    if r is not None:
        r.delete(KEY_HITS, KEY_MISSES, KEY_DB)
