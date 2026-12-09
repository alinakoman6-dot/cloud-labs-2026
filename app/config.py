"""Конфігурація застосунку. Усі значення — лише зі змінних середовища.

Паролі та ключі ніколи не мають значень за замовчуванням у коді: локально їх
дає файл .env (у .gitignore), у хмарі — ECS з AWS Secrets Manager.
"""
import os


def _bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


class Config:
    APP_VERSION = os.environ.get("APP_VERSION", "dev")

    # База даних (MySQL 8 локально / Amazon RDS for MySQL у хмарі)
    DB_HOST = os.environ.get("DB_HOST", "localhost")
    DB_PORT = int(os.environ.get("DB_PORT", "3306"))
    DB_NAME = os.environ.get("DB_NAME", "kindergartens")
    DB_USER = os.environ.get("DB_USER", "admin")
    DB_PASSWORD = os.environ.get("DB_PASSWORD")  # обов'язково ззовні
    DB_POOL_SIZE = int(os.environ.get("DB_POOL_SIZE", "8"))
    RUN_MIGRATIONS = _bool("RUN_MIGRATIONS", True)

    # Кеш (Redis). Порожній REDIS_URL = кеш вимкнено повністю.
    REDIS_URL = os.environ.get("REDIS_URL", "")
    CACHE_ENABLED_DEFAULT = _bool("CACHE_ENABLED", True)
    CACHE_TTL_SECONDS = int(os.environ.get("CACHE_TTL_SECONDS", "45"))
    CACHE_INVALIDATE_ON_WRITE = _bool("CACHE_INVALIDATE_ON_WRITE", False)

    # Автентифікація (JWT, HS256)
    JWT_SECRET = os.environ.get("JWT_SECRET")
    JWT_TTL_MINUTES = int(os.environ.get("JWT_TTL_MINUTES", "120"))
    ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
    ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD")

    # Черга (бонус Lab 2, завдання 6)
    QUEUE_URL = os.environ.get("QUEUE_URL", "")
    AWS_REGION = os.environ.get("AWS_REGION", "eu-central-1")
