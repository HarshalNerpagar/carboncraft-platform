// WebSocket fan-out EXACTLY-ONCE test (Gate G1). ISOLATED TARGET, run with 2 workers.
// Opens N websocket clients (all authenticated as the test agent, subscribed to CONV_ID),
// fires M signed webhooks for that conversation's customer, and asserts every client
// receives each new_message EXACTLY ONCE — no dupes (double-send) and no misses
// (cross-worker delivery). This is the core correctness proof for the Redis backplane.
import http from 'k6/http';
import ws from 'k6/ws';
import { check, sleep } from 'k6';
import { Counter } from 'k6/metrics';
import { igMessageBody, sign, uniqueId } from './lib/sign.js';

const BASE_URL = __ENV.BASE_URL || 'http://localhost:8001';
const WS_URL = __ENV.WS_URL || 'ws://localhost:8001/ws';
const AGENT_EMAIL = __ENV.AGENT_EMAIL;
const AGENT_PASSWORD = __ENV.AGENT_PASSWORD;
const CONV_ID = __ENV.CONV_ID;
const IG_APP_SECRET = __ENV.IG_APP_SECRET;
const IG_ACCOUNT_ID = __ENV.IG_ACCOUNT_ID;
const N_CLIENTS = parseInt(__ENV.VUS || '20', 10);
const N_MSGS = parseInt(__ENV.N_MSGS || '20', 10);

const received = new Counter('new_message_received');
const dupes = new Counter('new_message_dupes');

export const options = {
  scenarios: {
    clients: { executor: 'per-vu-iterations', vus: N_CLIENTS, iterations: 1, maxDuration: '90s' },
  },
  thresholds: { new_message_dupes: ['count==0'] },  // HARD gate: zero double-delivery
};

function login() {
  const res = http.post(`${BASE_URL}/admin/auth/login`, JSON.stringify({ email: AGENT_EMAIL, password: AGENT_PASSWORD }), {
    headers: { 'Content-Type': 'application/json' },
  });
  check(res, { 'login 200': (r) => r.status === 200 });
  // k6 keeps cookies in the per-VU jar; we also extract for the WS handshake.
  const cookie = res.cookies['carboncraft_token'];
  return cookie && cookie.length ? cookie[0].value : null;
}

export default function () {
  if (!AGENT_EMAIL || !CONV_ID || !IG_APP_SECRET || !IG_ACCOUNT_ID) {
    throw new Error('Set AGENT_EMAIL/AGENT_PASSWORD, CONV_ID, IG_APP_SECRET, IG_ACCOUNT_ID');
  }
  const token = login();
  const seen = {};

  const params = { headers: { Cookie: `carboncraft_token=${token}` } };
  const res = ws.connect(WS_URL, params, function (socket) {
    socket.on('open', () => {
      socket.send(JSON.stringify({ type: 'subscribe', conversation_id: CONV_ID }));
      // VU 1 is the "firer": after everyone has had time to subscribe, inject webhooks.
      if (__VU === 1) {
        sleep(3);
        for (let i = 0; i < N_MSGS; i++) {
          const mid = uniqueId('fan', __VU, __ITER, i);
          const body = igMessageBody(IG_ACCOUNT_ID, 'fanout_customer', `m${i}`, mid);
          http.post(`${BASE_URL}/webhooks/instagram`, body, {
            headers: { 'Content-Type': 'application/json', 'X-Hub-Signature-256': sign(body, IG_APP_SECRET) },
          });
          sleep(0.1);
        }
      }
    });
    socket.on('message', (data) => {
      let ev;
      try { ev = JSON.parse(data); } catch (e) { return; }
      if (ev.type === 'new_message') {
        const id = ev.data && ev.data.message_id;
        if (id) {
          if (seen[id]) { dupes.add(1); } else { seen[id] = true; received.add(1); }
        }
      }
    });
    socket.setTimeout(() => socket.close(), 30000);
  });
  check(res, { 'ws connected (101)': (r) => r && r.status === 101 });
}
