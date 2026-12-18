#!/usr/bin/env python3
"""Runner de escenarios k6 con N repeticiones y export de métricas.

Ejemplo:
  python3 pruebas-carga/runner.py -s 01 -m baseline -r 3
  python3 pruebas-carga/runner.py -s 01 --modo variant --repeticiones 3

Salida: pruebas-carga/resultados/resumen-<escenario>-<modo>-<timestamp>.{csv,json}
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import shlex
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTADOS = ROOT / "pruebas-carga" / "resultados"
CARPETASCRIPTS = ROOT / "pruebas-carga"

SCENARIOS = [
    ("01", "01-pico-matricula-tramites.js", "01 Pico matrícula / trámites"),
    ("02", "02-citas-medicas.js", "02 Citas médicas"),
    ("03", "03-cierre-becas.js", "03 Cierre de becas"),
    ("04", "04-degradacion-legado.js", "04 Degradación del legado"),
]


def resolver(valor: str):
    valor = valor.strip().lower()
    for clave, archivo, desc in SCENARIOS:
        if valor in {clave, archivo, archivo[:-3]} or archivo.startswith(valor):
            return clave, archivo, desc
    return None


def configure_fachada(base_url: str, mode: str, split: int) -> dict:
    url = base_url.rstrip("/") + "/admin/config"
    payload = json.dumps({"mode": mode, "split": split}).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=payload,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return json.load(response)
    except (urllib.error.URLError, ValueError) as exc:
        print(f"[runner] AVISO: no se pudo configurar la fachada ({exc}).", file=sys.stderr)
        return {"error": str(exc)}


def extraer(summary_path: Path) -> dict:
    with summary_path.open("r", encoding="utf-8") as handle:
        summary = json.load(handle)
    metrics = summary.get("metrics", {})
    # k6 versions differ: some nest values under "values", while current
    # summary-export output stores the metric values directly in the object.
    def values(name: str) -> dict:
        metric = metrics.get(name, {})
        return metric.get("values", metric)

    duration = values("http_req_duration")
    requests = values("http_reqs")
    failed = values("http_req_failed")
    checks = values("checks")
    return {
        # k6 summary-export durations are already expressed in milliseconds.
        "p95_ms": duration.get("p(95)"),
        "avg_ms": duration.get("avg"),
        "rps": requests.get("rate"),
        "total_requests": requests.get("count"),
        "tasa_error": failed.get("rate", failed.get("value")),
        "checks_rate": checks.get("rate", checks.get("value")),
    }


def run_once(
    k6_cmd: list[str],
    script: Path,
    summary_path: Path,
    base_url: str,
    k6_base_url: str | None = None,
) -> int:
    env = os.environ.copy()
    # When k6 runs in Compose, it must use the service DNS name instead of the
    # host-only localhost URL used by the runner to configure the façade.
    env["K6_BASE_URL"] = k6_base_url or base_url
    env["BASE_URL"] = k6_base_url or base_url
    # Rutas relativas a `pruebas-carga/`: funcionan igual con k6 en el host
    # (cwd=CARPETASCRIPTS) que con el perfil k6 de Compose (working_dir=/scripts).
    summary_rel = Path(os.path.relpath(summary_path, CARPETASCRIPTS)).as_posix()
    command = k6_cmd + ["run", "--summary-export", summary_rel, script.name]
    print(f"[runner] {' '.join(command)}  (cwd={CARPETASCRIPTS})")
    completed = subprocess.run(command, cwd=CARPETASCRIPTS, env=env, check=False)
    return completed.returncode


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-s", "--escenario", help="01, 02, 03 o 04 (o nombre del .js)")
    parser.add_argument("-m", "--modo", choices=["baseline", "variant"], default="baseline")
    parser.add_argument("-r", "--repeticiones", type=int, default=3)
    parser.add_argument("--split", type=int, default=50, help="%% de tráfico a servicios nuevos")
    parser.add_argument("--base-url", default=os.getenv("K6_BASE_URL", "http://localhost:8000"))
    parser.add_argument(
        "--k6-base-url",
        default=None,
        help="URL que k6 usa para la fachada (p. ej. http://fachada:8000 si k6 corre en Compose)",
    )
    parser.add_argument("--k6-cmd", default="k6", help="Comando k6 (ej. 'docker compose --profile k6 run --rm -T k6')")
    parser.add_argument("--resultados", default=str(RESULTADOS))
    parser.add_argument("--list", action="store_true", help="Listar escenarios y salir")
    args = parser.parse_args()

    if args.list:
        for clave, archivo, desc in SCENARIOS:
            print(f"  {clave}  {archivo:<34} {desc}")
        return 0
    if not args.escenario:
        parser.error("falta --escenario (usa --list para ver las opciones)")

    resolved = resolver(args.escenario)
    if resolved is None:
        parser.error(f"escenario desconocido: {args.escenario}")
    clave, archivo_nombre, desc = resolved
    script = CARPETASCRIPTS / archivo_nombre
    if not script.exists():
        parser.error(f"no existe el script: {script}")

    output_dir = Path(args.resultados)
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    k6_cmd = shlex.split(args.k6_cmd)

    print(f"[runner] escenario={desc} modo={args.modo} repeticiones={args.repeticiones}")
    configure_fachada(args.base_url, args.modo, args.split)

    rows: list[dict] = []
    for rep in range(1, args.repeticiones + 1):
        summary_path = output_dir / f"tmp-summary-{clave}-{args.modo}-{rep}.json"
        code = run_once(k6_cmd, script, summary_path, args.base_url, args.k6_base_url)
        if not summary_path.exists():
            print(f"[runner] ERROR: k6 no generó {summary_path} (exit={code})", file=sys.stderr)
            continue
        metricas = extraer(summary_path)
        estado = "ok" if code in (0, 99) else f"exit={code}"
        rows.append(
            {
                "timestamp": datetime.now().isoformat(timespec="seconds"),
                "escenario": desc,
                "script": archivo_nombre,
                "modo": args.modo,
                "repeticion": rep,
                "p95_ms": round(metricas["p95_ms"], 1) if metricas["p95_ms"] is not None else "",
                "avg_ms": round(metricas["avg_ms"], 1) if metricas["avg_ms"] is not None else "",
                "rps": round(metricas["rps"], 2) if metricas["rps"] is not None else "",
                "tasa_error": round(metricas["tasa_error"], 5) if metricas["tasa_error"] is not None else "",
                "checks_rate": round(metricas["checks_rate"], 5) if metricas["checks_rate"] is not None else "",
                "estado": estado,
            }
        )
        print(
            f"[runner] rep {rep}/{args.repeticiones}: "
            f"p95={rows[-1]['p95_ms']}ms  rps={rows[-1]['rps']}  "
            f"errores={rows[-1]['tasa_error']}  ({estado})"
        )
        summary_path.unlink(missing_ok=True)

    if not rows:
        print("[runner] No se obtuvo ningún resultado.", file=sys.stderr)
        return 1

    base = f"resumen-{clave}-{args.modo}-{timestamp}"
    csv_path = output_dir / f"{base}.csv"
    json_path = output_dir / f"{base}.json"
    campos = list(rows[0].keys())
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=campos)
        writer.writeheader()
        writer.writerows(rows)
    with json_path.open("w", encoding="utf-8") as handle:
        json.dump(
            {
                "escenario": desc,
                "modo": args.modo,
                "repeticiones": args.repeticiones,
                "split": args.split,
                "resultados": rows,
            },
            handle,
            indent=2,
            ensure_ascii=False,
        )

    print(f"\n[runner] CSV : {csv_path}")
    print(f"[runner] JSON: {json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
