// Escenario 03 | Integrante 3 | Queue-based load leveling (servicio-becas)
// Cierre de becas: ráfaga de postulaciones que la cola debe absorber (202).
import http from 'k6/http';
import { check, sleep } from 'k6';
import {
  baseUrl,
  buildOptions,
  pickEstudianteId,
  stamp,
} from './lib/common.js';

export const options = buildOptions({
  peakVus: 40,
  rampSeconds: 6,
  peakSeconds: 25,
  tags: { escenario: '03-cierre-becas' },
});

const TIPOS_BECA = ['BEC-AYUD-2026', 'BEC-MERITO-2026', 'BEC-EXT-2026'];

export default function () {
  const payload = JSON.stringify({
    estudiante_id: pickEstudianteId(),
    beca_id: TIPOS_BECA[__ITER % TIPOS_BECA.length],
  });
  const response = http.post(`${baseUrl()}/becas`, payload, {
    headers: { 'Content-Type': 'application/json' },
    tags: stamp({ ruta: 'becas' }),
  });
  check(response, {
    'postulación admitida (200/202)': (r) => r.status === 200 || r.status === 202,
  });
  sleep(0.05);
}
