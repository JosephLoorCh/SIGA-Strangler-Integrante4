# Operaciones y resolución de problemas

## Ciclo de vida

```bash
cp .env.example .env
docker compose up -d
docker compose ps
docker compose logs -f --tail=100
docker compose down
docker compose down -v          # borra también datos de Prometheus/Grafana
```

## Verificación rápida

```bash
curl -fsS http://localhost:8000/health
curl -fsS http://localhost:8000/admin/config
curl -fsS http://localhost:8000/tramites/42
curl -fsS http://localhost:9090/-/healthy
```

## Alternar modos sin reiniciar

```bash
# Rollback inmediato a línea base
curl -X POST http://localhost:8000/admin/config \
  -H 'Content-Type: application/json' -d '{"mode":"baseline"}'

# Variante con 50% de tráfico nuevo
curl -X POST http://localhost:8000/admin/config \
  -H 'Content-Type: application/json' -d '{"mode":"variant","split":50}'

# Forzar TODO el tráfico al legado (equivalente a baseline)
curl -X POST http://localhost:8000/admin/config \
  -H 'Content-Type: application/json' -d '{"routes":{"tramites":"legacy","citas":"legacy","becas":"legacy"}}'
```

## Inyección manual de fallas

```bash
python3 pruebas-carga/toxiproxy-control.py enable --latency 2000 --jitter 500 --failure-rate 0.3
python3 pruebas-carga/toxiproxy-control.py status
python3 pruebas-carga/toxiproxy-control.py disable
```

## Problemas frecuentes

| Síntoma | Causa probable | Acción |
|---|---|---|
| `fachada` no saludable | servicios nuevos aún arrancando | esperar ~30 s y repetir `docker compose ps` |
| El proxy de Toxiproxy no existe | `toxiproxy-init` no corrió | `docker compose up -d --force-recreate toxiproxy-init` |
| `k6: command not found` | k6 no instalado en el host | usar `docker compose --profile k6 run --rm k6 version` o el flag `--k6-cmd` del runner |
| p95 muy alto en baseline | es esperado: pool del legado saturado | reducir `K6_PEAK_VUS` en `.env` |
| Muchos 429 en citas | bulkhead funcionando | revisar panel "Bulkhead de citas" en Grafana |
| Cola no drena | worker caído | `docker compose logs -f worker-becas` |
| Dashboard vacío | datasource no listo | esperar 10 s; Grafana re-aprovisiona cada 10 s |

## Ejecutar k6 desde contenedor (sin instalar en el host)

```bash
docker compose --profile k6 run --rm k6 run 01-pico-matricula-tramites.js
# O con el runner:
python3 pruebas-carga/runner.py -s 01 -m variant -r 3 \
  --base-url http://fachada:8000 \
  --k6-cmd "docker compose --profile k6 run --rm -T k6"
```

> Nota: el runner necesita alcanzar la fachada para configurarla. Si se ejecuta
> desde el host con `--base-url http://fachada:8000`, el DNS `fachada` no existe
> en el host; use `http://localhost:8000` para `/admin/config` y deje que el
> contenedor k6 use su propio `K6_BASE_URL`.
