"""Підключення до MySQL через пул з'єднань.

Пул (DBUtils.PooledDB) створюється ліниво в кожному процесі gunicorn, щоб
з'єднання не успадковувались між процесами після fork.
"""
import threading

import pymysql
from dbutils.pooled_db import PooledDB

from app.config import Config
from app import metrics

_pool = None
_lock = threading.Lock()


def _create_pool() -> PooledDB:
    if not Config.DB_PASSWORD:
        raise RuntimeError("DB_PASSWORD is not set")
    return PooledDB(
        creator=pymysql,
        maxconnections=Config.DB_POOL_SIZE,
        mincached=0,
        blocking=True,
        ping=1,  # перевіряти з'єднання перед видачею з пулу
        host=Config.DB_HOST,
        port=Config.DB_PORT,
        user=Config.DB_USER,
        password=Config.DB_PASSWORD,
        database=Config.DB_NAME,
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=5,
        autocommit=True,
    )


def get_conn():
    global _pool
    if _pool is None:
        with _lock:
            if _pool is None:
                _pool = _create_pool()
    return _pool.connection()


def fetch_all(sql, params=None):
    metrics.count_db_query()
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall()
    finally:
        conn.close()  # повертає з'єднання в пул


def fetch_one(sql, params=None):
    metrics.count_db_query()
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchone()
    finally:
        conn.close()


def execute(sql, params=None):
    """Виконати INSERT/UPDATE/DELETE. Повертає (lastrowid, rowcount)."""
    metrics.count_db_query()
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.lastrowid, cur.rowcount
    finally:
        conn.close()
