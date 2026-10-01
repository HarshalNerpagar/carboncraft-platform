// Isolated observed-journey tests. No network, payment, customer or ad writes.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const ts = require('typescript');
const root = path.resolve(__dirname, '..');
function loader() {
  const modules = new Map();
  function load(file) {
    const abs = path.resolve(root, file);
    if (modules.has(abs)) return modules.get(abs).exports;
    const module = { exports: {} }; modules.set(abs, module);
    const code = ts.transpileModule(fs.readFileSync(abs, 'utf8'), {
      compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
    }).outputText;
    const localRequire = name => name.startsWith('.') ? load(path.resolve(path.dirname(abs), name + '.ts')) : require(name);
    new Function('require', 'module', 'exports', code)(localRequire, module, module.exports);
    return module.exports;
  }
  return load;
}
function storage() {
  const values = new Map();
  return { getItem: key => values.get(key) ?? null, setItem: (key, value) => values.set(key, String(value)), removeItem: key => values.delete(key) };
}
const blocked = () => ({ getItem() { throw Error('blocked'); }, setItem() { throw Error('blocked'); }, removeItem() { throw Error('blocked'); } });
const query = (creative = 'company-hv23', ad = '120250789948200429') => `?experiment=D02&arm=prospecting&utm_source=meta&utm_medium=paid_social&utm_campaign=cc-web-d02&utm_content=${creative}&campaign_id=120250620846170429&adset_id=120250789946810429&ad_id=${ad}`;
function browser(search = query()) {
  const blobs = [], pixels = [];
  global.window = { localStorage: storage(), sessionStorage: storage(), location: { search, pathname: '/designs' }, fbq: (...args) => pixels.push(args) };
  global.document = { referrer: '' };
  Object.defineProperty(global, 'navigator', { configurable: true, value: { sendBeacon: (_url, blob) => { blobs.push(blob); return true; } } });
  return { blobs, pixels };
}

test('two creative arrivals within one session append while original first-touch remains unchanged', () => {
  const load = loader(), a = load('lib/acquisition.ts'), j = load('lib/journey.ts'), s = storage(), now = Date.now();
  const original = a.captureAcquisition(s, query(), '/designs', now);
  const first = j.captureJourney(s, query(), '/designs', now);
  const later = j.captureJourney(s, query('scrooge-p27', '120250873488530429'), '/designs', now + 1000);
  assert.equal(later.session_id, first.session_id);
  assert.deepEqual(later.touches.map(t => t.utm_content), ['company-hv23', 'scrooge-p27']);
  assert.notEqual(later.touches[0].event_id, later.touches[1].event_id);
  assert.deepEqual(a.captureAcquisition(s, query('scrooge-p27'), '/designs', now + 1000), original);
});

test('rerender, refresh and internal tagged navigation deduplicate; direct browsing retains evidence', () => {
  const s = storage(), now = Date.now(), j = loader()('lib/journey.ts');
  const first = j.captureJourney(s, query(), '/designs', now);
  assert.deepEqual(j.captureJourney(s, query(), '/designs', now + 1).touches, first.touches);
  const reload = loader()('lib/journey.ts');
  assert.deepEqual(reload.captureJourney(s, query(), '/designs', now + 100).touches, first.touches);
  assert.equal(reload.captureJourney(s, query(), '/design/another-design', now + 200).touches.length, 1);
  assert.deepEqual(reload.captureJourney(s, '', '/checkout', now + 300).touches, first.touches);
  assert.equal(reload.captureJourney(s, query(), '/designs', now + 400).touches.length, 2);
});

test('thirty-minute idle boundary and clock rollback create isolated sessions without cross-session claims', () => {
  const j = loader()('lib/journey.ts'), now = Date.now(), s = storage();
  const first = j.captureJourney(s, query(), '/designs', now);
  const later = j.captureJourney(s, '', '/checkout', now + 30 * 60_000);
  assert.notEqual(later.session_id, first.session_id); assert.equal(later.touches.length, 0);
  const backwards = j.captureJourney(s, query(), '/designs', now - 100);
  assert.notEqual(backwards.session_id, later.session_id); assert.equal(backwards.touches.length, 1);
});

test('blocked storage never collapses visitors into no-storage or loses same-page continuity', () => {
  const j = loader()('lib/journey.ts'), now = Date.now(), one = blocked(), two = blocked();
  const first = j.captureJourney(one, query(), '/designs', now);
  const next = j.captureJourney(one, query('scrooge-p27'), '/designs', now + 10);
  const separate = j.captureJourney(two, query(), '/designs', now);
  assert.equal(first.collection_mode, 'memory'); assert.notEqual(first.session_id, 'no-storage');
  assert.equal(next.session_id, first.session_id); assert.equal(next.touches.length, 2);
  assert.notEqual(first.session_id, separate.session_id);
});

