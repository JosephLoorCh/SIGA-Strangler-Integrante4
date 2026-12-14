"""Métricas Prometheus compartidas (nomenclatura `siga_*`).

Cada contenedor tiene su propio registro global de prometheus_client, por lo que
instanciar `ServiceMetrics` una sola vez por proceso es suficiente.
"""
from __future__ import annotations

import time

from fastapi.responses import Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)

HIST_BUCKETS = (0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0)


class ServiceMetrics:
    def __init__(self, service: str) -> None:
        self.service = service
        self.requests = Counter(
            "siga_http_requests_total",
            "Total de peticiones HTTP atendidas",
            ["service", "route", "target", "status"],
        )
        self.duration = Histogram(
            "siga_http_request_duration_seconds",
            "Latencia de peticiones HTTP (segundos)",
            ["service", "route", "target"],
            buckets=HIST_BUCKETS,
        )
        self.errors = Counter(
            "siga_http_errors_total",
            "Total de respuestas con error (5xx)",
            ["service", "route", "target"],
        )
        self.legacy_calls = Counter(
            "siga_legacy_calls_total",
            "Llamadas realizadas al sistema legado",
            ["service", "route"],
        )
        self.legacy_errors = Counter(
            "siga_legacy_errors_total",
            "Llamadas al legado que terminaron en error",
            ["service", "route"],
        )
        self.cb_state = Gauge(
            "siga_circuit_breaker_state",
            "Estado del circuit breaker: 0=cerrado, 1=semiabierto, 2=abierto",
            ["service"],
        )

    @staticmethod
    def start_timer() -> float:
        return time.monotonic()

    def observe(self, route: str, target: str, status: int, started: float) -> None:
        elapsed = time.monotonic() - started
        self.requests.labels(self.service, route, target, str(status)).inc()
        self.duration.labels(self.service, route, target).observe(elapsed)
        if status >= 500:
            self.errors.labels(self.service, route, target).inc()

    def count_legacy(self, route: str, ok: bool) -> None:
        self.legacy_calls.labels(self.service, route).inc()
        if not ok:
            self.legacy_errors.labels(self.service, route).inc()


def prometheus_response() -> Response:
    """Respuesta HTTP lista para /metrics."""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
