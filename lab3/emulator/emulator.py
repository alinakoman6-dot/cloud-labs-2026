#!/usr/bin/env python3
"""Емулятор IoT-датчиків (Lab 3, завдання 1; бонус 7 — камера).

Емулює датчики різних типів; кожен надсилає вимірювання окремим HTTP POST
на приймач зі своєю частотою (20–100 мс між надсиланнями, задається в конфігурації).
Повідомлення:
    {"sensor_id", "sensor_type", "value", "unit",
     "location": {"lat", "lon"}, "measured_at": "<ISO 8601 UTC>"}
Камера (якщо ввімкнена) раз на 10–30 с отримує підписаний URL, завантажує знімок
безпосередньо в S3 і лише потім надсилає звичайне повідомлення з object_key.

Конфігурація: JSON-файл (CONFIG_FILE, за замовчуванням config.json) і/або змінні
середовища, які мають пріоритет: INGEST_URL, API_KEY, DURATION_SECONDS,
STATS_INTERVAL_SECONDS, MAX_IN_FLIGHT, <SENSOR_ID>_INTERVAL_MS (напр. TEMP_01_INTERVAL_MS).

Запуск:  python emulator.py            (див. README.md)
"""
import asyncio
import datetime as dt
import json
import logging
import math
import os
import random
import signal
import struct
import sys
import time
import zlib

import aiohttp

log = logging.getLogger("emulator")

MIN_INTERVAL_MS = 20
MAX_INTERVAL_MS = 100


# ---------------------------------------------------------------- конфігурація
def load_config() -> dict:
    path = os.environ.get("CONFIG_FILE", os.path.join(os.path.dirname(__file__), "config.json"))
    cfg = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            cfg = json.load(fh)
    cfg["ingest_url"] = os.environ.get("INGEST_URL", cfg.get("ingest_url", "http://localhost:8080"))
    cfg["api_key"] = os.environ.get("API_KEY", cfg.get("api_key", ""))
    cfg["duration_seconds"] = int(os.environ.get("DURATION_SECONDS", cfg.get("duration_seconds", 300)))
    cfg["stats_interval_seconds"] = int(os.environ.get("STATS_INTERVAL_SECONDS", cfg.get("stats_interval_seconds", 10)))
    cfg["max_in_flight"] = int(os.environ.get("MAX_IN_FLIGHT", cfg.get("max_in_flight", 16)))
    camera_env = os.environ.get("CAMERA_ENABLED")
    for s in cfg.get("sensors", []):
        env_key = s["sensor_id"].upper().replace("-", "_") + "_INTERVAL_MS"
        if env_key in os.environ:
            s["interval_ms"] = int(os.environ[env_key])
        if s["sensor_type"] == "camera":
            if camera_env is not None:
                s["enabled"] = camera_env.lower() in ("1", "true", "yes")
            continue
        if not MIN_INTERVAL_MS <= s["interval_ms"] <= MAX_INTERVAL_MS:
            raise SystemExit(f"{s['sensor_id']}: interval_ms must be within {MIN_INTERVAL_MS}..{MAX_INTERVAL_MS}")
    if not cfg.get("sensors"):
        raise SystemExit("no sensors configured")
    return cfg


# ---------------------------------------------------------------- моделі значень
class Signal:
    """Плавний сигнал: добовий синус + випадкове блукання + рідкісні аномальні стрибки."""

    def __init__(self, base, amplitude, noise, lo, hi, spike_prob=0.002, spike=None):
        self.base, self.amplitude, self.noise = base, amplitude, noise
        self.lo, self.hi = lo, hi
        self.spike_prob, self.spike = spike_prob, spike or amplitude * 2
        self.drift = 0.0

    def next(self) -> float:
        t = time.time()
        self.drift = max(-self.amplitude, min(self.amplitude, self.drift + random.gauss(0, self.noise)))
        value = self.base + self.amplitude * math.sin(2 * math.pi * (t % 86400) / 86400) + self.drift
        if random.random() < self.spike_prob:
            value += random.choice((-1, 1)) * self.spike
        return round(min(self.hi, max(self.lo, value)), 2)