test('sessionStorage property failures retain a unique page-memory journey and first-party beacons', async () => {
  const { blobs } = browser(), load = loader();
  Object.defineProperty(window, 'sessionStorage', { get() { throw Error('blocked getter'); } });
  const first = load('lib/journey.ts').getJourneyContext();
  window.location.search = query('scrooge-p27');
  load('lib/analytics.ts').trackPageView();
  const payload = JSON.parse(await blobs[0].text()).events[0];
  assert.equal(payload.session_id, first.session_id);
  assert.equal(payload.journey_context.collection_mode, 'memory');
  assert.equal(payload.journey_context.touches.length, 2);
});

test('opener-created child tab isolates copied sessionStorage while refresh keeps the same observation', () => {
  browser(); const originalLoader = loader(), original = originalLoader('lib/journey.ts').getJourneyContext();
  const copied = storage();
  for (const key of ['cc_s', 'cc_utm', 'cc_journey_v1']) copied.setItem(key, window.sessionStorage.getItem(key));
  window = { ...window, sessionStorage: copied, opener: {}, performance: { getEntriesByType: () => [{ type: 'navigate' }] } };
  const child = loader()('lib/journey.ts').getJourneyContext();
  assert.notEqual(child.session_id, original.session_id);
  assert.notEqual(child.touches[0].event_id, original.touches[0].event_id);
  window.performance = { getEntriesByType: () => [{ type: 'reload' }] };
  const reload = loader()('lib/journey.ts').getJourneyContext();
  assert.equal(reload.session_id, child.session_id); assert.deepEqual(reload.touches, child.touches);
});

test('legacy opaque session and compatibility-only observation IDs meet backend UUID contract', () => {
  const a = loader()('lib/acquisition.ts'), now = Date.now(), s = storage();
  s.setItem('cc_s', JSON.stringify({ id: 'legacy-fallback', t: now }));
  const upgraded = a.analyticsSession(s, query(), now);
  assert.match(upgraded.id, /^[a-f0-9-]{36}$/i); assert.notEqual(upgraded.id, 'legacy-fallback');
  const oldCrypto = global.crypto;
  Object.defineProperty(global, 'crypto', { configurable: true, value: undefined });
  try {
    assert.match(a.newObservationId(), /^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/);
    Object.defineProperty(global, 'crypto', { configurable: true, value: { randomUUID() { throw Error('blocked'); }, getRandomValues() { throw Error('blocked'); } } });
    assert.match(a.newObservationId(), /^[a-f0-9-]{36}$/);
  }
  finally { Object.defineProperty(global, 'crypto', { configurable: true, value: oldCrypto }); }
});

test('history cap keeps original and latest observations and exposes truncation', () => {
  const j = loader()('lib/journey.ts'), s = storage(), now = Date.now(); let last;
  for (let i = 0; i < 45; i++) last = j.captureJourney(s, query(`candidate-${i}`), '/designs', now + i);
  assert.equal(last.touches.length, 40); assert.equal(last.truncated, true);
  assert.equal(last.touches[0].utm_content, 'candidate-0'); assert.equal(last.touches.at(-1).utm_content, 'candidate-44');
});

test('unknown creative identity is retained as observation; query tokens, phone and private routes are excluded', () => {
  const j = loader()('lib/journey.ts'), s = storage(), now = Date.now();
  const record = j.captureJourney(s, '?ad_id=123456789&utm_source=meta&utm_content=unknown-creative&email=private@example.invalid&fbclid=private-token&phone=919999999999', '/designs', now);
  assert.equal(record.touches[0].ad_id, '123456789'); assert.equal(record.touches[0].utm_content, 'unknown-creative');
  assert.ok(!JSON.stringify(record).includes('private')); assert.ok(!JSON.stringify(record).includes('919999'));
  assert.equal(j.captureJourney(s, query('new'), '/checkout/details/secret-token', now + 10).touches.length, 1);
  assert.equal(j.captureJourney(s, query('newer'), '/track/secret-token', now + 20).touches.length, 1);
});

test('normalization bounds payloads, timestamps and IDs and preserves first observation on replay conflicts', () => {
  const j = loader()('lib/journey.ts'), now = Date.now();
  const value = j.captureJourney(storage(), query(), '/designs', now), touch = value.touches[0];
  const clean = j.normalizeJourneyContext({ ...value, email: 'private@example.invalid', touches: [touch, { ...touch, ad_id: '999999999' }, { ...touch, event_id: 'future-id-123', occurred_at: new Date(now + 90_000).toISOString() }] }, now);
  assert.equal(clean.touches.length, 1); assert.equal(clean.touches[0].ad_id, touch.ad_id); assert.equal(clean.email, undefined);
  assert.equal(j.normalizeJourneyContext({ ...value, touches: Array(41).fill(touch) }, now), undefined);
  assert.equal(j.normalizeJourneyContext({ ...value, session_id: 'no-storage' }, now), undefined);
  assert.equal(j.normalizeJourneyContext({ ...value, touches: [{ ...touch, session_id: 'someone-else' }] }, now).touches.length, 0);
  assert.equal(j.normalizeJourneyContext({ ...value, touches: [{ ...touch, occurred_at: new Date(now).toISOString().replace('Z', '') }] }, now).touches.length, 0);
  assert.equal(j.normalizeJourneyContext({ ...value, touches: [{ ...touch, occurred_at: new Date(now - 8 * 86400_000).toISOString() }] }, now).touches.length, 0);
});

