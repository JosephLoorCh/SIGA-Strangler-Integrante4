"""Fachada / proxy inverso sin estado con enrutado dinámico (Strangler Fig).

Modos:
  * baseline -> 100% del tráfico al legado (a través de Toxiproxy).
  * variant  -> TRAFFIC_SPLIT_PCT del tráfico a los servicios nuevos, el resto
               al legado, de forma aleatoria por petición (canary).

El enrutado puede cambiar en caliente con POST /admin/config, sin reiniciar.
"""
from __future__ import annotations

import asyncio
import os
import random

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

from common.config import env_float, env_int
from common.metrics import ServiceMetrics, prometheus_response

metrics = ServiceMetrics("fachada")
HTTP_TIMEOUT = env_float("HTTP_TIMEOUT", 10.0)
client = httpx.AsyncClient(timeout=HTTP_TIMEOUT, follow_redirects=False)

TARGETS = {
    "tramites": {
        "legacy": os.getenv("LEGADO_URL", "http://toxiproxy:8475"),
        "new": os.getenv("TRAMITES_URL", "http://servicio-tramites:8000"),
    },
    "citas": {
        "legacy": os.getenv("LEGADO_URL", "http://toxiproxy:8475"),
        "new": os.getenv("CITAS_URL", "http://servicio-citas:8000"),
    },
    "becas": {
        "legacy": os.getenv("LEGADO_URL", "http://toxiproxy:8475"),
        "new": os.getenv("BECAS_URL", "http://servicio-becas:8000"),
    },
}

HOP_BY_HOP = {
    "host",
    "content-length",
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
}

METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"]


class AdminConfig(BaseModel):
    mode: str | None = None
    split: int | None = None
    routes: dict[str, str] | None = None


class RoutingConfig:
    def __init__(self) -> None:
        self.mode = os.getenv("MODE", "baseline").lower()
        self.split = env_int("TRAFFIC_SPLIT_PCT", 50)
        self.routes = {
            "tramites": os.getenv("ROUTE_TRAMITES", "auto").lower(),
            "citas": os.getenv("ROUTE_CITAS", "auto").lower(),
            "becas": os.getenv("ROUTE_BECAS", "auto").lower(),
        }
        self.lock = asyncio.Lock()

    def decide(self, route: str) -> str:
        override = self.routes.get(route, "auto")
        if override == "legacy":
            return "legacy"
        if override == "new":
            return "new"
        if self.mode == "baseline":
            return "legacy"
        return "new" if random.random() * 100.0 < self.split else "legacy"

    def snapshot(self) -> dict:
        return {
            "mode": self.mode,
            "split": self.split,
            "routes": dict(self.routes),
            "targets": TARGETS,
        }

    async def update(self, patch: AdminConfig) -> dict:
        async with self.lock:
            if patch.mode is not None:
                mode = patch.mode.lower()
                if mode not in {"baseline", "variant"}:
                    raise ValueError("mode debe ser 'baseline' o 'variant'")
                self.mode = mode
            if patch.split is not None:
                self.split = max(0, min(100, int(patch.split)))
            if patch.routes is not None:
                for key, value in patch.routes.items():
                    if key in self.routes and value.lower() in {"auto", "legacy", "new"}:
                        self.routes[key] = value.lower()
            return self.snapshot()


routing = RoutingConfig()

app = FastAPI(title="Fachada Strangler SIGA+N", version="1.0.0")


def _detect_route(path: str) -> str | None:
    for route in TARGETS:
        if path == f"/{route}" or path.startswith(f"/{route}/"):
            return route
    return None


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "servicio": "fachada", "config": routing.snapshot()}


@app.get("/metrics")
async def metrics_endpoint() -> object:
    return prometheus_response()


@app.get("/admin/config")
async def get_config() -> dict:
    return routing.snapshot()


@app.post("/admin/config")
async def set_config(cfg: AdminConfig) -> JSONResponse:
    try:
        return JSONResponse(await routing.update(cfg))
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


@app.api_route("/{path:path}", methods=METHODS)
async def proxy(path: str, request: Request) -> Response:
    full_path = "/" + path
    route = _detect_route(full_path)
    if route is None:
        return JSONResponse(
            {"error": "ruta no gestionada por la fachada", "path": full_path},
            status_code=404,
        )

    target = routing.decide(route)
    base_url = TARGETS[route][target]
    url = base_url.rstrip("/") + full_path
    if request.url.query:
        url += "?" + request.url.query
    headers = {
        key: value
        for key, value in request.headers.items()
        if key.lower() not in HOP_BY_HOP
    }
    started = metrics.start_timer()
    status = 502
    try:
        upstream = await client.request(
            request.method,
            url,
            content=await request.body(),
            headers=headers,
        )
        status = upstream.status_code
        response_headers = {}
        content_type = upstream.headers.get("content-type")
        if content_type:
            response_headers["content-type"] = content_type
        return Response(content=upstream.content, status_code=status, headers=response_headers)
    except Exception as exc:  # noqa: BLE001 - queremos métricas de cualquier fallo
        status = 502
        return JSONResponse(
            {
                "error": "upstream_unavailable",
                "detail": str(exc),
                "route": route,
                "target": target,
            },
            status_code=502,
        )
    finally:
        metrics.observe(route, target, status, started)
