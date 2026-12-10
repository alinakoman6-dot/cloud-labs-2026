"""Створення схеми бази і користувачів функцій. Викликається з Terraform (aws_lambda_invocation)
після створення RDS, тому база готова до роботи одразу після `terraform apply` без ручних дій.

Пароль адміністратора приходить у тілі виклику (`master_password`), а не в змінних середовища:
так його не видно в налаштуваннях функції. Інші функції входять через IAM-автентифікацію
(див. common/db.py) під власними користувачами з мінімальними правами."""
import json
import os
import pathlib

from common import db

# користувач бази -> права. GRANT rds_iam дозволяє вхід лише IAM-токеном (без пароля).
APP_USERS = {
    "iot_writer": [  # processor: довідник датчиків + запис вимірювань (+ попереднє значення)
        "GRANT SELECT, INSERT, UPDATE ON sensors TO iot_writer",
        "GRANT SELECT, INSERT ON measurements TO iot_writer",
        "GRANT USAGE ON SEQUENCE measurements_id_seq TO iot_writer",
    ],
    "iot_reader": [  # history: лише читання
        "GRANT SELECT ON sensors, measurements TO iot_reader",
    ],
}


def _statements(sql):
    # прибираємо коментарі (у них можуть бути «;»), потім ділимо на інструкції
    code = "\n".join(line.split("--", 1)[0] for line in sql.splitlines())
    return [s.strip() for s in code.split(";") if s.strip()]


def handler(event, _context):
    conn = db.get_conn(password=event.get("master_password"))
    schema = (pathlib.Path(__file__).parent / "common" / "schema.sql").read_text(encoding="utf-8")
    for stmt in _statements(schema):
        conn.run(stmt)

    database = os.environ["DB_NAME"]
    for user, grants in APP_USERS.items():
        if not conn.run("SELECT 1 FROM pg_roles WHERE rolname = :u", u=user):
            conn.run(f"CREATE ROLE {user} LOGIN")
        conn.run(f"GRANT rds_iam TO {user}")
        conn.run(f"GRANT CONNECT ON DATABASE {database} TO {user}")
        conn.run(f"GRANT USAGE ON SCHEMA public TO {user}")
        for grant in grants:
            conn.run(grant)

    tables = conn.run("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' ORDER BY 1")
    users = conn.run(
        "SELECT r.rolname FROM pg_roles r JOIN pg_auth_members m ON m.member = r.oid "
        "JOIN pg_roles g ON g.oid = m.roleid WHERE g.rolname = 'rds_iam' ORDER BY 1"
    )
    result = {"status": "ok", "tables": [t[0] for t in tables], "iam_users": [u[0] for u in users],
              "trigger": event.get("trigger")}
    print(json.dumps(result))  # пароль не логуємо
    return result
