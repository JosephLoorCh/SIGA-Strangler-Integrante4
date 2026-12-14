"""servicio-tramites: solo lectura, con Caché de lectura en Redis configurable.

Cadena: fachada -> [Redis cache] -> legado (via Toxiproxy) con Circuit Breaker
y Retry. El patrón se activa/desactiva en caliente con POST /admin/config.
"""
from __future__ import annotations

import asyncio
import json

import redis.asyncio as redis
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from prometheus_client import Counter
from pydantic import BaseModel

from common.config import env_bool, env_int, env_str
from common.metrics import ServiceMetrics, prometheus_response
from common.resilience import ResilientClient

metrics = ServiceMetrics("servicio-tramites")
cache_hits = Counter("siga_cache_hits_total", "Aciertos de caché de trámites")
cache_misses = Counter("siga_cache_misses_total", "Fallos de caché de trámites")
cache_fallbacks = Counter(
    "siga_cache_fallback_total", "Veces que Redis falló y se degradó al legado"
)

LEGADO_URL = env_str("LEGADO_URL", "http://toxiproxy:8475").rstrip("/")
REDIS_URL = env_str("REDIS_URL", "redis://redis:6379/0")
state = {
    "cache_enabled": env_bool("CACHE_ENABLED", True),
    "ttl_seconds": env_int("CACHE_TTL_SECONDS", 30),
}
redis_client = redis.from_url(REDIS_URL, decode_responses=True)
legacy = ResilientClient(metrics=metrics)


class AdminConfig(BaseModel):
    cache_enabled: bool | None = None
    ttl_seconds: int | None = None


class CacheKey(BaseModel):
    tramite_id: int


app = FastAPI(title="servicio-tramites (SIGA+N)", version="1.0.0")


def _key(tramite_id: int) -> str:
    return f"tramite:{tramite_id}"


async def _from_legacy(tramite_id: int) -> tuple[dict, int]:
    try:
        response = await legacy.request("GET", f"{LEGADO_URL}/tramites/{tramite_id}")
        status = response.status_code
        payload = response.json()
        metrics.count_legacy("tramites", status < 500)
        return payload, status
    except Exception as exc:  # noqa: BLE001
        metrics.count_legacy("tramites", False)
        return {"error": "legacy_unavailable", "detail": str(exc)}, 502


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "servicio": "servicio-tramites", **state}


@app.get("/metrics")
async def metrics_endpoint() -> object:
    return prometheus_response()


@app.get("/admin/config")
async def get_config() -> dict:
    return dict(state)


@app.post("/admin/config")
async def set_config(cfg: AdminConfig) -> dict:
    if cfg.cache_enabled is not None:
        state["cache_enabled"] = cfg.cache_enabled
    if cfg.ttl_seconds is not None:
        state["ttl_seconds"] = max(1, cfg.ttl_seconds)
    return dict(state)


@app.get("/tramites/{tramite_id}")
async def consultar_tramite(tramite_id: int) -> JSONResponse:
    started = metrics.start_timer()
    target = "legacy"

    if state["cache_enabled"]:
        try:
            cached = await redis_client.get(_key(tramite_id))
            if cached is not None:
                cache_hits.inc()
                target = "cache"
                metrics.observe("tramites", target, 200, started)
                return JSONResponse(json.loads(cached), status_code=200)
            cache_misses.inc()
        except Exception:  # noqa: BLE001 - Redis es opcional, degradamos
            cache_fallbacks.inc()

    payload, status = await _from_legacy(tramite_id)

    if state["cache_enabled"] and status == 200:
        try:
            await redis_client.setex(
                _key(tramite_id), state["ttl_seconds"], json.dumps(payload)
            )
        except Exception:  # noqa: BLE001
            cache_fallbacks.inc()

    metrics.observe("tramites", target, status, started)
    return JSONResponse(payload, status_code=status)
