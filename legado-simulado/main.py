"""SIGA-IES simulado: latencia configurable + pool limitado de concurrencia.

Es un monolito intencionalmente lento y frágil. Todo el tráficollega a través de
Toxiproxy, de modo que las pruebas de degradación puedan inyectar fallas sin
modificar este código.
"""
from __future__ import annotations

import asyncio
import random

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from prometheus_client import Counter, Gauge
from pydantic import BaseModel

from common.config import env_float, env_int, env_str
from common.metrics import ServiceMetrics, prometheus_response

from .data import (
    ESPECIALIDADES,
    generar_estudiantes,
    generar_tramites,
    tramite_to_dict,
)

metrics = ServiceMetrics("legado-simulado")
in_use_gauge = Gauge("siga_legacy_in_use", "Peticiones en curso en el pool del legado")
rejected_counter = Counter(
    "siga_legacy_pool_rejected_total", "Peticiones rechazadas por pool agotado"
)

SEED = env_int("SEED", 2026)
TRAMITES = generar_tramites(seed=SEED)
ESTUDIANTES = generar_estudiantes(seed=SEED)
TRAMITES_POR_ID = {t.id: t for t in TRAMITES}

runtime = {
    "latency_ms": env_float("LEGADO_LATENCY_MS", 120.0),
    "jitter_ms": env_float("LEGADO_LATENCY_JITTER_MS", 60.0),
    "failure_rate": env_float("LEGADO_FAILURE_RATE", 0.0),
}


class ConcurrencyPool:
    """Pool con capacidad mutable para simular el cuello de botella del legado."""

    def __init__(self, capacity: int) -> None:
        self.capacity = max(1, capacity)
        self.active = 0
        self._cv = asyncio.Condition()

    async def acquire(self) -> None:
        async with self._cv:
            while self.active >= self.capacity:
                await self._cv.wait()
            self.active += 1
            in_use_gauge.set(self.active)

    async def release(self) -> None:
        async with self._cv:
            self.active = max(0, self.active - 1)
            in_use_gauge.set(self.active)
            self._cv.notify()

    async def set_capacity(self, capacity: int) -> None:
        async with self._cv:
            self.capacity = max(1, capacity)
            self._cv.notify_all()


pool = ConcurrencyPool(env_int("LEGADO_MAX_CONCURRENCY", 8))


class AdminConfig(BaseModel):
    latency_ms: float | None = None
    jitter_ms: float | None = None
    failure_rate: float | None = None
    max_concurrency: int | None = None


class CitaIn(BaseModel):
    estudiante_id: int
    fecha: str
    especialidad: str = "General"


class BecaIn(BaseModel):
    estudiante_id: int
    beca_id: str


class ConfigIn(BaseModel):
    pass


app = FastAPI(title="SIGA-IES (legado simulado)", version="1.0.0")


def _delay() -> float:
    jitter = random.uniform(0.0, runtime["jitter_ms"])
    return max(0.0, runtime["latency_ms"] + jitter) / 1000.0


def _debe_fallar() -> bool:
    rate = max(0.0, min(1.0, runtime["failure_rate"]))
    return random.random() < rate


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "servicio": "legado-simulado", "pool": pool.capacity}


@app.get("/metrics")
async def metrics_endpoint() -> object:
    return prometheus_response()


@app.get("/")
async def root() -> dict:
    return {"servicio": "SIGA-IES legado simulado", "tramites": len(TRAMITES)}


@app.get("/admin/config")
async def get_config() -> dict:
    return {**runtime, "max_concurrency": pool.capacity}


@app.post("/admin/config")
async def set_config(cfg: AdminConfig) -> dict:
    if cfg.latency_ms is not None:
        runtime["latency_ms"] = max(0.0, cfg.latency_ms)
    if cfg.jitter_ms is not None:
        runtime["jitter_ms"] = max(0.0, cfg.jitter_ms)
    if cfg.failure_rate is not None:
        runtime["failure_rate"] = max(0.0, min(1.0, cfg.failure_rate))
    if cfg.max_concurrency is not None:
        await pool.set_capacity(cfg.max_concurrency)
    return await get_config()


@app.get("/tramites/{tramite_id}")
async def consultar_tramite(tramite_id: int) -> JSONResponse:
    started = metrics.start_timer()
    await pool.acquire()
    try:
        await asyncio.sleep(_delay())
        if _debe_fallar():
            status, payload = 500, {"error": "fallo inyectado en el legado"}
        elif tramite_id not in TRAMITES_POR_ID:
            status, payload = 404, {"error": "trámite no encontrado", "id": tramite_id}
        else:
            status, payload = 200, tramite_to_dict(TRAMITES_POR_ID[tramite_id])
    finally:
        await pool.release()
    metrics.observe("tramites", "legacy", status, started)
    return JSONResponse(payload, status_code=status)


@app.post("/citas")
async def crear_cita(cita: CitaIn) -> JSONResponse:
    started = metrics.start_timer()
    await pool.acquire()
    try:
        await asyncio.sleep(_delay())
        if _debe_fallar():
            status, payload = 500, {"error": "fallo inyectado en el legado"}
        else:
            status = 200
            payload = {
                "cita_id": f"CITA-SYN-{random.randint(100000, 999999)}",
                "estudiante_id": cita.estudiante_id,
                "fecha": cita.fecha,
                "especialidad": cita.especialidad,
                "estado": "CONFIRMADA",
                "origen": "legado",
            }
    finally:
        await pool.release()
    metrics.observe("citas", "legacy", status, started)
    return JSONResponse(payload, status_code=status)


@app.post("/becas")
async def postular_beca(beca: BecaIn) -> JSONResponse:
    started = metrics.start_timer()
    await pool.acquire()
    try:
        await asyncio.sleep(_delay())
        if _debe_fallar():
            status, payload = 500, {"error": "fallo inyectado en el legado"}
        else:
            status = 200
            payload = {
                "postulacion_id": f"BEC-SYN-{random.randint(100000, 999999)}",
                "estudiante_id": beca.estudiante_id,
                "beca_id": beca.beca_id,
                "estado": "RECIBIDA",
                "origen": "legado",
            }
    finally:
        await pool.release()
    metrics.observe("becas", "legacy", status, started)
    return JSONResponse(payload, status_code=status)
