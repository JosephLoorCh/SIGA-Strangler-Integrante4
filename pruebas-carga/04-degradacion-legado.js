// Escenario 04 | Integrante 4 | Circuit Breaker + Retry con backoff
// Inyecta latencia extrema y fallos en el legado DURANTE la prueba:
//   - Toxiproxy: toxic de latencia "k6-latencia" (setup -> teardown)
//   - Legado: failure_rate vía /admin/config (setup -> teardown)
// No se aplica umbral de http_req_failed: los 5xx son la señal a medir.
import http from 'k6/http';
import { check, sleep } from 'k6';
import { baseUrl, buildOptions, pickTramiteId, stamp } from './lib/common.js';

export const options = buildOptions({
  peakVus: 20,
  rampSeconds: 8,
  peakSeconds: 25,
  errorLimit: null,
  tags: { escenario: '04-degradacion-legado' },
});

const TOXIPROXY_URL = __ENV.TOXIPROXY_URL || 'http://localhost:8474';
const PROXY = __ENV.TOXIPROXY_PROXY || 'legado';
const LEGADO_ADMIN = __ENV.LEGADO_ADMIN_URL || 'http://localhost:18000';
const TOXIC = 'k6-latencia';
const JSON_HEADERS = { 'Content-Type': 'application/json' };

function toxicBody() {
  return JSON.stringify({
    name: TOXIC,
    type: 'latency',
    stream: 'downstream',
    toxicity: 1.0,
    attributes: {
      latency: parseInt(__ENV.K6_TOXIC_LATENCY_MS || '2000', 10),
      jitter: parseInt(__ENV.K6_TOXIC_JITTER_MS || '500', 10),
    },
  });
}

export function setup() {
  // Recrear el toxic para que la prueba sea idempotente.
  http.del(`${TOXIPROXY_URL}/proxies/${PROXY}/toxics/${TOXIC}`);
  const added = http.post(
    `${TOXIPROXY_URL}/proxies/${PROXY}/toxics`,
    toxicBody(),
    { headers: JSON_HEADERS },
  );
  const failureRate = __ENV.K6_LEGADO_FAILURE_RATE || '0.30';
  http.post(
    `${LEGADO_ADMIN}/admin/config`,
    JSON.stringify({ failure_rate: parseFloat(failureRate) }),
    { headers: JSON_HEADERS },
  );
  return {
    toxiproxy: added.status,
    latencia_ms: __ENV.K6_TOXIC_LATENCY_MS || '2000',
    failure_rate: failureRate,
  };
}

export function teardown(data) {
  http.del(`${TOXIPROXY_URL}/proxies/${PROXY}/toxics/${TOXIC}`);
  http.post(
    `${LEGADO_ADMIN}/admin/config`,
    JSON.stringify({ failure_rate: 0 }),
    { headers: JSON_HEADERS },
  );
  console.log(`toxiproxy limpiado; configuración aplicada: ${JSON.stringify(data)}`);
}

export default function () {
  const id = pickTramiteId();
  const response = http.get(`${baseUrl()}/tramites/${id}`, {
    tags: stamp({ ruta: 'tramites-degradado' }),
    timeout: '15s',
  });
  check(response, {
    'respuesta observada (200/500/502)': (r) =>
      r.status === 200 || r.status === 500 || r.status === 502,
  });
  sleep(0.1);
}
