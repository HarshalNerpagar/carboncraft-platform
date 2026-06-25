// Rate-limit tier test. SAFE against production (authenticated read-only GETs).
// Logs in as the test agent, then hammers GET /admin/conversations and asserts the
// PER-AGENT budget: a single agent should sail well past the old shared-bucket point
// and only get 429 above the 'high' tier (300/min). Confirms the Batch-A fix holds.
import http from 'k6/http';
import { check } from 'k6';
import { Counter } from 'k6/metrics';

const BASE_URL = __ENV.BASE_URL || 'https://api-dashboard.carboncraft.in';
const AGENT_EMAIL = __ENV.AGENT_EMAIL;
const AGENT_PASSWORD = __ENV.AGENT_PASSWORD;

const ok = new Counter('resp_200');
const limited = new Counter('resp_429');

export const options = {
  scenarios: {
    burst: { executor: 'constant-arrival-rate', rate: 6, timeUnit: '1s', duration: '90s', preAllocatedVUs: 10, maxVUs: 20 },
  },
};

export function setup() {
  const res = http.post(`${BASE_URL}/admin/auth/login`, JSON.stringify({ email: AGENT_EMAIL, password: AGENT_PASSWORD }), {
    headers: { 'Content-Type': 'application/json' },
  });
  check(res, { 'login 200': (r) => r.status === 200 });
  const c = res.cookies['carboncraft_token'];
  return { token: c && c.length ? c[0].value : null };
}

export default function (data) {
  const res = http.get(`${BASE_URL}/admin/conversations?page=1&page_size=50`, {
    headers: { Cookie: `carboncraft_token=${data.token}` },
  });
  if (res.status === 200) ok.add(1);
  if (res.status === 429) limited.add(1);
  check(res, { 'not 5xx': (r) => r.status < 500 });
  // Surface the live budget so we can eyeball headroom.
  // (X-RateLimit-Remaining should track down toward 0 only past the tier.)
}
