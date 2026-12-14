"""Inicialización idempotente del proxy de Toxiproxy (solo stdlib).

Crea el proxy `legado` apuntando a legado-simulado:8000. Se ejecuta como
contenedor one-shot; si el proxy ya existe, solo lo habilita.
"""
from __future__ import annotations

import json
import os
import time
import urllib.request

TOXIPROXY_URL = os.getenv("TOXIPROXY_URL", "http://toxiproxy:8474").rstrip("/")
PROXY_NAME = os.getenv("PROXY_NAME", "legado")
PROXY_LISTEN = os.getenv("PROXY_LISTEN", "0.0.0.0:8475")
UPSTREAM = os.getenv("LEGADO_UPSTREAM", "legado-simulado:8000")


def api(method: str, path: str, payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(
        TOXIPROXY_URL + path,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=5) as response:
        body = response.read().decode("utf-8")
    return json.loads(body) if body else {}


def wait_for_api() -> None:
    for attempt in range(60):
        try:
            api("GET", "/proxies")
            return
        except Exception:  # noqa: BLE001 - Toxiproxy aún no escucha
            time.sleep(1)
    raise RuntimeError("Toxiproxy no respondió en 60s")


def main() -> None:
    wait_for_api()
    proxies = api("GET", "/proxies")
    if PROXY_NAME in proxies:
        print(f"[toxiproxy-init] proxy '{PROXY_NAME}' ya existe; habilitando")
        result = api("POST", f"/proxies/{PROXY_NAME}", {"enabled": True})
    else:
        print(f"[toxiproxy-init] creando proxy '{PROXY_NAME}' -> {UPSTREAM}")
        result = api(
            "POST",
            "/proxies",
            {
                "name": PROXY_NAME,
                "listen": PROXY_LISTEN,
                "upstream": UPSTREAM,
                "enabled": True,
            },
        )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
