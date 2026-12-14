# Escenarios de prueba y reparto de trabajo

Cada integrante clona el repo, levanta **su propio** entorno y ejecuta **su**
escenario con 3 repeticiones. El perfil de carga por defecto es moderado
(≤ 40 VU); si la PC es humilde, bajar `K6_PEAK_VUS` y `K6_PEAK_SECONDS` en `.env`.

| # | Script | Integrante | Patrón evaluado | Métrica clave |
|---|---|---|---|---|
| 01 | `01-pico-matricula-tramites.js` | 1 | Strangler + caché de lectura | p95, RPS, hit ratio |
| 02 | `02-citas-medicas.js` | 2 | Bulkhead | 429/s, p95, cupos |
| 03 | `03-cierre-becas.js` | 3 | Queue-based load leveling | longitud de cola, RPS, 202/s |
| 04 | `04-degradacion-legado.js` | 4 | Circuit Breaker + Retry | tasa de error, p95, estado CB |

## Perfil de carga (todos los scripts)

`buildOptions()` en `pruebas-carga/lib/common.js` define cuatro etapas:

1. **Rampa** al 50% del pico (`K6_RAMP_SECONDS`).
2. **Rampa** al pico (`K6_PEAK_VUS`).
3. **Carga sostenida** en el pico (`K6_PEAK_SECONDS`).
4. **Bajada** a 0 VUs.

## Comandos por escenario

Sustituir `<ESC>` por `01`, `02`, `03` o `04`.

### Línea base (sin patrón: 100% al legado)

```bash
python3 pruebas-carga/runner.py -s <ESC> -m baseline -r 3
```

### Variante (con patrón: 50% a servicios nuevos)

```bash
python3 pruebas-carga/runner.py -s <ESC> -m variant -r 3 --split 50
```

El runner configura la fachada vía `/admin/config` antes de cada tanda, ejecuta
k6 3 veces y escribe `pruebas-carga/resultados/resumen-<ESC>-<modo>-*.csv|json`.

## Ajustes específicos

- **Escenario 01 (caché):** para comparar dentro de la variante,
  `curl -X POST localhost:8001/admin/config -H 'Content-Type: application/json' -d '{"cache_enabled":false}'`.
- **Escenario 02 (bulkhead):** cambiar `CITAS_MAX_CONCURRENT` en `.env` o en
  caliente: `curl -X POST localhost:8002/admin/config -H 'Content-Type: application/json' -d '{"max_concurrent":2}'`.
  (Un 429 cuenta como error en k6; por eso el umbral de error del script es 0.60.)
- **Escenario 03 (cola):** alternar `BECAS_MODE` en `.env` entre `sync` y `queue`,
  o en caliente: `curl -X POST localhost:8003/admin/config -H 'Content-Type: application/json' -d '{"mode":"sync"}'`.
- **Escenario 04 (degradación):** el propio script activa Toxiproxy y el
  `failure_rate` en `setup()` y lo limpia en `teardown()`. Si se interrumpe,
  ejecutar `python3 pruebas-carga/toxiproxy-control.py disable`.

## Cómo rellenar los ADR

Comparar los CSV de baseline vs. variant y copiar los valores de `p95_ms`,
`rps` y `tasa_error` en el campo **7. Hipótesis y evidencia experimental** del
ADR correspondiente. El campo **9. Criterio de revisión** debe ser medible,
por ejemplo: *"si p95(variant) > p95(baseline) durante 2 ejecuciones, revisar"*.
