"""Юніт-тести, які не потребують бази (запускаються в CI перед деплоєм)."""
import os

os.environ.setdefault("JWT_SECRET", "test-secret")
os.environ.setdefault("ADMIN_PASSWORD", "test-admin")

from app import create_app  # noqa: E402
from app.migrations import split_sql  # noqa: E402


def test_split_sql_handles_delimiter_and_quotes():
    sql = (
        "INSERT INTO t VALUES ('a;b');\n"
        "-- comment; with semicolon\n"
        "DELIMITER $$\n"
        "CREATE PROCEDURE p() BEGIN SELECT 1; SELECT 2; END$$\n"
        "DELIMITER ;\n"
        "SELECT 3;\n"
    )
    stmts = split_sql(sql)
    assert stmts[0] == "INSERT INTO t VALUES ('a;b')"
    assert stmts[1].startswith("CREATE PROCEDURE") and stmts[1].endswith("END")
    assert stmts[2] == "SELECT 3"
    assert len(stmts) == 3


def test_project_sql_files_parse():
    import pathlib
    root = pathlib.Path(__file__).resolve().parent.parent / "db"
    assert len(split_sql((root / "01_init.sql").read_text(encoding="utf-8"))) > 20
    assert len(split_sql((root / "02_routines.sql").read_text(encoding="utf-8"))) == 13


def test_health_and_auth_without_db():
    client = create_app().test_client()
    assert client.get("/health").status_code == 200
    # захищений ендпоінт без токена -> 401
    assert client.post("/children", json={}).status_code == 401
    assert client.post("/children", json={}, headers={"Authorization": "Bearer bad"}).status_code == 401
    # невірний пароль -> 401, вірний -> токен
    assert client.post("/auth/login", json={"username": "admin", "password": "x"}).status_code == 401
    resp = client.post("/auth/login", json={"username": "admin", "password": "test-admin"})
    assert resp.status_code == 200 and resp.get_json()["access_token"]


def test_swagger_spec_is_served():
    client = create_app().test_client()
    spec = client.get("/apispec.json").get_json()
    assert "/children" in spec["paths"] and "/auth/login" in spec["paths"]
