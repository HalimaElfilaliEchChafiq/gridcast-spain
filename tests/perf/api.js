// Load test: 20 readers of stored forecasts and 2 planners who ask what-if questions.
import http from 'k6/http';
import { check, sleep } from 'k6';

const BASE = __ENV.BASE_URL || 'http://127.0.0.1:8410';
const JSON_HEADERS = { headers: { 'Content-Type': 'application/json' }, tags: { kind: 'scenario' } };

export const options = {
  scenarios: {
    readers: { executor: 'constant-vus', exec: 'read', vus: 20, duration: '60s' },
    planners: { executor: 'constant-vus', exec: 'ask', vus: 2, duration: '60s' },
  },
  thresholds: {
    'http_req_duration{kind:cached}': ['p(95)<200'],
    'http_req_duration{kind:scenario}': ['p(95)<1000'],
    checks: ['rate==1'],
  },
  summaryTrendStats: ['med', 'p(95)', 'p(99)', 'max'],
};

export function setup() {
  const overview = http.get(`${BASE}/api/overview`).json();
  return { day: overview.day, zones: overview.zones.map((zone) => zone.key) };
}

export function read({ zones }) {
  const zone = zones[Math.floor(Math.random() * zones.length)];
  for (const path of ['overview', `forecast/${zone}`, 'leaderboard', `backtest/${zone}`]) {
    const answer = http.get(`${BASE}/api/${path}`, { tags: { kind: 'cached', name: path.split('/')[0] } });
    check(answer, { 'status is 200': (r) => r.status === 200 });
  }
  sleep(1);
}

export function ask({ zones, day }) {
  const zone = zones[Math.floor(Math.random() * zones.length)];
  const body = JSON.stringify({ zone, day, temperature_change: Math.round(Math.random() * 10 - 5) });
  const answer = http.post(`${BASE}/api/scenario`, body, JSON_HEADERS);
  check(answer, { 'status is 200': (r) => r.status === 200 });
  sleep(1);
}
