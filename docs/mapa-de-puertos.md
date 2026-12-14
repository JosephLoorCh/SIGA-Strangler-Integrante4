# Mapa de puertos

Todos los puertos son configurables en `.env` (ver `.env.example`).

| Servicio | Puerto host | Puerto contenedor | Uso |
|---|---:|---:|---|
| fachada | 8000 | 8000 | **Único entrypoint** para k6 y pruebas manuales |
| servicio-tramites | 8001 | 8000 | debug directo del servicio de trámites |
| servicio-citas | 8002 | 8000 | debug directo de citas |
| servicio-becas | 8003 | 8000 | debug directo de becas |
| legado-simulado | 18000 | 8000 | solo debug y `/admin/config` del legado |
| Redis | 6379 | 6379 | caché + Streams |
| Toxiproxy (control API) | 8474 | 8474 | crear/eliminar proxies y toxics |
| Toxiproxy (proxy legado) | 8475 | 8475 | tráfico degradable al legado |
| Prometheus | 9090 | 9090 | consultas PromQL |
| Grafana | 3000 | 3000 | dashboard (admin/admin por defecto) |

## Endpoints útiles

| Método | URL | Descripción |
|---|---|---|
| GET | `http://localhost:8000/health` | salud de la fachada + configuración actual |
| GET/POST | `http://localhost:8000/admin/config` | ver/cambiar modo, split y rutas en caliente |
| GET | `http://localhost:8000/metrics` | métricas de la fachada |
| GET/POST | `http://localhost:18000/admin/config` | latencia, jitter, failure_rate y concurrencia del legado |
| GET | `http://localhost:8474/proxies` | estado de Toxiproxy |
| GET | `http://localhost:8002/cupos` | cupos y tamaño del bulkhead |
| GET | `http://localhost:8003/queue` | longitud de la cola de becas |
| GET | `http://localhost:8000/tramites/42` | petición de ejemplo (pasa por la fachada) |
