"""Ініціалізація схеми бази під час старту застосунку.

Скрипти з каталогу db/ (схема садочка з курсу «Бази даних і знань») виконуються
один раз: якщо таблиці `children` ще немає. Щоб кілька екземплярів, які
стартують одночасно, не виконали скрипти двічі, використовується
іменоване блокування MySQL GET_LOCK. Скрипт 03_app.sql ідемпотентний і
виконується щоразу.
"""
import logging
import pathlib

import pymysql

from app.config import Config

log = logging.getLogger(__name__)
DB_DIR = pathlib.Path(__file__).resolve().parent.parent / "db"


def split_sql(text: str):
    """Розбити SQL-скрипт на інструкції з урахуванням DELIMITER, лапок і коментарів."""
    statements, buf = [], []
    delimiter = ";"
    quote = None
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        if quote is None and stripped.upper().startswith("DELIMITER "):
            # клієнтська директива mysql: закриваємо поточну інструкцію і міняємо роздільник
            stmt = "".join(buf).strip()
            if stmt:
                statements.append(stmt)
            buf = []
            delimiter = stripped.split()[1]
            continue
        i = 0
        while i < len(line):
            ch = line[i]
            if quote:
                buf.append(ch)
                if ch == "\\":
                    if i + 1 < len(line):
                        buf.append(line[i + 1])
                    i += 2
                    continue
                if ch == quote:
                    quote = None
                i += 1
                continue
            if ch in ("'", '"', "`"):
                quote = ch
                buf.append(ch)
                i += 1
                continue
            if line.startswith("--", i) or ch == "#":
                break  # коментар до кінця рядка
            if line.startswith(delimiter, i):
                stmt = "".join(buf).strip()
                if stmt:
                    statements.append(stmt)
                buf = []
                i += len(delimiter)
                continue
            buf.append(ch)
            i += 1
        if quote is None and buf and not buf[-1].endswith("\n"):
            buf.append("\n")
    tail = "".join(buf).strip()
    if tail:
        statements.append(tail)
    return statements


def _run_file(cur, path: pathlib.Path):
    for stmt in split_sql(path.read_text(encoding="utf-8")):
        cur.execute(stmt)


def run_migrations():
    conn = pymysql.connect(
        host=Config.DB_HOST, port=Config.DB_PORT, user=Config.DB_USER,
        password=Config.DB_PASSWORD, database=Config.DB_NAME,
        charset="utf8mb4", autocommit=True, connect_timeout=10,
    )
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT GET_LOCK('schema_migrations', 60)")
            try:
                cur.execute(
                    "SELECT COUNT(*) FROM information_schema.tables "
                    "WHERE table_schema = %s AND table_name = 'children'",
                    (Config.DB_NAME,),
                )
                if cur.fetchone()[0] == 0:
                    log.info("empty database: applying 01_init.sql and 02_routines.sql")
                    _run_file(cur, DB_DIR / "01_init.sql")
                    cur.execute(f"USE `{Config.DB_NAME}`")
                    _run_file(cur, DB_DIR / "02_routines.sql")
                cur.execute(f"USE `{Config.DB_NAME}`")
                _run_file(cur, DB_DIR / "03_app.sql")
            finally:
                cur.execute("SELECT RELEASE_LOCK('schema_migrations')")
    finally:
        conn.close()
