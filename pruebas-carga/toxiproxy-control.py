#!/usr/bin/env python3
"""Control manual de Toxiproxy y del legado para pruebas de degradación.

Uso:
  python3 pruebas-carga/toxiproxy-control.py enable --latency 2000 --jitter 500 --failure-rate 0.3
  python3 pruebas-carga/toxiproxy-control.py disable
  python3 pruebas-carga/toxiproxy-control.py status
"""
from __future__ import annotations

import argparse
import json
import os
import urllib.error
import urllib.request

TOXIPROXY_URL = os.getenv("TOXIPROXY_URL", "http://localhost:8474").rstrip("/")
LEGADO_ADMIN = os.getenv("LEGADO_ADMIN_URL", "http://localhost:18000").rstrip("/")
PROXY = os.getenv("TOXIPROXY_PROXY", "legado")
TOXIC = os.getenv("TOXIPROXY_TOXIC", "manual-latencia")
JSON_HEADERS = {"Content-Type": "application/json"}


def call(url: str, method: str = "GET", payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers=JSON_HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            body = response.read().decode("utf-8")
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8")
        return {"error": f"HTTP {exc.code}", "body": body}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("accion", choices=["enable", "disable", "status"])
    parser.add_argument("--latency", type=int, default=2000, help="ms")
    parser.add_argument("--jitter", type=int, default=500, help="ms")
    parser.add_argument("--failure-rate", type=float, default=0.3)
    args = parser.parse_args()

    toxic_url = f"{TOXIPROXY_URL}/proxies/{PROXY}/toxics/{TOXIC}"
    if args.accion == "enable":
        call(toxic_url, "DELETE")
        created = call(
            f"{TOXIPROXY_URL}/proxies/{PROXY}/toxics",
            "POST",
            {
                "name": TOXIC,
                "type": "latency",
                "stream": "downstream",
                "toxicity": 1.0,
                "attributes": {"latency": args.latency, "jitter": args.jitter},
            },
        )
        legado = call(
            f"{LEGADO_ADMIN}/admin/config",
            "POST",
            {"failure_rate": args.failure_rate},
        )
        print(json.dumps({"toxic": created, "legado": legado}, indent=2))
    elif args.accion == "disable":
        print(json.dumps(call(toxic_url, "DELETE"), indent=2))
        print(
            json.dumps(
                call(f"{LEGADO_ADMIN}/admin/config", "POST", {"failure_rate": 0}),
                indent=2,
            )
        )
    else:
        print(json.dumps(call(f"{TOXIPROXY_URL}/proxies"), indent=2))
        print(json.dumps(call(f"{LEGADO_ADMIN}/admin/config"), indent=2))


if __name__ == "__main__":
    main()
