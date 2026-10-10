#!/usr/bin/env node
// Compare the actual MetalExpress artifact with its immutable production baseline.
// Every API call is a synthetic fixture; external scripts, analytics and writes are blocked.
const assert = require('node:assert/strict');
const { chromium } = require('./node_modules/playwright');
const TOKEN = '11111111-2222-4333-8444-555555555555.' + 'a'.repeat(64);
const COMPILED_MARKERS = ['MetalExpress', 'needsPickup', 'paymentDetails', 'razorpayPaymentId'];
const EVENT_MARKERS = ['fbq', 'gtag', 'Purchase', 'InitiateCheckout', 'page_view', 'first_paid_event_id', 'acquisition', 'journey_context'];

function trackingEvidence(html, scripts, runtime, attempts) {
  const source = html + '\n' + scripts.join('\n');
  return {
    ga_ids: [...new Set(source.match(/G-[A-Z0-9]{6,}/g) || [])].sort(),
    pixel_ids: [...new Set([...source.matchAll(/fbq\(["']init["']\s*,\s*["'](\d{8,})["']/g)].map(match => match[1]))].sort(),
    event_hooks: Object.fromEntries(EVENT_MARKERS.map(marker => [marker, scripts.some(text => text.includes(marker))])),
    compiled_checkout: Object.fromEntries(COMPILED_MARKERS.map(marker => [marker, scripts.some(text => text.includes(marker))])),
    runtime, sdk_attempts: [...new Set(attempts)].sort(),
  };
}
function compareTracking(baseline, candidate) {
  const errors = [];
  for (const key of ['ga_ids', 'pixel_ids', 'event_hooks', 'runtime', 'sdk_attempts']) {
    if (JSON.stringify(baseline[key]) !== JSON.stringify(candidate[key])) errors.push('baseline_tracking_changed:' + key);
  }
  for (const marker of COMPILED_MARKERS) {
    if (!baseline.compiled_checkout[marker] || !candidate.compiled_checkout[marker]) errors.push('compiled_checkout_marker_missing:' + marker);
  }
  return errors;
}
function policy(origin, request) {
  const url = new URL(request.url());
  if (url.origin !== origin) return 'abort';
  if (url.pathname.startsWith('/api/')) return 'mock';
  if (request.method() !== 'GET') return 'abort';
  // Email obfuscation rewrites server-rendered contact text. Its decoder must
  // restore that text before React hydrates; it is not an analytics SDK.
  const hydrationLoader = /^\/cdn-cgi\/scripts\/[^/]+\/cloudflare-static\/(?:rocket-loader|email-decode)\.min\.js$/.test(url.pathname);
  if (request.resourceType() === 'script' && !url.pathname.startsWith('/_next/') && !hydrationLoader) return 'abort';
  return 'continue';
}
async function runtimeTracking(page) {
  return page.evaluate(() => ({
    fbq: typeof window.fbq, gtag: typeof window.gtag,
    pixel_init: Array.from(window.fbq?.queue || []).filter(event => event[0] === 'init').map(event => String(event[1])).sort(),
    pixel_events: Array.from(window.fbq?.queue || []).filter(event => event[0] === 'track' || event[0] === 'trackCustom').map(event => String(event[1])),
    google_config: Array.from(window.dataLayer || []).filter(event => event[0] === 'config').map(event => String(event[1])).sort(),
    google_events: Array.from(window.dataLayer || []).filter(event => event[0] === 'event').map(event => String(event[1])),
  }));
}
async function checkoutCase(browser, base, fixture, candidate) {
  const origin = new URL(base).origin;
  const context = await browser.newContext({ viewport: { width: fixture.width, height: 900 }, serviceWorkers: 'block' });
  const page = await context.newPage(); page.setDefaultTimeout(15000);
  const errors = [], scripts = [], scriptReads = [], attempts = [], calls = [];
  let stage = 'document';
  page.on('pageerror', error => errors.push((error.name + ': ' + error.message).replace(/https?:\/\/[^\s]+/g, '[url]').slice(0, 160)));
  page.on('response', response => {
    if (response.request().resourceType() === 'script' && new URL(response.url()).pathname.startsWith('/_next/'))
      scriptReads.push(response.text().then(text => scripts.push(text)).catch(() => {}));
  });
  await context.routeWebSocket('**/*', socket => socket.close());
  await context.addInitScript(() => {
    window.Razorpay = class {
      constructor(options) { this.options = options; }
      open() { this.options.handler({ razorpay_payment_id: 'pay_me_release_fixture', razorpay_order_id: 'order_me_release_fixture', razorpay_signature: 'fixture' }); }
    };
  });
  await context.route('**/*', async route => {
    const request = route.request(), url = new URL(request.url());
    if (/facebook|googletag|google-analytics/.test(url.hostname)) attempts.push(url.hostname + url.pathname);
    const decision = policy(origin, request);
    if (decision === 'abort') return route.abort();
    if (decision === 'mock') {
      if (url.pathname === '/api/razorpay/order') {
        assert.equal(request.method(), 'POST'); const body = request.postDataJSON(); calls.push({ type: 'gateway', body });
        return route.fulfill({ json: { ok: true, orderId: 'order_me_release_fixture', keyId: 'rzp_test_fixture', amount: body.amount, currency: 'INR' } });
      }
      if (url.pathname === '/api/orders/create') {
        assert.equal(request.method(), 'POST'); const body = request.postDataJSON(); calls.push({ type: 'order', body });
        return route.fulfill({ json: { success: true, order_number: 'ME-RELEASE-FIXTURE', order_token: 'synthetic', card_link_token: 'synthetic-card', customer_email: 'synthetic@example.test', customer_phone: '9999999999' } });
      }
      if (url.pathname === '/api/orders/complete-details') {
        calls.push({ type: 'details', body: request.postDataJSON() });
        return route.fulfill({ json: { success: true, ...(candidate && fixture.pickup ? { pickup_token: TOKEN } : {}) } });
      }
      if (url.pathname.startsWith('/api/pickups/')) {
        assert.equal(request.method(), 'GET', 'release checker must not submit a pickup');
        return route.fulfill({ json: { state: 'awaiting_confirmation', can_confirm: true, order_number: 'ME-RELEASE-FIXTURE', address: null } });
      }
      return route.fulfill({ json: { success: false } });
    }
    return route.continue();
  });
  try {
    const home = await page.goto(origin + '/?design=amex-platinum', { waitUntil: 'domcontentloaded' }); assert.equal(home.status(), 200);
    const homeHtml = await page.content();
    stage = 'transfer_selection';
    await page.getByRole('button', { name: fixture.method === 'full' ? /Transfer by MetalExpress/ : /Self transfer/ }).first().click();
    await page.getByRole('button', { name: /Confirm your order/ }).first().click(); await page.waitForURL('**/checkout?**');
    stage = 'checkout_options';
    if (fixture.pickup) await page.getByRole('button', { name: /Arrange doorstep pickup/ }).click();
    if (fixture.cod) await page.getByRole('button', { name: /Cash on delivery/ }).click();
    const advance = 1000 + (fixture.pickup ? 400 : 0);
    stage = 'mock_payment';
    await page.getByRole('button', { name: `Pay ₹${advance.toLocaleString('en-IN')}`, exact: true }).click();
    await page.getByLabel('Full name', { exact: true }).waitFor();
    stage = 'checkout_payload';
    assert.equal(calls.length, 2); assert.equal(calls[0].body.amount, advance * 100);
    const order = calls[1].body;
    assert.equal(order.needsPickup, fixture.pickup);
    assert.equal(calls[0].body.order.needsPickup, fixture.pickup);
    assert.equal(order.service, fixture.method === 'full' ? 'full-service' : 'diy');
    assert.equal(order.paymentDetails.payNow, advance);
    assert.equal(order.paymentOption, fixture.cod ? 'cod' : 'installment');
    assert.equal(order.paymentDetails.price, fixture.method === 'full' ? 3499 : 2999);
    // Original MetalExpress checkout rounds its COD card price to whole rupees.
    const expectedTotal = (fixture.cod ? Math.round(order.paymentDetails.price * 1.2) : order.paymentDetails.price) + (fixture.pickup ? 400 : 0);
    assert.equal(order.paymentDetails.total, expectedTotal);
    await Promise.all(scriptReads); const tracking = trackingEvidence(homeHtml + await page.content(), scripts, await runtimeTracking(page), attempts);
    if (candidate && fixture.pickup) {
      stage = 'complete_details';
      const fields = { 'Full name': 'Synthetic recipient', Email: 'synthetic@example.test', Phone: '9999999999', 'Address line 1': '10 Synthetic Street', City: 'Nashik', State: 'Maharashtra', 'PIN code': '422003', 'Name to engrave': 'SYNTHETIC' };
      for (const [name, value] of Object.entries(fields)) await page.getByLabel(name, { exact: true }).fill(value);
      await page.getByRole('button', { name: 'Save & finish' }).click();
      await page.getByRole('heading', { name: 'Arrange your card collection' }).waitFor();
      assert.equal(await page.getByText('CarbonCraft', { exact: true }).count(), 0);
      assert.equal(calls.filter(call => call.type === 'details').length, 1);
    }
    assert.deepEqual(errors, []);
    return { name: fixture.name, passed: true, checkout: { needs_pickup: order.needsPickup, advance, price: order.paymentDetails.price, total: order.paymentDetails.total, plan: order.paymentOption }, tracking };
  } catch (error) { return { name: fixture.name, passed: false, stage, errors: ['metalexpress_checkout_or_tracking_probe_failed', ...errors], diagnostic: String(error.message || error.name).replace(/https?:\/\/[^\s]+/g, '[url]').slice(0, 240) }; }
  finally { await context.close(); }
}
async function pickupCase(browser, base, width) {
  const origin = new URL(base).origin;
  const context = await browser.newContext({ viewport: { width, height: 900 }, serviceWorkers: 'block' });
  const page = await context.newPage(); page.setDefaultTimeout(15000);
  let writes = 0; const errors = [];
  page.on('pageerror', () => errors.push('browser_runtime_error'));
  await context.routeWebSocket('**/*', socket => socket.close());
  await context.route('**/*', route => {
    const request = route.request(), url = new URL(request.url());
    if (request.method() !== 'GET') { writes++; return route.abort(); }
    if (url.pathname.startsWith('/api/pickups/')) return route.fulfill({ json: { state: 'awaiting_confirmation', can_confirm: true, address: null } });
    if (url.pathname.startsWith('/api/shipping/pincode/')) return route.fulfill({ json: { success: true, city: 'Nashik', state: 'Maharashtra' } });
    return policy(origin, request) === 'continue' ? route.continue() : route.abort();
  });
  try {
    const response = await page.goto(origin + '/pickup/forward/' + TOKEN, { waitUntil: 'domcontentloaded' }); assert.equal(response.status(), 200);
    const headers = response.headers(); assert.equal(headers['referrer-policy'], 'no-referrer'); assert.match(headers['cache-control'], /private.*no-store/); assert.match(headers['x-robots-tag'], /noindex/);
    await page.getByRole('heading', { name: 'Arrange your card collection' }).waitFor(); assert.match(await page.title(), /MetalExpress/);
    await page.getByLabel('PIN code', { exact: true }).fill('422003'); await page.getByText('City and state verified from your PIN code').waitFor();
    assert.equal(await page.getByLabel('City', { exact: true }).inputValue(), 'Nashik'); assert.equal(await page.getByLabel('State', { exact: true }).inputValue(), 'Maharashtra');
    assert.equal(await page.getByLabel('City', { exact: true }).getAttribute('readonly'), ''); assert.equal(await page.getByLabel('State', { exact: true }).getAttribute('readonly'), '');
    assert.equal(await page.getByText('CarbonCraft', { exact: true }).count(), 0);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true); assert.equal(writes, 0); assert.deepEqual(errors, []);
    return { width, passed: true, privacy_headers: true, pin_readonly: true, real_writes: 0 };
  } catch (_) { return { width, passed: false, errors: ['metalexpress_pickup_probe_failed'] }; }
  finally { await context.close(); }
}
async function checkMetalexpress(candidateBase, baselineBase) {
  for (const base of [candidateBase, baselineBase]) {
    const url = new URL(base); assert.ok(['http:', 'https:'].includes(url.protocol) && !url.username && !url.password && !url.search && !url.hash && url.pathname === '/');
  }
  const browser = await chromium.launch({ headless: true, args: ['--no-sandbox'] });
  try {
    const fixtures = [{ name: 'mobile_self_advance', width: 390, method: 'self', pickup: false, cod: false }, { name: 'desktop_full_pickup', width: 1280, method: 'full', pickup: true, cod: false }, { name: 'mobile_full_pickup_cod', width: 390, method: 'full', pickup: true, cod: true }];
    const baseline = [], candidate = [], comparisons = [];
    for (const fixture of fixtures) {
      const before = await checkoutCase(browser, baselineBase, fixture, false), after = await checkoutCase(browser, candidateBase, fixture, true);
      baseline.push(before); candidate.push(after);
      const errors = before.passed && after.passed ? compareTracking(before.tracking, after.tracking) : ['checkout_probe_failed'];
      if (before.passed && after.passed && JSON.stringify(before.checkout) !== JSON.stringify(after.checkout)) errors.push('baseline_checkout_terms_changed');
      comparisons.push({ name: fixture.name, errors });
    }
    const pickups = [];
    for (const width of [390, 1280]) pickups.push(await pickupCase(browser, candidateBase, width));
    return { profile: 'metalexpress', observed_at: new Date().toISOString(), mode: 'synthetic_writes_and_external_analytics_blocked', meta_delivery_verified: false,
      tracking_policy: 'preserve_observed_immutable_baseline_no_new_tracker_ids', passed: comparisons.every(row => row.errors.length === 0) && pickups.every(row => row.passed), baseline, candidate, comparisons, pickups };
  } finally { await browser.close(); }
}
if (require.main === module) {
  const values = process.argv.slice(2), candidate = values[values.indexOf('--url') + 1], baseline = values[values.indexOf('--baseline-url') + 1];
  if (!values.includes('--url') || !values.includes('--baseline-url')) { console.error('Usage: check-metalexpress.cjs --url CANDIDATE --baseline-url IMMUTABLE_BASELINE'); process.exit(2); }
  checkMetalexpress(candidate, baseline).then(result => { console.log(JSON.stringify(result, null, 2)); process.exitCode = result.passed ? 0 : 1; }).catch(() => { console.error('MetalExpress release checker failed'); process.exitCode = 1; });
}
module.exports = { checkMetalexpress, checkoutCase, compareTracking, trackingEvidence, policy };
