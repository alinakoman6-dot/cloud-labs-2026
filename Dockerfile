# syntax=docker/dockerfile:1
# Базовий образ із зафіксованою версією (не latest): Python 3.12 на Debian 12 bookworm, slim-варіант
FROM python:3.12.8-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# 1) Залежності — окремим шаром ДО копіювання коду.
#    Шар перебудовується лише коли змінився requirements.txt, тому зміна коду
#    не призводить до повторного встановлення пакетів.
COPY requirements.txt .
RUN pip install -r requirements.txt

# 2) Непривілейований користувач
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app

# 3) Код застосунку — змінюється найчастіше, тому останнім шаром
COPY --chown=app:app db ./db
COPY --chown=app:app app ./app
COPY --chown=app:app wsgi.py gunicorn.conf.py ./

# Версія = хеш коміту, передається з CI (--build-arg APP_VERSION=$GITHUB_SHA)
ARG APP_VERSION=dev
ENV APP_VERSION=${APP_VERSION}

USER app
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).status == 200 else 1)"

CMD ["gunicorn", "-c", "gunicorn.conf.py", "wsgi:app"]