MODELS = {
    "temperature": lambda: Signal(base=21, amplitude=3, noise=0.05, lo=-50, hi=100, spike=8),
    "humidity": lambda: Signal(base=45, amplitude=10, noise=0.2, lo=0, hi=100, spike=25),
    "light": lambda: Signal(base=400, amplitude=300, noise=5, lo=0, hi=120000, spike=5000),
}


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def make_png(width=256, height=256) -> bytes:
    """Генерує PNG-«знімок» (шум + градієнт) без сторонніх бібліотек; розмір ~100–200 КБ."""
    raw = bytearray()
    shift = random.randint(0, 255)
    for y in range(height):
        raw.append(0)  # filter: none
        for x in range(width):
            raw += bytes(((x + shift) % 256, (y * 2) % 256, random.randint(0, 255)))
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + chunk(b"IEND", b"")


# ---------------------------------------------------------------- емулятор
class Stats:
    def __init__(self):
        self.sent = {}
        self.errors = {}
        self.last_error = {}

    def ok(self, sid):
        self.sent[sid] = self.sent.get(sid, 0) + 1

    def fail(self, sid, err):
        self.errors[sid] = self.errors.get(sid, 0) + 1
        self.last_error[sid] = err


class Emulator:
    def __init__(self, cfg):
        self.cfg = cfg
        self.url = cfg["ingest_url"].rstrip("/")
        self.headers = {"x-api-key": cfg["api_key"], "Content-Type": "application/json"}
        self.stats = Stats()
        self.stop = asyncio.Event()

    async def post_measurement(self, session, sem, sid, payload):
        try:
            async with session.post(f"{self.url}/measurements", json=payload, headers=self.headers) as resp:
                body = await resp.text()
                if resp.status == 202:
                    self.stats.ok(sid)
                else:
                    self.stats.fail(sid, f"HTTP {resp.status}: {body[:200]}")
        except Exception as exc:  # noqa: BLE001
            self.stats.fail(sid, repr(exc))
        finally:
            sem.release()

    async def run_sensor(self, session, sensor):
        sid, stype = sensor["sensor_id"], sensor["sensor_type"]
        model = MODELS[stype]()
        interval = sensor["interval_ms"] / 1000
        sem = asyncio.Semaphore(self.cfg["max_in_flight"])
        tasks = set()
        next_at = time.monotonic()
        while not self.stop.is_set():
            payload = {
                "sensor_id": sid,
                "sensor_type": stype,
                "value": model.next(),
                "unit": sensor["unit"],
                "location": sensor["location"],
                "measured_at": now_iso(),
            }
            await sem.acquire()  # не більше max_in_flight одночасних запитів від одного датчика
            t = asyncio.create_task(self.post_measurement(session, sem, sid, payload))
            tasks.add(t)
            t.add_done_callback(tasks.discard)
            next_at += interval
            await asyncio.sleep(max(0, next_at - time.monotonic()))
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def run_camera(self, session, sensor):
        sid = sensor["sensor_id"]
        lo, hi = sensor.get("period_seconds", [10, 30])
        while not self.stop.is_set():
            try:
                image = make_png()
                # 1) підписаний URL від функції
                async with session.post(f"{self.url}/camera/upload-url", headers=self.headers,
                                        json={"sensor_id": sid, "content_type": "image/png"}) as resp:
                    if resp.status != 200:
                        raise RuntimeError(f"upload-url HTTP {resp.status}: {(await resp.text())[:200]}")
                    ticket = await resp.json()
                # 2) завантаження напряму в S3 (без черги і без бази)
                async with session.put(ticket["upload_url"], data=image, headers=ticket["headers"]) as resp:
                    if resp.status != 200:
                        raise RuntimeError(f"S3 PUT HTTP {resp.status}: {(await resp.text())[:200]}")
                # 3) звичайне повідомлення з посиланням на об'єкт
                payload = {"sensor_id": sid, "sensor_type": "camera", "value": len(image), "unit": "bytes",
                           "location": sensor["location"], "measured_at": now_iso(),
                           "object_key": ticket["object_key"]}
                async with session.post(f"{self.url}/measurements", json=payload, headers=self.headers) as resp:
                    if resp.status != 202:
                        raise RuntimeError(f"measurement HTTP {resp.status}: {(await resp.text())[:200]}")
                self.stats.ok(sid)
                log.info("camera %s uploaded %s (%d bytes)", sid, ticket["object_key"], len(image))
            except Exception as exc:  # noqa: BLE001
                self.stats.fail(sid, repr(exc))
            try:
                await asyncio.wait_for(self.stop.wait(), timeout=random.uniform(lo, hi))
            except asyncio.TimeoutError:
                pass

    async def report(self):
        started = time.monotonic()
        prev = {}
        while not self.stop.is_set():
            try:
                await asyncio.wait_for(self.stop.wait(), timeout=self.cfg["stats_interval_seconds"])
            except asyncio.TimeoutError:
                pass
            self.log_stats(time.monotonic() - started, prev)

    def log_stats(self, elapsed, prev=None):
        total_sent = sum(self.stats.sent.values())
        total_err = sum(self.stats.errors.values())
        per_sensor = ", ".join(
            f"{s['sensor_id']}: sent={self.stats.sent.get(s['sensor_id'], 0)} err={self.stats.errors.get(s['sensor_id'], 0)}"
            for s in self.cfg["sensors"] if s.get("enabled", True))
        rate = ""
        if prev is not None:
            rate = f" rate={(total_sent - prev.get('sent', 0)) / self.cfg['stats_interval_seconds']:.1f} msg/s"
            prev["sent"] = total_sent
        log.info("t=%5.0fs sent=%d errors=%d%s | %s", elapsed, total_sent, total_err, rate, per_sensor)
        for sid, err in self.stats.last_error.items():
            log.warning("last error %s: %s", sid, err)
        self.stats.last_error.clear()

    async def run(self):
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, self.stop.set)
        sensors = [s for s in self.cfg["sensors"] if s.get("enabled", True)]
        log.info("start: %d sensors -> %s, duration %ss", len(sensors), self.url, self.cfg["duration_seconds"])
        for s in sensors:
            log.info("  %-10s %-12s %s", s["sensor_id"], s["sensor_type"],
                     f"every {s['interval_ms']} ms" if s["sensor_type"] != "camera" else f"every {s.get('period_seconds')} s")
        timeout = aiohttp.ClientTimeout(total=10)
        connector = aiohttp.TCPConnector(limit=100)
        started = time.monotonic()
        async with aiohttp.ClientSession(timeout=timeout, connector=connector) as session:
            jobs = [asyncio.create_task(self.run_camera(session, s) if s["sensor_type"] == "camera"
                                        else self.run_sensor(session, s)) for s in sensors]
            jobs.append(asyncio.create_task(self.report()))
            try:
                await asyncio.wait_for(self.stop.wait(), timeout=self.cfg["duration_seconds"])
            except asyncio.TimeoutError:
                pass
            self.stop.set()
            await asyncio.gather(*jobs, return_exceptions=True)
        log.info("== finished")
        self.log_stats(time.monotonic() - started)
        return 0 if sum(self.stats.errors.values()) == 0 else 1


def main():
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"),
                        format="%(asctime)s %(levelname)s %(message)s", stream=sys.stdout)
    cfg = load_config()
    sys.exit(asyncio.run(Emulator(cfg).run()))


if __name__ == "__main__":
    main()
