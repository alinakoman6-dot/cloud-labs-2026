#!/usr/bin/env python3
"""Локальний приймач для перевірки емулятора без хмари.

Поводиться як API Gateway: перевіряє x-api-key і обов'язкові поля, повертає
202 з ідентифікатором повідомлення або 400 з описом помилки. Також віддає
/camera/upload-url з адресою локального PUT замість S3.

    python local_receiver.py            # слухає :8080, ключ API_KEY (за замовчуванням local-key)
"""
import json
import os
import sys
import uuid

from aiohttp import web

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "functions"))
from common.schema import ValidationError, validate  # noqa: E402

API_KEY = os.environ.get("API_KEY", "local-key")
PORT = int(os.environ.get("PORT", "8080"))
counts = {}


def _auth(request):
    if request.headers.get("x-api-key") != API_KEY:
        raise web.HTTPForbidden(text=json.dumps({"message": "Forbidden"}), content_type="application/json")


async def measurements(request):
    _auth(request)
    try:
        msg = validate(await request.json())
    except (ValidationError, json.JSONDecodeError) as exc:
        return web.json_response({"error": "validation_failed", "message": str(exc)}, status=400)
    counts[msg["sensor_type"]] = counts.get(msg["sensor_type"], 0) + 1
    if sum(counts.values()) % 500 == 0:
        print("received:", counts, flush=True)
    return web.json_response({"message_id": str(uuid.uuid4()), "status": "accepted"}, status=202)


async def upload_url(request):
    _auth(request)
    body = await request.json()
    key = f"camera/{body['sensor_id']}/{uuid.uuid4().hex}.png"
    return web.json_response({"upload_url": f"http://localhost:{PORT}/upload/{key}", "object_key": key,
                              "expires_in": 300, "headers": {"Content-Type": "image/png"}})


async def upload(request):
    data = await request.read()
    print(f"uploaded {request.match_info['key']} ({len(data)} bytes)", flush=True)
    return web.Response(status=200)


app = web.Application(client_max_size=2 * 1024 * 1024)
app.add_routes([web.post("/measurements", measurements), web.post("/camera/upload-url", upload_url),
                web.put("/upload/{key:.*}", upload)])

if __name__ == "__main__":
    web.run_app(app, port=PORT)
