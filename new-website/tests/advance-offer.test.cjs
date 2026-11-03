const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createHmac, randomUUID } = require('node:crypto');
const { NextRequest } = require('next/server');
const ts = require('typescript');
const root = path.resolve(__dirname, '..');
process.env.WEBSITE_API_KEY = 'isolated-advance-test-secret';
process.env.API_BASE_URL = 'http://isolated.invalid/api/v1';

function loader() {
  const cache = new Map();
  function load(file) {
    let absolute = path.resolve(root, file);
    if (!path.extname(absolute)) absolute += '.ts';
    if (absolute.endsWith('.json')) return JSON.parse(fs.readFileSync(absolute));
    if (cache.has(absolute)) return cache.get(absolute).exports;
    const module = { exports: {} };
    cache.set(absolute, module);
    const code = ts.transpileModule(fs.readFileSync(absolute, 'utf8'), {
      compilerOptions: { esModuleInterop: true, module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
    }).outputText;
    const resolve = name => name.startsWith('@/') ? load(name.slice(2))
      : name.startsWith('.') ? load(path.resolve(path.dirname(absolute), name)) : require(name);
    new Function('require', 'module', 'exports', code)(resolve, module, module.exports);
    return module.exports;
  }
  return load;
}

function historicalOffer(variant = 'treatment_500', issuedAt = Math.floor(Date.now() / 1000)) {
  const claim = { experiment: 'CC-ADVANCE-20261008', visitor_id: randomUUID(), variant };
  const payload = Buffer.from(JSON.stringify({ ...claim, issued_at: issuedAt })).toString('base64url');
  const signature = createHmac('sha256', process.env.WEBSITE_API_KEY)
    .update('carboncraft-advance-offer-v1:' + payload).digest('hex');
  return { ...claim, token: `${payload}.${signature}` };
}

function cart() {
  return {
    kind: 'catalog', tier: 'classic', method: 'self', service: 'diy', paymentOption: 'advance',
    product: { id: 'cc-n365', name: 'Test', price: 2999 },
    paymentDetails: { price: 2999, total: 2999, payNow: 1000, discount: 0 },
  };
}

test('the hero restores the pre-experiment main price and catalogue CTA', () => {
  const hero = fs.readFileSync(path.join(root, 'components/home/Hero.tsx'), 'utf8');
  assert.match(hero, /prefix="from"/);
  assert.match(hero, /formatINR\(PRICING.classic.self\)/);
  assert.match(hero, /formatINR\(PRICING.classic.anchor\)/);
  assert.match(hero, /\{COPY.ctaPremade\}/);
  assert.doesNotMatch(hero, /start with|useAdvanceOffer|offerDeposit|Balance before dispatch/);
});

test('FAQ and privacy copy no longer advertise randomized or 500 booking offers', () => {
  const faq = fs.readFileSync(path.join(root, 'components/market-pages/FaqPage.tsx'), 'utf8');
  const privacy = fs.readFileSync(path.join(root, 'components/market-pages/PrivacyPage.tsx'), 'utf8');
  assert.doesNotMatch(faq, /offers may book with ₹500/);
  assert.match(faq, /Classic catalogue orders book with a ₹1,000 advance/);
  assert.doesNotMatch(privacy, /We use a random browser cookie|different offer\./);
  assert.match(privacy, /no longer assign different booking offers/);
});

test('new visits never enroll; old cookies and injected offer headers are cleared', () => {
  const load = loader();
  const server = load('lib/advance-offer-server.ts');
  assert.equal(server.issueAdvanceOffer, undefined);
  assert.equal(server.requestAdvanceOffer, undefined);
  const { proxy } = load('proxy.ts');
  for (const pathname of ['/', '/designs', '/design/cc-n365', '/custom', '/ae']) {
    for (const offer of [null, historicalOffer(), historicalOffer('control_1000')]) {
      const headers = { 'x-cc-advance-offer': 'injected' };
      if (offer) headers.cookie = `cc_advance_offer_v1=${offer.token}`;
      const response = proxy(new NextRequest(`https://carboncraft.in${pathname}`, { headers }));
      assert.equal(response.headers.get('x-middleware-request-x-cc-advance-offer'), null);
      if (offer) assert.equal(response.cookies.get('cc_advance_offer_v1').value, '');
      else assert.equal(response.headers.get('set-cookie'), null);
    }
  }
});

test('new Classic bookings use 1000 plus optional pickup without changing totals', () => {
  const load = loader();
  const server = load('lib/advance-offer-server.ts');
  assert.equal(load('lib/advance-offer.ts').offerDeposit(null), 1000);
  const order = { ...cart(), advance_offer: historicalOffer(), paymentDetails: { ...cart().paymentDetails, payNow: 500 } };
  const standard = server.applyAdvanceOffer(order, null);
  assert.equal(standard.advance_offer, undefined);
  assert.equal(standard.paymentDetails.payNow, 1000);
  assert.equal(standard.paymentDetails.total, 2999);
  const pickup = server.applyAdvanceOffer({ ...order, method: 'full', service: 'full-service', needsPickup: true,
    paymentDetails: { price: 3499, total: 3899, payNow: 900 } }, null);
  assert.equal(pickup.paymentDetails.payNow, 1400);
  assert.equal(pickup.paymentDetails.total, 3899);
  for (const change of [{ kind: 'custom' }, { paymentOption: 'cod' }, { tier: 'tapnpay' }, { market: 'AE' }, { kind: 'balance' }]) {
    const unchanged = { ...cart(), ...change };
    assert.deepEqual(server.applyAdvanceOffer(unchanged, null), unchanged);
  }
});

test('historical signed quotes remain verifiable for in-flight payment completion', () => {
  const server = loader()('lib/advance-offer-server.ts');
  for (const variant of ['control_1000', 'treatment_500']) {
    const offer = historicalOffer(variant);
    assert.deepEqual(server.readAdvanceOffer(offer.token), offer);
    assert.equal(server.readAdvanceOffer(offer.token + 'x'), null);
  }
  const expired = historicalOffer('treatment_500', 1);
  assert.equal(server.readAdvanceOffer(expired.token), null);
  assert.deepEqual(server.readAdvanceOffer(expired.token, false), expired);
  assert.equal(server.readAdvanceOffer(historicalOffer('treatment_500', Math.floor(Date.now() / 1000) + 1000).token), null);
});

test('payment mint ignores old assignments; stale 500 requests fail before provider calls', async () => {
  const mint = loader()('app/api/razorpay/order/route.ts');
  const calls = [];
  const previousFetch = global.fetch;
  global.fetch = async (url, options) => {
    calls.push(JSON.parse(options.body));
    return { ok: true, json: async () => ({ success: true, razorpay_order_id: 'order_fixture',
      razorpay_key_id: 'rzp_test', amount: 100000, currency: 'INR' }) };
  };
  try {
    for (const [index, offer] of [null, historicalOffer(), historicalOffer('control_1000')].entries()) {
      const order = { ...cart(), ...(offer ? { advance_offer: offer } : {}) };
      const response = await mint.POST(new Request('http://localhost/api/razorpay/order', {
        method: 'POST', headers: { 'Content-Type': 'application/json', 'x-real-ip': `192.0.2.${index + 1}`,
          ...(offer ? { cookie: `cc_advance_offer_v1=${offer.token}` } : {}) },
        body: JSON.stringify({ amount: 100000, order }),
      }));
      assert.equal(response.status, 200);
      assert.equal((await response.json()).advance_offer, undefined);
      assert.equal(calls[index].order.paymentDetails.payNow, 1000);
      assert.equal(calls[index].order.advance_offer, undefined);
    }
    const count = calls.length;
    for (const productId of ['cc-n365', 'monopoly']) {
      const order = { ...cart(), product: { ...cart().product, id: productId }, advance_offer: historicalOffer(),
        paymentDetails: { ...cart().paymentDetails, payNow: 500 } };
      const response = await mint.POST(new Request('http://localhost/api/razorpay/order', {
        method: 'POST', headers: { 'Content-Type': 'application/json', 'x-real-ip': '192.0.2.91' },
        body: JSON.stringify({ amount: 50000, order }),
      }));
      assert.equal(response.status, 400);
    }
    assert.equal(calls.length, count);
  } finally { global.fetch = previousFetch; }
});

test('already-issued payments finalize with their historical 500 quote', async () => {
  const finalize = loader()('app/api/orders/create/route.ts');
  const offer = historicalOffer('treatment_500', 1);
  let sent;
  const previousFetch = global.fetch;
  global.fetch = async (url, options) => {
    sent = JSON.parse(options.body);
    return { ok: true, status: 200, json: async () => ({ success: true, payment_verified: true, verified_amount: 500 }) };
  };
  try {
    const response = await finalize.POST(new Request('http://localhost/api/orders/create', {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'x-real-ip': '192.0.2.92' },
      body: JSON.stringify({ ...cart(), advance_offer: offer, paymentDetails: { ...cart().paymentDetails, payNow: 500 },
        razorpayPaymentId: 'pay_fixture', razorpayOrderId: 'order_fixture', razorpaySignature: 'fixture' }),
    }));
    assert.equal(response.status, 200);
    assert.equal(sent.advance_offer.token, offer.token);
    assert.equal(sent.paymentDetails.payNow, 500);
  } finally { global.fetch = previousFetch; }
});

test('analytics strips experiment labels and drops obsolete exposure events', async () => {
  const analytics = loader()('app/api/track/route.ts');
  const calls = [];
  const previousFetch = global.fetch;
  global.fetch = async (url, options) => { calls.push(JSON.parse(options.body)); return { ok: true }; };
  try {
    const offer = historicalOffer();
    const event = { event: 'view_lp', session_id: 'fixture-session', meta: {
      advance_experiment: offer.experiment, advance_variant: 'forged', advance_visitor: offer.visitor_id, campaign: 'home',
    } };
    await analytics.POST(new Request('http://localhost/api/track', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ advance_offer: offer, events: [{ ...event, event: 'advance_offer_exposure' }, event] }),
    }));
    assert.equal(calls.length, 1);
    assert.deepEqual(calls[0].events, [{ ...event, meta: { campaign: 'home' } }]);
    assert.ok(!JSON.stringify(calls).includes(offer.token));
    await analytics.POST(new Request('http://localhost/api/track', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ events: [{ ...event, event: 'advance_offer_exposure' }] }),
    }));
    assert.equal(calls.length, 1);
  } finally { global.fetch = previousFetch; }
});
