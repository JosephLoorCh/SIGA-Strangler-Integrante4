"""Worker de becas: consume Redis Streams y escribe en el legado.

Usa consumer groups: si el legado falla, el mensaje queda sin ACK y Redis lo
reentrega. Así la nivelación de carga no pierde postulaciones.
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

import redis.asyncio as redis
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from prometheus_client import Counter, Gauge
from redis.exceptions import ResponseError

from common.config import env_str
from common.metrics import ServiceMetrics, prometheus_response
from common.resilience import ResilientClient

metrics = ServiceMetrics("worker-becas")
processed = Counter("siga_becas_procesadas_total", "Postulaciones procesadas")
failed = Counter("siga_becas_worker_fallos_total", "Fallos al procesar postulaciones")
pending = Gauge("siga_worker_pending", "Mensajes entregados sin confirmar")

REDIS_URL = env_str("REDIS_URL", "redis://redis:6379/0")
LEGADO_URL = env_str("LEGADO_URL", "http://toxiproxy:8475").rstrip("/")
STREAM = env_str("BECAS_STREAM", "becas:postulaciones")
GROUP = env_str("BECAS_GROUP", "sigagrupo")
CONSUMER = env_str("BECAS_CONSUMER", "worker-1")

redis_client = redis.from_url(REDIS_URL, decode_responses=True)
legacy = ResilientClient(metrics=metrics)
_control = {"running": True, "processed": 0, "failed": 0, "last_error": None}


async def _ensure_group() -> None:
    try:
        await redis_client.xgroup_create(STREAM, GROUP, id="0", mkstream=True)
    except ResponseError as exc:
        if "BUSYGROUP" not in str(exc):
            raise


async def _process(message_id: str, fields: dict) -> bool:
    started = metrics.start_timer()
    status = 502
    try:
        response = await legacy.request(
            "POST",
            f"{LEGADO_URL}/becas",
            json={
                "estudiante_id": int(fields.get("estudiante_id", 0)),
                "beca_id": fields.get("beca_id", "SIN-ID"),
            },
        )
        status = response.status_code
        metrics.count_legacy("becas", status < 500)
        ok = status < 500
    except Exception as exc:  # noqa: BLE001
        _control["last_error"] = str(exc)
        metrics.count_legacy("becas", False)
        ok = False
    metrics.observe("becas", "worker", status, started)
    if ok:
        await redis_client.xack(STREAM, GROUP, message_id)
        processed.inc()
        _control["processed"] += 1
    else:
        failed.inc()
        _control["failed"] += 1
    return ok


async def _loop() -> None:
    await _ensure_group()
    while _control["running"]:
        try:
            streams = await redis_client.xreadgroup(
                GROUP, CONSUMER, {STREAM: ">"}, count=10, block=2000
            )
            for _stream, messages in streams:
                pending.set(len(messages))
                for message_id, fields in messages:
                    await _process(message_id, fields)
                pending.set(0)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            _control["last_error"] = str(exc)
            await asyncio.sleep(1)


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(_loop())
    yield
    _control["running"] = False
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


app = FastAPI(title="worker-becas (SIGA+N)", version="1.0.0", lifespan=lifespan)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "servicio": "worker-becas", **_control}


@app.get("/metrics")
async def metrics_endpoint() -> object:
    return prometheus_response()


@app.get("/status")
async def status() -> dict:
    return dict(_control)


@app.post("/admin/reset")
async def reset_counters() -> JSONResponse:
    _control["processed"] = 0
    _control["failed"] = 0
    _control["last_error"] = None
    return JSONResponse(dict(_control))
