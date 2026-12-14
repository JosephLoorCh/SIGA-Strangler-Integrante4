# Validación del repositorio base y limitaciones del entorno

Este documento registra **qué se verificó** al generar el repositorio y **qué
queda pendiente** de ejecutar en la PC de cada integrante.

## Estado general

| Ítem | Estado | Detalle |
|---|---|---|
| Estructura de carpetas | ✅ Completa | Raíz, `fachada/`, `legado-simulado/`, `toxiproxy/`, `servicios/`, `observabilidad/`, `pruebas-carga/`, `adrs/`, `docs/` |
| Sintaxis Python | ✅ Verificado | `python -m compileall -q pruebas-carga servicios legado-simulado fachada toxiproxy` → sin errores |
| Dashboard de Grafana (JSON) | ✅ Verificado | `json.load(...)` → 8 paneles, uid `siga-strangler` |
| YAML (Compose, Prometheus, Grafana) | ✅ Verificado | `yaml.safe_load(...)` → OK en los 4 archivos |
| Configuración de Compose | ✅ Verificado | `docker compose config --quiet` → exit 0 |
| Build de imágenes | ⏳ Pendiente | Requiere daemon de Docker en ejecución |
| `docker compose up -d` real | ⏳ Pendiente | Requiere daemon de Docker en ejecución |
| Ejecución de los 4 escenarios k6 | ⏳ Pendiente | Requiere entorno levantado + k6 (host o perfil `k6`) |

## Limitación del entorno donde se generó el repo

El daemon de Docker **no estaba ejecutándose** en la máquina de generación:

```
failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine;
check that the path is correct and if the daemon is running
```

Por ello se validó la configuración en estático (`docker compose config`) y el
código fuente, pero **no se construyeron las imágenes ni se levantaron los
contenedores**. Esa verificación debe hacerse en la PC de cada integrante.

Si al levantar aparece cualquier error de build o de health check, copiar:

```bash
docker compose logs --tail=100
docker compose ps
```

## Checklist de primera ejecución (en cada PC)

```bash
# 0) Abrir Docker Desktop y esperar a que el daemon responda
docker info --format '{{.ServerVersion}}'

# 1) Configurar y levantar
cd <carpeta-del-repo>
cp .env.example .env
docker compose up -d

# 2) Esperar ~30 s y comprobar que TODO está healthy
docker compose ps
curl -fsS http://localhost:8000/health
curl -fsS http://localhost:8000/tramites/42
curl -fsS http://localhost:9090/-/healthy

# 3) Comprobar observabilidad
#    Grafana http://localhost:3000 (admin/admin) -> carpeta SIGA -> dashboard SIGA+N
#   Prometheus http://localhost:9090

# 4) Ejecutar el escenario propio (3 repeticiones)
python3 pruebas-carga/runner.py -s 01 -m baseline -r 3
python3 pruebas-carga/runner.py -s 01 -m variant -r 3 --split 50
```

Sustituir `01` por `02`, `03` o `04` según el integrante (ver
[`escenarios.md`](escenarios.md)).

## Uso rápido (recordatorio)

| Acción | Comando |
|---|---|
| Levantar | `docker compose up -d` |
| Ver estado | `docker compose ps` |
| Bajar | `docker compose down` |
| Línea base | `python3 pruebas-carga/runner.py -s <ESC> -m baseline -r 3` |
| Variante | `python3 pruebas-carga/runner.py -s <ESC> -m variant -r 3 --split 50` |
| Rollback | `curl -X POST localhost:8000/admin/config -H 'Content-Type: application/json' -d '{"mode":"baseline"}'` |
| Inyectar fallas | `python3 pruebas-carga/toxiproxy-control.py enable --latency 2000 --failure-rate 0.3` |
| Quitar fallas | `python3 pruebas-carga/toxiproxy-control.py disable` |
| k6 sin instalar | `docker compose --profile k6 run --rm k6 run 01-pico-matricula-tramites.js` |

Los comandos completos y explicados están en el
[`README.md`](../README.md#4-comandos-exactos-línea-base-vs-variante).
