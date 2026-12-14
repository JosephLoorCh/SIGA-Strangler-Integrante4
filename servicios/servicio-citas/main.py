"""servicio-citas: cupos limitados + Bulkhead (rechazo rápido si se agota).

El bulkhead acota el número de operaciones concurrentes que pueden llegar al
legado. Cuando se llena, devolvemos 429 en lugar de hacer crecer la cola.
"""
from __future__ import annotations

import asyncio

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from prometheus_client import Counter, Gauge
from pydantic import BaseModel

from common.config import env_int, env_str
from common.metrics import ServiceMetrics, prometheus_response
from common.resilience import ResilientClient

metrics = ServiceMetrics("servicio-citas")
bulkhead_in_use = Gauge("siga_bulkhead_in_use", "Operaciones dentro del bulkhead")
bulkhead_rejected = Counter(
    "siga_bulkhead_rejected_total", "Peticiones rechazadas por bulkhead lleno"
)
cupos_gauge = Gauge("siga_cupos_disponibles", "Cupos de citas disponibles")

LEGADO_URL = env_str("LEGADO_URL", "http://toxiproxy:8475").rstrip("/")
state = {
    "cupos_totales": env_int("CITAS_CUPOS_TOTALES", 40),
    "max_concurrent": env_int("CITAS_MAX_CONCURRENT", 5),
}
cupos_disponibles = state["cupos_totales"]
en_curso = 0
_lock = asyncio.Lock()
legacy = ResilientClient(metrics=metrics)


class CitaIn(BaseModel):
    estudiante_id: int
    fecha: str
    especialidad: str = "General"


class AdminConfig(BaseModel):
    max_concurrent: int | None = None
    cupos_totales: int | None = None


app = FastAPI(title="servicio-citas (SIGA+N)", version="1.0.0")
cupos_gauge.set(cupos_disponibles)


async def _enter_bulkhead() -> bool:
    global en_curso
    async with _lock:
        if en_curso >= state["max_concurrent"]:
            bulkhead_rejected.inc()
            return False
        en_curso += 1
        bulkhead_in_use.set(en_curso)
        return True


async def _leave_bulkhead() -> None:
    global en_curso
    async with _lock:
        en_curso = max(0, en_curso - 1)
        bulkhead_in_use.set(en_curso)


async def _take_cupo() -> bool:
    global cupos_disponibles
    async with _lock:
        if cupos_disponibles <= 0:
            return False
        cupos_disponibles -= 1
        cupos_gauge.set(cupos_disponibles)
        return True


async def _release_cupo() -> None:
    global cupos_disponibles
    async with _lock:
        cupos_disponibles += 1
        cupos_gauge.set(cupos_disponibles)


@app.get("/health")
async def health() -> dict:
    return {
        "status": "ok",
        "servicio": "servicio-citas",
        **state,
        "cupos_disponibles": cupos_disponibles,
    }


@app.get("/metrics")
async def metrics_endpoint() -> object:
    return prometheus_response()


@app.get("/cupos")
async def consultar_cupos() -> dict:
    return {**state, "cupos_disponibles": cupos_disponibles, "en_curso": en_curso}


@app.get("/admin/config")
async def get_config() -> dict:
    return dict(state)


@app.post("/admin/config")
async def set_config(cfg: AdminConfig) -> dict:
    global cupos_disponibles
    async with _lock:
        if cfg.max_concurrent is not None:
            state["max_concurrent"] = max(1, cfg.max_concurrent)
        if cfg.cupos_totales is not None:
            state["cupos_totales"] = max(0, cfg.cupos_totales)
            cupos_disponibles = state["cupos_totales"]
            cupos_gauge.set(cupos_disponibles)
    return dict(state)


@app.post("/citas")
async def crear_cita(cita: CitaIn) -> JSONResponse:
    started = metrics.start_timer()
    if not await _enter_bulkhead():
        metrics.observe("citas", "bulkhead", 429, started)
        return JSONResponse(
            {
                "error": "bulkhead_saturated",
                "detail": "demasiadas citas concurrentes, reintente más tarde",
                "max_concurrent": state["max_concurrent"],
            },
            status_code=429,
        )

    status = 503
    payload: dict = {"error": "internal"}
    try:
        if not await _take_cupo():
            status = 409
            payload = {"error": "sin_cupos", "detail": "no quedan turnos disponibles"}
        else:
            try:
                response = await legacy.request(
                    "POST",
                    f"{LEGADO_URL}/citas",
                    json={
                        "estudiante_id": cita.estudiante_id,
                        "fecha": cita.fecha,
                        "especialidad": cita.especialidad,
                    },
                )
                status = response.status_code
                payload = response.json()
                metrics.count_legacy("citas", status < 500)
            except Exception as exc:  # noqa: BLE001
                status = 502
                payload = {"error": "legacy_unavailable", "detail": str(exc)}
                metrics.count_legacy("citas", False)
                await _release_cupo()
    finally:
        await _leave_bulkhead()

    metrics.observe("citas", "new", status, started)
    return JSONResponse(payload, status_code=status)
