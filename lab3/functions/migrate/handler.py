"""Створення схеми бази. Викликається з Terraform (aws_lambda_invocation) після створення RDS,
тому база готова до роботи одразу після `terraform apply` без ручних дій."""
import json
import pathlib

from common import db


def handler(event, _context):
    sql = (pathlib.Path(__file__).parent / "common" / "schema.sql").read_text(encoding="utf-8")
    conn = db.get_conn()
    # прибираємо коментарі (у них можуть бути «;»), потім ділимо на інструкції
    code = "\n".join(line.split("--", 1)[0] for line in sql.splitlines())
    statements = [s.strip() for s in code.split(";") if s.strip()]
    for stmt in statements:
        conn.run(stmt)
    tables = conn.run("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' ORDER BY 1")
    result = {"status": "ok", "tables": [t[0] for t in tables], "trigger": event.get("trigger")}
    print(json.dumps(result))
    return result
