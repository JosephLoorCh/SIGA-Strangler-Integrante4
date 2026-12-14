"""servicio-becas: modo síncrono o Queue-based load leveling con Redis Streams.

  * BECAS_MODE=sync  -> llama al legado en la misma petición.
  * BECAS_MODE=queue -> publica en un Stream y responde 202; el worker consume.

La cola absorbe picos (por ejemplo, cierre de becas) y el Circuit Breaker evita
martillear al legado cuando está degradado.
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

import redis.asyncio as redis
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from prometheus_client import Counter, Gauge
from pydantic import BaseModel

from common.config import env_str
from common.metrics import ServiceMetrics, prometheus_response
from common.resilience import ResilientClient

metrics = ServiceMetrics("servicio-becas")
queue_depth = Gauge("siga_queue_depth", "Mensajes pendientes en el Stream de becas")
enqueued = Counter("siga_becas_enqueued_total", "Postulaciones encoladas")
sync_calls = Counter("siga_becas_sync_calls_total", "Postulaciones síncronas")
rejected = Counter("siga_becas_rejected_total", "Postulaciones rechazadas")

REDIS_URL = env_str("REDIS_URL", "redis://redis:6379/0")
LEGADO_URL = env_str("LEGADO_URL", "http://toxiproxy:8475").rstrip("/")
STREAM = env_str("BECAS_STREAM", "becas:postulaciones")

state = {"mode": env_str("BECAS_MODE", "queue").lower()}
redis_client = redis.from_url(REDIS_URL, decode_responses=True)
legacy = ResilientClient(metrics=metrics)


class BecaIn(BaseModel):
    estudiante_id: int
    beca_id: str


class AdminConfig(BaseModel):
    mode: str | None = None


async def _poll_depth() -> None:
    while True:
        try:
            queue_depth.set(await redis_client.xlen(STREAM))
        except Exception:  # noqa: BLE001
            pass
        await asyncio.sleep(1)


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(_poll_depth())
    yield
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


app = FastAPI(title="servicio-becas (SIGA+N)", version="1.0.0", lifespan=lifespan)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "servicio": "servicio-becas", **state, "stream": STREAM}


@app.get("/metrics")
async def metrics_endpoint() -> object:
    return prometheus_response()


@app.get("/admin/config")
async def get_config() -> dict:
    return dict(state)


@app.post("/admin/config")
async def set_config(cfg: AdminConfig) -> dict:
    if cfg.mode is not None:
        mode = cfg.mode.lower()
        if mode not in {"sync", "queue"}:
            return JSONResponse({"error": "mode debe ser 'sync' o 'queue'"}, status_code=400)
        state["mode"] = mode
    return JSONResponse(dict(state))


@app.get("/queue")
async def queue_status() -> dict:
    try:
        length = await redis_client.xlen(STREAM)
    except Exception:  # noqa: BLE001
        length = -1
    return {"stream": STREAM, "pendientes": length, "modo": state["mode"]}


@app.post("/becas")
async def postular(beca: BecaIn) -> JSONResponse:
    started = metrics.start_timer()
    status = 202
    if state["mode"] == "queue":
        try:
            await redis_client.xadd(
                STREAM,
                {
                    "estudiante_id": str(beca.estudiante_id),
                    "beca_id": beca.beca_id,
                },
            )
            enqueued.inc()
            payload = {
                "postulacion_id": "PENDIENTE",
                "estado": "EN_COLA",
                "estudiante_id": beca.estudiante_id,
                "beca_id": beca.beca_id,
            }
        except Exception as exc:  # noqa: BLE001
            status = 503
            payload = {"error": "queue_unavailable", "detail": str(exc)}
            rejected.inc()
    else:
        sync_calls.inc()
        try:
            response = await legacy.request(
                "POST",
                f"{LEGADO_URL}/becas",
                json={
                    "estudiante_id": beca.estudiante_id,
                    "beca_id": beca.beca_id,
                },
            )
            status = response.status_code
            payload = response.json()
            metrics.count_legacy("becas", status < 500)
        except Exception as exc:  # noqa: BLE001
            status = 502
            payload = {"error": "legacy_unavailable", "detail": str(exc)}
            metrics.count_legacy("becas", False)

    metrics.observe("becas", state["mode"], status, started)
    return JSONResponse(payload, status_code=status)
