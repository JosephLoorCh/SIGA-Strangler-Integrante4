# SIGA-IES → SIGA+N | Laboratorio de migración incremental con Strangler Fig

Repositorio base para un proyecto académico grupal (4 integrantes): un laboratorio
virtual de pruebas de estrés que compara **Línea Base (sin patrón)** contra
**Variante (con patrón)** en la migración incremental de un sistema legado
universitario hacia una nueva plataforma.

> Universidad Pública del Litoral (institución ficticia): ~12.000 estudiantes,
> 850 docentes, 300 administrativos. **Todos los datos son 100 % sintéticos** y se
> generan en memoria desde una semilla (`SEED`). No hay datos reales ni secretos.

Cada integrante clona el repo en su PC, levanta el entorno con un solo comando y
ejecuta **su** escenario sin saturar la máquina de los demás.

---

## 1. Estructura del repositorio

```
.
├── docker-compose.yml            # Entorno completo (todos los servicios)
├── .env.example                  # Todas las variables configurables
├── Makefile                      # Atajos: up, down, logs, baseline, variant
├── fachada/                      # Proxy Strangler sin estado + admin config
├── legado-simulado/              # Monolito con latencia y pool limitado
├── toxiproxy/                    # Init del proxy + script de control de fallas
├── servicios/
│   ├── common/                   # Métricas + Circuit Breaker/Retry compartidos
│   ├── servicio-tramites/        # Caché de lectura con Redis
│   ├── servicio-citas/           # Bulkhead sobre cupos limitados
│   ├── servicio-becas/           # Sync vs. cola (Redis Streams)
│   └── worker-becas/             # Consumer de la cola con ACK
├── observabilidad/
│   ├── prometheus/               # Scrape config (5 s)
│   └── grafana/                  # Datasource + dashboard preconfigurados
├── pruebas-carga/
│   ├── 01-pico-matricula-tramites.js
│   ├── 02-citas-medicas.js
│   ├── 03-cierre-becas.js
│   ├── 04-degradacion-legado.js
│   ├── lib/common.js             # Perfil rampa / pico / sostenida
│   ├── runner.py                 # 3 repeticiones + CSV/JSON
│   ├── toxiproxy-control.py      # Inyección manual de latencia/fallos
│   └── resultados/               # Salidas ignoradas por Git
├── adrs/                         # Plantilla + ADR-001..004 en blanco
└── docs/                         # Arquitectura, puertos, escenarios, operaciones, validación
```

Detalle de la arquitectura: [`docs/arquitectura.md`](docs/arquitectura.md).

```mermaid
flowchart LR
  K6[k6] --> F[Fachada Strangler :8000]
  F -->|baseline 100%| TX[Toxiproxy :8475] --> L[Legado simulado]
  F -->|variant N%| T[trámites + Redis]
  F -->|variant N%| C[citas + Bulkhead]
  F -->|variant N%| B[becas + Cola] --> W[worker]
  T --> TX
  C --> TX
  B --> TX
  W --> TX
  P[Prometheus] -.-> F & T & C & B & W & L
  G[Grafana] --> P
```

---

## 2. Mapa de puertos

| Servicio | Host | Uso |
|---|---:|---|
| **fachada** | **8000** | **Entry único de todas las pruebas** |
| servicio-tramites | 8001 | debug directo |
| servicio-citas | 8002 | debug directo |
| servicio-becas | 8003 | debug directo |
| legado-simulado | 18000 | debug y `/admin/config` |
| Redis | 6379 | caché + Streams |
| Toxiproxy control | 8474 | API de toxics |
| Toxiproxy proxy | 8475 | legado degradable |
| Prometheus | 9090 | métricas |
| Grafana | 3000 | dashboard (admin/admin) |

Tabla completa y endpoints: [`docs/mapa-de-puertos.md`](docs/mapa-de-puertos.md).

---

## 3. Puesta en marcha (paso a paso)

### Requisitos

- Docker Engine + Docker Compose v2
- Python 3.9+ (solo para `runner.py` y `toxiproxy-control.py`)
- k6 en el host **o** usar el perfil `k6` de Compose (no instalar nada)

### Pasos

```bash
# 1) Clonar y entrar
git clone <URL_DEL_REPO> SIGA-Strangel
cd SIGA-Strangel

# 2) Configurar (opcional: ya hay defaults seguros)
cp .env.example .env

# 3) Levantar TODO
docker compose up -d

# 4) Esperar a que todos estén healthy (~30 s) y verificar
docker compose ps
curl -fsS http://localhost:8000/health
curl -fsS http://localhost:8000/tramites/42
```

Abrir:

- Grafana: <http://localhost:3000> (admin/admin) → carpeta **SIGA** → dashboard **SIGA+N | Laboratorio Strangler Fig**
- Prometheus: <http://localhost:9090>
- Configuración de la fachada: <http://localhost:8000/admin/config>