test('prior first-touch survives across days without pretending the new session observed its browsing', () => {
  const load = loader(), a = load('lib/acquisition.ts'), j = load('lib/journey.ts'), s = storage(), now = Date.now();
  const original = a.captureAcquisition(s, query(), '/designs', now);
  j.captureJourney(s, query(), '/designs', now);
  const direct = j.captureJourney(s, '', '/designs', now + 86400_000);
  assert.equal(direct.touches.length, 0);
  assert.deepEqual(a.captureAcquisition(s, '', '/designs', now + 86400_000), original);
});

test('catalogue, custom and UAE checkout freeze the same evidence before gateway redirect', async () => {
  for (const [kind, market, currency, path] of [['catalog', 'IN', 'INR', '/designs'], ['custom', 'IN', 'INR', '/custom'], ['catalog', 'AE', 'AED', '/ae/designs']]) {
    browser(); window.location.pathname = path;
    const load = loader(), calls = [], paymentId = 'cc-first-paid-12345678-1234-1234-1234-123456789abc';
    load('lib/journey.ts').getJourneyContext();
    window.location.search = query('scrooge-p27', '120250873488530429');
    global.fetch = async (url, init) => {
      calls.push({ url, body: JSON.parse(init.body) });
      return { ok: true, json: async () => calls.length === 1 ? { ok: true, orderId: 'order_test', keyId: 'test', amount: 100000, currency } :
        { success: true, payment_verified: true, verified_amount: 1000, verified_currency: currency, first_paid_event_id: paymentId, order_number: 'CC-TEST' } };
    };
    window.Razorpay = class { constructor(options) { this.options = options; } open() {
      window.location.search = query('later-after-checkout'); load('lib/journey.ts').getJourneyContext();
      void this.options.handler({ razorpay_payment_id: 'pay_test', razorpay_order_id: 'order_test', razorpay_signature: 'test' });
    } };
    const result = await load('lib/checkout/razorpay.ts').startCheckout({ amount: 100000, description: 'Test', order: { kind, market, currency } });
    assert.equal(result.status, 'success');
    const stash = calls[0].body.order.journey_context, callback = calls[1].body.journey_context;
    assert.deepEqual(stash, callback); assert.ok(stash.checkout_key);
    assert.deepEqual(stash.touches.map(t => t.utm_content), ['company-hv23', 'scrooge-p27']);
    assert.equal(stash.touches[0].landing_path, path);
  }
});

test('optional malformed journey cannot prevent valid checkout; proxies strip unknown identity claims', () => {
  const load = loader(), j = load('lib/journey.ts'), v = load('lib/checkout/validation.ts');
  const journey = j.captureJourney(storage(), query(), '/designs');
  const order = { service: 'diy', paymentOption: 'advance', tier: 'classic', method: 'self', product: { name: 'Card', price: 2999 }, paymentDetails: { price: 2999, total: 2999, payNow: 1000 }, journey_context: { ...journey, customer_id: 'forged-person' } };
  const stash = v.validateCreateRazorpayOrder({ amount: 100000, order });
  assert.equal(stash.ok, true); assert.equal(stash.data.order.journey_context.customer_id, undefined);
  const final = v.validateOrderCreate({ ...order, razorpayPaymentId: 'pay_test', razorpayOrderId: 'order_test', razorpaySignature: 'test', journey_context: { schema_version: 999 } });
  assert.equal(final.ok, true); assert.equal(final.data.journey_context, undefined);
});

test('beacon payment retry identity is stable and observed journey IDs are not sent to Meta', async () => {
  const { blobs, pixels } = browser(), load = loader(), a = load('lib/analytics.ts');
  load('lib/meta-pixel.ts').flushMetaEvents();
  const event = { name: 'payment_success', plan: 'deposit', value: 1000, paymentVerified: true, eventId: 'cc-first-paid-12345678-1234-1234-1234-123456789abc' };
  a.track(event); a.track(event);
  const first = JSON.parse(await blobs[0].text()).events[0], second = JSON.parse(await blobs[1].text()).events[0];
  assert.equal(first.event_id, second.event_id); assert.ok(first.occurred_at);
  assert.equal(first.journey_context.touches[0].event_id, second.journey_context.touches[0].event_id);
  assert.ok(!JSON.stringify(pixels).includes(first.journey_context.session_id));
  assert.ok(!JSON.stringify(pixels).includes(first.journey_context.touches[0].event_id));
});
