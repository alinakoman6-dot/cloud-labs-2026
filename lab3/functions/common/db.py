"""Підключення функцій до PostgreSQL (Amazon RDS).

Пароль бази у функціях не зберігається. Обробник і функція історії входять
через IAM-автентифікацію RDS: щоразу, коли відкривається нове з'єднання, роль
функції підписує короткоживучий (15 хв) токен, і він використовується як пароль.
Підписання відбувається локально, без звернення до мережі, тому функціям у VPC
без NAT не потрібен доступ до Secrets Manager. Токен приймається лише через
SSL, тож з'єднання шифрується, а сертифікат RDS перевіряється за CA-бандлом
`rds-ca.pem`, який build.sh кладе поруч із цим модулем.

Кожна функція має власного користувача бази з мінімальними правами
(iot_writer — запис вимірювань, iot_reader — лише читання). Пароль
адміністратора потрібен тільки функції migrate, яка отримує його в тілі
виклику з Terraform, а не в змінних середовища.

З'єднання створюється поза обробником і перевикористовується між викликами
того самого середовища виконання (warm start). Кількість одночасних з'єднань
до бази обмежена кількістю одночасних екземплярів функції, яку ми свідомо
обмежуємо (maximum_concurrency у event source mapping).
"""
import os
import pathlib
import ssl

import pg8000.native

_conn = None
_CA_BUNDLE = pathlib.Path(__file__).with_name("rds-ca.pem")


def _ssl_context():
    """SSL з перевіркою сертифіката RDS; без CA-бандла (локальний запуск) — без SSL."""
    if not _CA_BUNDLE.exists():
        return None
    return ssl.create_default_context(cafile=str(_CA_BUNDLE))


def _iam_token(host, port, user):
    import boto3  # є в рантаймі Lambda; імпортуємо лише тут, щоб локальні тести його не вимагали

    rds = boto3.client("rds", region_name=os.environ.get("AWS_REGION", "eu-central-1"))
    return rds.generate_db_auth_token(DBHostname=host, Port=port, DBUsername=user)


def get_conn(password=None):
    """Повертає відкрите з'єднання. `password` передає лише migrate (адміністратор)."""
    global _conn
    if _conn is None:
        host = os.environ["DB_HOST"]
        port = int(os.environ.get("DB_PORT", "5432"))
        user = os.environ["DB_USER"]
        if password is None:
            if os.environ.get("DB_AUTH", "iam") == "iam":
                password = _iam_token(host, port, user)
            else:
                password = os.environ["DB_PASSWORD"]  # лише для локального запуску
        _conn = pg8000.native.Connection(
            host=host,
            port=port,
            database=os.environ["DB_NAME"],
            user=user,
            password=password,
            ssl_context=_ssl_context(),
            timeout=10,
            application_name=os.environ.get("AWS_LAMBDA_FUNCTION_NAME", "local"),
        )
    return _conn


def reset():
    """Закрити з'єднання після помилки — наступний виклик відкриє нове (з новим токеном)."""
    global _conn
    try:
        if _conn is not None:
            _conn.close()
    except Exception:  # noqa: BLE001
        pass
    _conn = None