Si algo no arranca: [`docs/operaciones.md`](docs/operaciones.md).

> **Antes de la primera ejecución:** revisar [`docs/validacion.md`](docs/validacion.md).
> Registra qué se verificó en estático (sintaxis, JSON/YAML y `docker compose config`)
> y qué queda pendiente: el build y el `up` reales, porque el daemon de Docker no
> estaba disponible en la máquina donde se generó el repositorio. Incluye además
> el checklist de arranque y el recordatorio de comandos.

---

## 4. Comandos exactos: Línea Base vs. Variante

El runner configura la fachada automáticamente, hace **3 repeticiones** y exporta
`pruebas-carga/resultados/resumen-<ESC>-<modo>-<fecha>.csv` y `.json` con
**p95, RPS y tasa de error**.

### Reparto por integrante

| Integrante | Escenario | Script | Patrón |
|---|---|---|---|
| 1 | Pico de matrícula / trámites | `01-pico-matricula-tramites.js` | Strangler + caché Redis |
| 2 | Citas médicas | `02-citas-medicas.js` | Bulkhead |
| 3 | Cierre de becas | `03-cierre-becas.js` | Queue-based load leveling |
| 4 | Degradación del legado | `04-degradacion-legado.js` | Circuit Breaker + Retry |

### Integrante 1 — trámites

```bash
# Línea base (100% legado)
python3 pruebas-carga/runner.py -s 01 -m baseline -r 3

# Variante (50% servicios nuevos, caché activa)
python3 pruebas-carga/runner.py -s 01 -m variant -r 3 --split 50
```

### Integrante 2 — citas

```bash
python3 pruebas-carga/runner.py -s 02 -m baseline -r 3
python3 pruebas-carga/runner.py -s 02 -m variant -r 3 --split 50
```

### Integrante 3 — becas

```bash
python3 pruebas-carga/runner.py -s 03 -m baseline -r 3
python3 pruebas-carga/runner.py -s 03 -m variant -r 3 --split 50
```

### Integrante 4 — degradación

```bash
python3 pruebas-carga/runner.py -s 04 -m baseline -r 3
python3 pruebas-carga/runner.py -s 04 -m variant -r 3 --split 50
```

> El escenario 04 activa latencia extrema y fallos en Toxiproxy dentro de `setup()`
> y los limpia en `teardown()`. Si se interrumpe:
> `python3 pruebas-carga/toxiproxy-control.py disable`.

### Si no quieres instalar k6 en el host

```bash
docker compose --profile k6 run --rm k6 run 01-pico-matricula-tramites.js
```

O usa el runner con `--k6-cmd "docker compose --profile k6 run --rm -T k6"`.

### Rollback inmediato (sin reiniciar nada)

```bash
curl -X POST http://localhost:8000/admin/config \
  -H 'Content-Type: application/json' -d '{"mode":"baseline"}'
```

Guía completa de los 4 escenarios y ajustes: [`docs/escenarios.md`](docs/escenarios.md).

---

## 5. ADRs

Carpeta `adrs/` con plantilla de **10 campos** y los archivos `ADR-001.md` a
`ADR-004.md` listos para completar:

1. **ADR-001** — Strangler Fig con fachada enrutadora
2. **ADR-002** — Caché de lectura con Redis para trámites
3. **ADR-003** — Bulkhead para citas médicas
4. **ADR-004** — Cola + Circuit Breaker hacia el legado

Volcar en el campo *Hipótesis y evidencia experimental* los valores de p95/RPS/error
de los CSV generados. Plantilla: [`adrs/_plantilla.md`](adrs/_plantilla.md).

---

## 6. Observabilidad

Prometheus raspa `/metrics` cada 5 s. Grafana trae datasource y dashboard
provisionados con paneles de:

- RPS por servicio y destino
- Latencia p95 por ruta y destino
- Tasa de errores 5xx
- Acierto de caché (hit ratio)
- Longitud de la cola de becas
- Bulkhead: ocupación y rechazos
- Concurrencia del pool del legado
- Estado del Circuit Breaker (0 cerrado / 1 semiabierto / 2 abierto)

---

## 7. Notas para el equipo

- No editar datos "reales": el generador `legado-simulado/data.py` produce legajos
  y nombres sintéticos a partir de `SEED`; cambiar la semilla cambia todo el dataset.
- Cada integrante debe trabajar en su rama y **no commitear** `pruebas-carga/resultados/*`
  (ya está en `.gitignore`).
- Para bajar la carga en una PC modesta: reducir `K6_PEAK_VUS`, `K6_PEAK_SECONDS` y
  `LEGADO_MAX_CONCURRENCY` en `.env` y reiniciar con `docker compose up -d`.
