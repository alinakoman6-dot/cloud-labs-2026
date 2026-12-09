"""Налаштування gunicorn. Міграції виконуються один раз у master-процесі до fork."""
import os

bind = "0.0.0.0:8000"
workers = int(os.environ.get("GUNICORN_WORKERS", "2"))
threads = int(os.environ.get("GUNICORN_THREADS", "4"))
worker_class = "gthread"
timeout = 30
graceful_timeout = 25  # SIGTERM від ECS: дообробити поточні запити (stopTimeout = 30 с)
keepalive = 65         # більше за idle timeout ALB (60 с), щоб ALB не отримував обірвані з'єднання
accesslog = "-"
access_log_format = '{"remote":"%({x-forwarded-for}i)s","method":"%(m)s","path":"%(U)s","status":%(s)s,"duration_ms":%(M)s}'


def on_starting(server):
    from app.config import Config
    if Config.RUN_MIGRATIONS:
        from app.migrations import run_migrations
        run_migrations()
