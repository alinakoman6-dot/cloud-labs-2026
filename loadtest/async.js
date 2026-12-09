// Lab 2, бонус 6: навантаження на асинхронний запис через чергу SQS.
// Кожен VU надсилає POST /children/async (202 Accepted) і зрідка перевіряє статус операції.
//   BASE_URL=... ADMIN_PASSWORD=... VUS=60 DURATION=4m k6 run loadtest/async.js   # «скільки витримає»
//   BASE_URL=... ADMIN_PASSWORD=... RATE=80 DURATION=6m k6 run loadtest/async.js  # стала частота запитів/с
import http from 'k6/http';
import { check, sleep } from 'k6';

const BASE_URL = (__ENV.BASE_URL || '').replace(/\/$/, '');
const VUS = parseInt(__ENV.VUS || '60', 10);

const RATE = parseInt(__ENV.RATE || '0', 10);

// RATE > 0: відкрита модель — k6 надсилає рівно RATE запитів/с незалежно від того, як швидко відповідає сервіс.
// Так видно, чи зростає латентність запису, поки черга накопичується.
const scenario = RATE > 0 ? {
  executor: 'ramping-arrival-rate',
  startRate: 0,
  timeUnit: '1s',
  preAllocatedVUs: 50,
  maxVUs: 300,
  stages: [
    { duration: '30s', target: RATE },
    { duration: __ENV.DURATION || '6m', target: RATE },
    { duration: '30s', target: 0 },
  ],
} : {
  executor: 'ramping-vus',
  startVUs: 0,
  stages: [
    { duration: '30s', target: VUS },
    { duration: __ENV.DURATION || '4m', target: VUS },
    { duration: '30s', target: 0 },
  ],
};

export const options = {
  scenarios: { async_writes: scenario },
  summaryTrendStats: ['avg', 'med', 'p(95)', 'p(99)', 'max'],
};

export function setup() {
  const res = http.post(`${BASE_URL}/auth/login`,
    JSON.stringify({ username: 'admin', password: __ENV.ADMIN_PASSWORD }),
    { headers: { 'Content-Type': 'application/json' } });
  return { token: res.json('access_token') };
}

export default function (data) {
  const res = http.post(`${BASE_URL}/children/async`,
    JSON.stringify({ first_name: `Async${__VU}`, last_name: `Q${__ITER}`, birth_date: '2022-01-01' }),
    { headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${data.token}` },
      tags: { name: 'POST /children/async' } });
  check(res, { '202 Accepted': (r) => r.status === 202 });
  if (__ITER % 20 === 0 && res.status === 202) {
    const st = http.get(`${BASE_URL}/operations/${res.json('op_id')}`, { tags: { name: 'GET /operations/{id}' } });
    check(st, { 'status known': (r) => r.status === 200 });
  }
  if (RATE === 0) sleep(0.05);
}
