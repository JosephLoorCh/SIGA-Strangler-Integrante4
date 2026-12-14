// Escenario 02 | Integrante 2 | Bulkhead (servicio-citas)
// Agendamiento masivo de citas sobre cupos limitados. Un 429 del bulkhead se
// cuenta como error en k6; por eso el umbral por defecto se relaja a 0.60.
import http from 'k6/http';
import { check, sleep } from 'k6';
import {
  baseUrl,
  buildOptions,
  pickEstudianteId,
  stamp,
} from './lib/common.js';

export const options = buildOptions({
  peakVus: 25,
  rampSeconds: 8,
  peakSeconds: 25,
  errorLimit: __ENV.K6_ERROR_LIMIT || '0.60',
  tags: { escenario: '02-citas-medicas' },
});

const FECHAS = ['2026-03-09', '2026-03-10', '2026-03-11', '2026-03-12'];

export default function () {
  const payload = JSON.stringify({
    estudiante_id: pickEstudianteId(),
    fecha: FECHAS[__ITER % FECHAS.length],
    especialidad: 'General',
  });
  const response = http.post(`${baseUrl()}/citas`, payload, {
    headers: { 'Content-Type': 'application/json' },
    tags: stamp({ ruta: 'citas' }),
  });
  check(response, {
    'respuesta esperada (200/409/429)': (r) =>
      r.status === 200 || r.status === 409 || r.status === 429,
  });
  sleep(0.1);
}
