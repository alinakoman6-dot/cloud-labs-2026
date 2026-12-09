FROM python:3.12.8-slim-bookworm
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /emulator
COPY requirements.txt .
RUN pip install -r requirements.txt \
 && useradd --system --uid 10001 --no-create-home emulator
COPY emulator.py config.json ./
USER emulator
# INGEST_URL і API_KEY передаються змінними середовища (docker run -e ...)
ENTRYPOINT ["python", "emulator.py"]
