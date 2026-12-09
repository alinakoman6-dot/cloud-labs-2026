// Lab 2, завдання 2: профіль «мало записів, багато читань».
// Один віртуальний користувач у циклі: 1 запис (POST /children) і 9 читань,
// включно з читанням щойно створеного запису.
// Фази: наростання 0 -> N за 3 хв, стале навантаження N протягом 5 хв, спад до 0 за 2 хв.
import http from 'k6/http';
import { check, sleep } from 'k6';
import { textSummary } from 'https://jslib.k6.io/k6-summary/0.0.2/index.js';

const BASE_URL = (__ENV.BASE_URL || '').replace(/\/$/, '');
const N = parseInt(__ENV.VUS || '40', 10);
const RAMP = __ENV.RAMP || '3m';
const STEADY = __ENV.STEADY || '5m';
const DOWN = __ENV.DOWN || '2m';
const LABEL = __ENV.LABEL || 'run';
const THINK = parseFloat(__ENV.THINK || '0.3'); // пауза між ітераціями, с

export const options = {
  scenarios: {
    read_heavy: {
      executor: 'ramping-vus',
      startVUs: 0,
      stages: [
        { duration: RAMP, target: N },
        { duration: STEADY, target: N },
        { duration: DOWN, target: 0 },
      ],
      gracefulRampDown: '30s',
    },
  },
  summaryTrendStats: ['avg', 'min', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'],
  thresholds: {
    // інформаційні пороги (тест не падає, але видно в звіті)
    http_req_failed: [{ threshold: 'rate<0.01', abortOnFail: false }],
    'http_req_duration{kind:read}': [{ threshold: 'p(95)<500', abortOnFail: false }],
  },
};

const JSON_HEADERS = { 'Content-Type': 'application/json' };
const rnd = (n) => 1 + Math.floor(Math.random() * n);

export function setup() {
  if (!BASE_URL) throw new Error('BASE_URL is required');
  const res = http.post(`${BASE_URL}/auth/login`,
    JSON.stringify({ username: 'admin', password: __ENV.ADMIN_PASSWORD }), { headers: JSON_HEADERS });
  if (res.status !== 200) throw new Error(`login failed: ${res.status} ${res.body}`);
  return { token: res.json('access_token') };
}

function read(name, path) {
  const res = http.get(`${BASE_URL}${path}`, { tags: { name, kind: 'read' } });
  check(res, { [`${name} 200`]: (r) => r.status === 200 });
  return res;
}

export default function (data) {
  // 1 запис
  const res = http.post(`${BASE_URL}/children`,
    JSON.stringify({ first_name: `Load${__VU}`, last_name: `Iter${__ITER}`, birth_date: '2021-03-15' }),
    { headers: { ...JSON_HEADERS, Authorization: `Bearer ${data.token}` }, tags: { name: 'POST /children', kind: 'write' } });
  const created = check(res, { 'POST /children 201': (r) => r.status === 201 });
  const id = created ? res.json('child_id') : rnd(14);

  // 9 читань
  read('GET /children', '/children');                                   // список (кешується)
  read('GET /children/{id} (new)', `/children/${id}`);                   // щойно створений запис
  read('GET /children', '/children');
  read('GET /children/{id}', `/children/${rnd(14)}`);                    // випадковий існуючий
  read('GET /children/{id}/parents', `/children/${rnd(14)}/parents`);    // пов'язані дані
  read('GET /kindergartens/{id}', `/kindergartens/${rnd(9)}`);           // дані «автора» — садочок
  read('GET /children', '/children');
  read('GET /employees', '/employees');
  read('GET /kindergartens/{id}/groups', `/kindergartens/${rnd(9)}/groups`);

  sleep(THINK);
}

export function handleSummary(data) {
  const m = data.metrics;
  const d = m.http_req_duration.values;
  const report = {
    label: LABEL,
    base_url: BASE_URL,
    vus: N,
    stages: { ramp: RAMP, steady: STEADY, down: DOWN },
    requests_total: m.http_reqs.values.count,
    requests_per_second: +m.http_reqs.values.rate.toFixed(2),
    error_rate: +m.http_req_failed.values.rate.toFixed(5),
    latency_ms: {
      avg: +d.avg.toFixed(1), p50: +d.med.toFixed(1), p90: +d['p(90)'].toFixed(1),
      p95: +d['p(95)'].toFixed(1), p99: +d['p(99)'].toFixed(1), max: +d.max.toFixed(1),
    },
    iterations: m.iterations.values.count,
  };
  return {
    stdout: textSummary(data, { indent: ' ', enableColors: false }) + '\n' + JSON.stringify(report, null, 2) + '\n',
    [`loadtest/results/${LABEL}-summary.json`]: JSON.stringify(report, null, 2),
  };
}
