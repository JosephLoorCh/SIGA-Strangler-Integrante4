# Arquitectura del laboratorio

## Diagrama de componentes

```mermaid
flowchart LR
    K6[k6 / runner.py] -->|HTTP| FACHADA

    subgraph SIGA+N
      FACHADA[Fachada Strangler\n:8000]
      T[servicio-tramites\n:8001\nCaché Redis]
      C[servicio-citas\n:8002\nBulkhead]
      B[servicio-becas\n:8003\nCola / sync]
      W[worker-becas\nStream consumer]
    end

    subgraph Legado
      TX[Toxiproxy\n:8474 control / :8475 proxy]
      L[legado-simulado\n:18000 debug]
    end

    R[(Redis\n:6379)]
    P[Prometheus\n:9090]
    G[Grafana\n:3000]

    FACHADA -->|baseline 100%| TX
    FACHADA -->|variant N%| T
    FACHADA -->|variant N%| C
    FACHADA -->|variant N%| B
    T --> TX
    C --> TX
    B --> TX
    W --> TX
    T <--> R
    B --> R
    W <--> R
    TX --> L

    P -.scrape.-> FACHADA
    P -.scrape.-> T
    P -.scrape.-> C
    P -.scrape.-> B
    P -.scrape.-> W
    P -.scrape.-> L
    G --> P
```

## Flujo de una petición

1. k6 (o el navegador) llama siempre a la **fachada** (`localhost:8000`).
2. La fachada detecta la ruta (`/tramites`, `/citas`, `/becas`) y aplica:
   - `MOVE` `baseline` → 100% al legado vía Toxiproxy.
   - `MODE` `variant` → `TRAFFIC_SPLIT_PCT` % a los servicios nuevos; el resto al legado.
   - Los overrides `ROUTE_TRAMITES`, `ROUTE_CITAS`, `ROUTE_BECAS` (`auto|legacy|new`) tienen prioridad.
3. Los servicios nuevos **nunca** hablan directo con el legado: lo hacen a través de Toxiproxy, con Circuit Breaker + Retry.
4. Prometheus raspa `/metrics` de cada contenedor cada 5 s; Grafana ya trae el datasource y el dashboard provisionados.

## Componentes y responsabilidades

| Componente | Responsabilidad | Patrón que demuestra |
|---|---|---|
| `fachada/` | único punto de entrada, enrutado dinámico, health checks, métricas | Strangler Fig / canary / rollback |
| `legado-simulado/` | latencia base + jitter, pool de concurrencia, tasa de fallo, datos sintéticos | cuello de botella monolítico |
| `toxiproxy/` | inyección de latencia/fallas sin cambiar código | degradación controlada |
| `servicio-tramites/` | solo lectura, caché Redis opcional | Cache-aside |
| `servicio-citas/` | cupos limitados, rechazo rápido | Bulkhead |
| `servicio-becas/` | `sync` vs `queue` | Queue-based load leveling |
| `worker-becas/` | consumer group Redis Streams, ACK tras éxito | resiliencia ante reintentos |
| `common/resilience.py` | Circuit Breaker + Retry/backoff compartidos | Circuit Breaker |

## Decisiones de diseño

- **Un único proceso Redis** para caché y Streams: reduce huella en PCs con poca RAM.
- **Servicios nuevos con una sola réplica**: el estado de cupos y del circuit breaker es en memoria, lo cual es intencional en el laboratorio para que las métricas sean deterministas. En producción se movería a Redis.
- **Datos 100% sintéticos**: generados en `legado-simulado/data.py` desde una semilla (`SEED`). No hay fixtures con datos personales.
- **Toxiproxy en la ruta completa**: incluso los servicios nuevos sufren la degradación del legado; por eso se aprecia el efecto del Circuit Breaker.
- **Enrutado en caliente**: `POST /admin/config` permite alternar baseline/variant sin recrear contenedores, lo que hace el rollback instantáneo.
