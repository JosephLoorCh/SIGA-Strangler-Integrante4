// Escenario 01 | Integrante 1 | Caché de lectura (servicio-tramites)
// Pico de consultas de trámites durante el período de matrícula.
import http from 'k6/http';
import { check, sleep } from 'k6';
import { baseUrl, buildOptions, pickTramiteId, stamp } from './lib/common.js';

export const options = buildOptions({
  peakVus: 30,
  rampSeconds: 10,
  peakSeconds: 30,
  tags: { escenario: '01-pico-matricula-tramites' },
});

export default function () {
  const id = pickTramiteId();
  const response = http.get(`${baseUrl()}/tramites/${id}`, {
    tags: stamp({ ruta: 'tramites' }),
  });
  check(response, {
    'consulta 200': (r) => r.status === 200,
    'cuerpo con estado': (r) => {
      try {
        return !!JSON.parse(r.body).estado;
      } catch (_e) {
        return false;
      }
    },
  });
  sleep(0.15);
}
