"""Підключення функцій до PostgreSQL (Amazon RDS).

З'єднання створюється поза обробником і перевикористовується між викликами
того самого середовища виконання (warm start). Кількість одночасних з'єднань
до бази обмежена кількістю одночасних екземплярів функції, яку ми свідомо
обмежуємо (maximum_concurrency у event source mapping і reserved concurrency).
"""
import os

import pg8000.native

_conn = None


def get_conn():
    global _conn
    if _conn is None:
        _conn = pg8000.native.Connection(
            host=os.environ["DB_HOST"],
            port=int(os.environ.get("DB_PORT", "5432")),
            database=os.environ["DB_NAME"],
            user=os.environ["DB_USER"],
            password=os.environ["DB_PASSWORD"],
            timeout=10,
            application_name=os.environ.get("AWS_LAMBDA_FUNCTION_NAME", "local"),
        )
    return _conn


def reset():
    """Закрити з'єднання після помилки — наступний виклик відкриє нове."""
    global _conn
    try:
        if _conn is not None:
            _conn.close()
    except Exception:  # noqa: BLE001
        pass
    _conn = None
