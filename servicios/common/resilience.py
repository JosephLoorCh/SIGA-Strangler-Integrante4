"""Circuit Breaker + Retry con backoff exponencial y jitter.

Todos los servicios que hablan con el legado usan este cliente. Se activa/desactiva
por variables de entorno para poder comparar "sin patrón" vs "con patrón".
"""
from __future__ import annotations

import asyncio
import random
import time
from dataclasses import dataclass
from typing import Any

import httpx

from .config import env_bool, env_float, env_int
from .metrics import ServiceMetrics


class CircuitOpenError(Exception):
    """El circuito está abierto; la llamada se rechaza sin contacting al legado."""


class UpstreamError(Exception):
    """El legado respondió 5xx."""


@dataclass(frozen=True)
class ResilienceConfig:
    enabled: bool
    failure_threshold: int
    recovery_timeout: float
    half_open_max_calls: int
    max_attempts: int
    base_delay: float
    jitter: float
    timeout: float

    @classmethod
    def from_env(cls) -> "ResilienceConfig":
        return cls(
            enabled=env_bool("CB_ENABLED", True),
            failure_threshold=env_int("CB_FAILURE_THRESHOLD", 5),
            recovery_timeout=env_float("CB_RECOVERY_TIMEOUT", 10.0),
            half_open_max_calls=env_int("CB_HALF_OPEN_MAX_CALLS", 2),
            max_attempts=env_int("RETRY_MAX_ATTEMPTS", 2),
            base_delay=env_float("RETRY_BASE_DELAY", 0.05),
            jitter=env_float("RETRY_JITTER", 0.05),
            timeout=env_float("HTTP_TIMEOUT", 10.0),
        )


class ResilientClient:
    """Cliente HTTP con circuit breaker y reintentos ante fallos del legado."""

    _STATE_VALUE = {"closed": 0, "half-open": 1, "open": 2}

    def __init__(
        self,
        config: ResilienceConfig | None = None,
        metrics: ServiceMetrics | None = None,
    ) -> None:
        self.cfg = config or ResilienceConfig.from_env()
        self.metrics = metrics
        self.client = httpx.AsyncClient(timeout=self.cfg.timeout, follow_redirects=False)
        self._lock = asyncio.Lock()
        self._state = "closed"
        self._failures = 0
        self._opened_at = 0.0
        self._half_calls = 0
        self._publish_state()

    def _publish_state(self) -> None:
        if self.metrics is not None:
            self.metrics.cb_state.labels(self.metrics.service).set(
                self._STATE_VALUE[self._state]
            )

    async def _guard(self) -> None:
        if not self.cfg.enabled:
            return
        async with self._lock:
            now = time.monotonic()
            if self._state == "open":
                if now - self._opened_at < self.cfg.recovery_timeout:
                    raise CircuitOpenError("circuit breaker abierto")
                self._state = "half-open"
                self._half_calls = 0
                self._publish_state()
            if self._state == "half-open":
                if self._half_calls >= self.cfg.half_open_max_calls:
                    raise CircuitOpenError(
                        "circuit breaker semiabierto: límite de llamadas de prueba"
                    )
                self._half_calls += 1

    async def _record(self, ok: bool) -> None:
        if not self.cfg.enabled:
            return
        async with self._lock:
            if ok:
                if self._state == "half-open":
                    self._half_calls = max(0, self._half_calls - 1)
                    if self._half_calls == 0:
                        self._state = "closed"
                        self._failures = 0
                else:
                    self._failures = 0
            else:
                if self._state == "half-open":
                    self._state = "open"
                    self._opened_at = time.monotonic()
                else:
                    self._failures += 1
                    if self._failures >= max(1, self.cfg.failure_threshold):
                        self._state = "open"
                        self._opened_at = time.monotonic()
            self._publish_state()

    async def request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        """Ejecuta una petición aplicando circuit breaker y reintentos."""
        last_error: BaseException | None = None
        for attempt in range(self.cfg.max_attempts + 1):
            try:
                await self._guard()
                response = await self.client.request(method, url, **kwargs)
                if response.status_code >= 500:
                    raise UpstreamError(f"legado respondió {response.status_code}")
                await self._record(True)
                return response
            except CircuitOpenError as exc:
                # No reintentamos si el circuito está abierto: fallo rápido.
                last_error = exc
                break
            except Exception as exc:  # noqa: BLE001 - queremos contar cualquier fallo
                last_error = exc
                await self._record(False)
                if attempt < self.cfg.max_attempts:
                    delay = self.cfg.base_delay * (2**attempt)
                    delay += random.uniform(0.0, self.cfg.jitter)
                    await asyncio.sleep(delay)
        raise last_error if last_error is not None else UpstreamError("fallo desconocido")

    @property
    def state(self) -> str:
        return self._state

    async def aclose(self) -> None:
        await self.client.aclose()
