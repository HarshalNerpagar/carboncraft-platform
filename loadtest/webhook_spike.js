// Webhook throughput / spike test (Gate G2). ISOLATED TARGET ONLY (injects data).
// Fires signed Instagram webhooks at a ramping arrival rate shaped like a viral spike,
// and asserts the backend keeps returning 200 fast (work should be enqueued, not run
// inline on the request path once Phase 6b is in).
import http from 'k6/http';
import { check } from 'k6';
import { Trend, Rate } from 'k6/metrics';
import { igMessageBody, sign, uniqueId } from './lib/sign.js';

const BASE_URL = __ENV.BASE_URL || 'http://localhost:8001';
const IG_APP_SECRET = __ENV.IG_APP_SECRET;
const IG_ACCOUNT_ID = __ENV.IG_ACCOUNT_ID;
const RATE = parseInt(__ENV.RATE || '50', 10);     // peak webhooks/sec
const DURATION = __ENV.DURATION || '3m';

const webhookLatency = new Trend('webhook_latency_ms', true);
const non200 = new Rate('webhook_non_200');

export const options = {
  scenarios: {
    spike: {
      executor: 'ramping-arrival-rate',
      startRate: 5,
      timeUnit: '1s',
      preAllocatedVUs: 50,
      maxVUs: 300,
      stages: [
        { target: Math.ceil(RATE / 4), duration: '30s' },
        { target: RATE, duration: '60s' },          // ramp to peak
        { target: RATE, duration: DURATION },        // hold the spike
        { target: 5, duration: '30s' },
      ],
    },
  },
  thresholds: {
    webhook_latency_ms: ['p(95)<150', 'p(99)<400'],  // flat + fast = decoupled
    webhook_non_200: ['rate<0.001'],
  },
};

export default function () {
  if (!IG_APP_SECRET || !IG_ACCOUNT_ID) {
    throw new Error('Set IG_APP_SECRET and IG_ACCOUNT_ID (isolated test channel)');
  }
  const mid = uniqueId('lt', __VU, __ITER, 0);
  const igsid = `lt_sender_${__VU}`;            // stable per-VU "customer"
  const body = igMessageBody(IG_ACCOUNT_ID, igsid, 'load test message', mid);
  const res = http.post(`${BASE_URL}/webhooks/instagram`, body, {
    headers: {
      'Content-Type': 'application/json',
      'X-Hub-Signature-256': sign(body, IG_APP_SECRET),
    },
  });
  webhookLatency.add(res.timings.duration);
  non200.add(res.status !== 200);
  check(res, { 'webhook 200': (r) => r.status === 200 });
}
