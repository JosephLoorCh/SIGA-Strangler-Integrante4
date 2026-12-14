// Utilidades compartidas por los scripts k6 del laboratorio SIGA+N.
// Perfil de carga completo: rampa -> pico -> carga sostenida -> bajada.

export function baseUrl() {
  return __ENV.K6_BASE_URL || __ENV.BASE_URL || 'http://localhost:8000';
}

export function buildOptions(config = {}) {
  const peakVus = parseInt(__ENV.K6_PEAK_VUS || config.peakVus || '30', 10);
  const ramp = parseInt(__ENV.K6_RAMP_SECONDS || config.rampSeconds || '10', 10);
  const peak = parseInt(__ENV.K6_PEAK_SECONDS || config.peakSeconds || '30', 10);
  const p95Limit = __ENV.K6_P95_LIMIT_MS || config.p95Limit || '2000';

  // null -> no aplicamos umbral de errores (útil en escenarios de degradación,
  // donde los 5xx son la señal que queremos medir, no un fallo del script).
  const errorLimit =
    config.errorLimit === null
      ? null
      : __ENV.K6_ERROR_LIMIT || config.errorLimit || '0.05';

  const thresholds = {
    http_req_duration: [`p(95)<${p95Limit}`],
  };
  if (errorLimit !== null) {
    thresholds.http_req_failed = [`rate<${errorLimit}`];
  }

  return {
    stages: [
      { duration: `${ramp}s`, target: Math.max(1, Math.round(peakVus / 2)) }, // rampa
      { duration: `${ramp}s`, target: peakVus }, // rampa al pico
      { duration: `${peak}s`, target: peakVus }, // carga sostenida en el pico
      { duration: `${ramp}s`, target: 0 }, // bajada
    ],
    thresholds,
    summaryTrendStats: ['min', 'avg', 'med', 'p(90)', 'p(95)', 'max'],
    tags: Object.assign({ laboratorio: 'siga-strangler' }, config.tags || {}),
  };
}

// ID determinístico dentro del rango sintético 1..5000.
export function pickTramiteId() {
  return 1 + ((__VU * 1000 + __ITER) % 5000);
}

export function pickEstudianteId() {
  return 1 + ((__VU * 137 + __ITER * 7) % 300);
}

export function stamp(tags) {
  return Object.assign({ vu: __VU, iter: __ITER }, tags || {});
}
