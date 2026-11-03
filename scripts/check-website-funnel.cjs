#!/usr/bin/env node
/** Built-artifact checkout smoke test. Never creates a real payment or sends analytics.
 * Install pinned dependencies in scripts/website-release before use.
 * node scripts/check-website-funnel.cjs --url https://carboncraft.in
 * All API calls are local fixtures; other mutations and all external requests are blocked.
 */
const assert = require('node:assert/strict');
const { chromium } = require('./website-release/node_modules/playwright');
const EXPECTED_PIXEL = '957103396186636';
const EVENT_ID = 'cc-first-paid-12345678-1234-1234-1234-123456789abc';
const BASE_CASES = [
  { name: 'portrait_mobile_verified', creative: 'portrait-p05', width: 390, verified: true },
  { name: 'monopoly_desktop_verified', creative: 'monopoly-p05', width: 1280, verified: true },
  { name: 'mobile_unverified_callback', creative: 'unregistered-release-fixture', width: 390, verified: false },
];
const CASES = BASE_CASES.flatMap(fixture => ["fresh", "control_1000", "treatment_500"].map(cookieState => ({
  ...fixture, cookieState, advance: 1000, name: fixture.name + "_" + cookieState,
})));

function validateBase(base) {
  const url = new URL(base);
  if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password || url.search || url.hash || url.pathname !== '/') throw new Error('invalid_base_url');
  return url.origin;
}
function requestPolicy(origin, method, rawUrl, resourceType) {
  const url = new URL(rawUrl);
  if (url.origin !== origin) return 'abort';
  if (url.pathname === '/api/razorpay/order' && method === 'POST') return 'mock_gateway';
  if (url.pathname === '/api/orders/create' && method === 'POST') return 'mock_finalize';
  if (url.pathname === '/api' || url.pathname.startsWith('/api/')) return 'mock_api';
  if (!['GET', 'HEAD'].includes(method)) return 'abort';
  // Hosting may proxy analytics scripts to this origin. Only app chunks and the
  // current Cloudflare bootstrap loader may execute; analytics proxies stay blocked.
  if (resourceType === 'script' && !url.pathname.startsWith('/_next/') && !/^\/cdn-cgi\/scripts\/[^/]+\/cloudflare-static\/rocket-loader\.min\.js$/.test(url.pathname)) return 'abort';
  return 'continue';
}
async function checkFunnel(base, { pixelId = EXPECTED_PIXEL } = {}) {
  const origin = validateBase(base);
  if (pixelId !== EXPECTED_PIXEL) throw new Error('unexpected_carboncraft_pixel');
  const browser = await chromium.launch({ headless: true, args: ['--no-sandbox'] });
  const results = [];
  try {
    for (const fixture of CASES) {
      const context = await browser.newContext({ viewport: { width: fixture.width, height: 844 }, serviceWorkers: 'block' });
      const calls = [], errors = [];
      let stage = 'bootstrap', blockedRequests = 0, mockedRequests = 0;
      try {
        await context.routeWebSocket('**/*', ws => ws.close());
        await context.addInitScript(() => {
          window.Razorpay = class {
            constructor(options) { this.options = options; }
            open() { this.options.handler({ razorpay_payment_id: 'pay_release_fixture', razorpay_order_id: 'order_release_fixture', razorpay_signature: 'fixture' }); }
          };
        });
        await context.route('**/*', async route => {
          const req = route.request();
          const policy = requestPolicy(origin, req.method(), req.url(), req.resourceType());
          if (policy === 'abort') { blockedRequests++; return route.abort(); }
          if (policy === 'mock_gateway') {
            const body = req.postDataJSON(); calls.push({ type: 'gateway', body }); mockedRequests++;
            return route.fulfill({ json: { ok: true, orderId: 'order_release_fixture', keyId: 'rzp_test_fixture', amount: body.amount, currency: 'INR' } });
          }
          if (policy === 'mock_finalize') {
            const body = req.postDataJSON(); calls.push({ type: 'finalize', body }); mockedRequests++;
            return route.fulfill({ json: { success: true, payment_verified: fixture.verified, verified_amount: body.paymentDetails.payNow, verified_currency: 'INR', first_paid_event_id: EVENT_ID } });
          }
          if (policy === 'mock_api') { mockedRequests++; return route.fulfill({ json: { success: true } }); }
          return route.continue();
        });
        const page = await context.newPage();
        page.setDefaultTimeout(15000);
        page.on('pageerror', () => errors.push('browser_runtime_error'));
        const query = new URLSearchParams({ campaign: 'cc-web-d02', arm: 'prospecting', utm_source: 'meta', utm_medium: 'paid_social', utm_campaign: 'cc-web-d02', utm_content: fixture.creative, campaign_id: '120250620846170429', adset_id: '120000000000002', ad_id: '120000000000003' });
        stage = 'standard_advance';
        if (fixture.cookieState !== 'fresh') {
          await context.addCookies([{ name: 'cc_advance_offer_v1', value: `retired_${fixture.cookieState}`, url: origin }]);
        }
        await page.goto(origin, { waitUntil: 'domcontentloaded' });
        assert.equal(await page.locator('[data-advance-variant]').getAttribute('data-advance-variant'), 'legacy');
        assert.equal((await context.cookies()).some(cookie => cookie.name === 'cc_advance_offer_v1'), false);
        const hero = await page.locator('#hero').innerText();
        assert.match(hero, /₹2,999/);
        assert.match(hero, /₹5,999/);
        assert.doesNotMatch(hero, /start with|Classic cards from/i);
        assert.ok(await page.locator('#hero').getByRole('link', { name: 'Pre-made designs', exact: true }).isVisible());
        stage = 'catalogue_pixel';
        const response = await page.goto(`${origin}/designs?${query}`, { waitUntil: 'domcontentloaded' });
        assert.equal(response.status(), 200);
        await page.waitForFunction(() => !!localStorage.getItem('cc_acquisition_v1') && typeof window.fbq === 'function' && window.fbq.queue.some(x => x[1] === 'PageView'));
        const initial = await page.evaluate(() => window.fbq.queue.map(x => Array.from(x)));
        assert.equal(initial.filter(x => x[1] === 'PageView').length, 1);
        assert.deepEqual(initial.filter(x => x[0] === 'init').map(x => x[1]), [pixelId]);
        stage = 'whatsapp_attribution';
        const wa = page.locator('a[href^="https://wa.me/918999010753"]').first();
        await wa.dispatchEvent('pointerdown');
        const prefill = new URL(await wa.getAttribute('href')).searchParams.get('text');
        const marker = fixture.verified ? `[ad:web-d02-prospecting-${fixture.creative}]` : '[ad:web-d02-prospecting]';
        assert.ok(prefill.endsWith(marker));
        await wa.dispatchEvent('pointerdown');
        assert.equal(new URL(await wa.getAttribute('href')).searchParams.get('text'), prefill);
        stage = 'product_navigation';
        await page.locator('a[href^="/design/"]').first().click();
        await page.waitForURL('**/design/**');
        await page.waitForFunction(() => window.fbq?.queue.some(x => x[1] === 'PageView' && x[2]?.page_path.startsWith('/design/')));
        stage = 'checkout_navigation';
        await page.getByRole('link', { name: /(?:Book this design with|Reserve this design for)/ }).click();
        await page.waitForURL('**/checkout?**');
        await page.waitForFunction(() => window.fbq?.queue.some(x => x[1] === 'PageView' && x[2]?.page_path === '/checkout'));
        assert.equal(await page.locator('input[type="tel"],input[type="email"]').count(), 0);
        stage = 'mocked_payment';
        // A changed advance needs a reviewed fixture/contract change, never a real charge.
        await page.getByRole('button', { name: `Pay ₹${fixture.advance.toLocaleString('en-IN')}`, exact: true }).click();
        await page.waitForFunction(name => window.fbq?.queue.some(x => x[1] === name), fixture.verified ? 'Purchase' : 'payment_pending');
        assert.equal(calls.length, 2);
        assert.equal(calls[0].type, 'gateway'); assert.equal(calls[1].type, 'finalize');
        assert.equal(calls[0].body.amount, fixture.advance * 100);
        assert.equal(calls[1].body.paymentDetails.payNow, fixture.advance);
        assert.equal(calls[0].body.order.advance_offer, undefined);
        assert.equal(calls[1].body.advance_offer, undefined);
        assert.equal((await context.cookies()).some(cookie => cookie.name === 'cc_advance_offer_v1'), false);
        stage = 'attribution_retained';
        const acq = calls[0].body.order.acquisition;
        assert.deepEqual(calls[1].body.acquisition, acq);
        assert.equal(acq.utm_content, fixture.creative);
        assert.equal(acq.ad_id, '120000000000003'); assert.equal(acq.adset_id, '120000000000002'); assert.equal(acq.campaign_id, '120250620846170429');
        const journey = calls[0].body.order.journey_context;
        assert.ok(journey && Array.isArray(journey.touches) && journey.touches.length > 0);
        assert.deepEqual(calls[1].body.journey_context, journey);
        stage = 'verified_purchase_only';
        const events = await page.evaluate(() => window.fbq.queue.map(x => Array.from(x)));
        const purchases = events.filter(x => x[1] === 'Purchase');
        assert.equal(events.filter(x => x[1] === 'InitiateCheckout').length, 1);
        assert.equal(purchases.length, fixture.verified ? 1 : 0);
        if (fixture.verified) {
          assert.equal(purchases[0][2].value, fixture.advance); assert.equal(purchases[0][2].currency, 'INR'); assert.equal(purchases[0][3].eventID, EVENT_ID);
        }
        assert.equal(errors.length, 0);
        results.push({ case: fixture.name, passed: true, viewport: fixture.width, expected_purchase_count: fixture.verified ? 1 : 0, advance: fixture.advance, standard_advance: true, experiment_cookie_removed: true, raw_ad_identity: true, journey_context: true, whatsapp_marker: true, pageviews: true, blocked_requests: blockedRequests, mocked_requests: mockedRequests });
      } catch (_) {
        // Never log raw payloads, query strings, error stacks or browser values.
        results.push({ case: fixture.name, passed: false, failed_stage: stage, browser_errors: errors.length, blocked_requests: blockedRequests, mocked_requests: mockedRequests });
      } finally { await context.close(); }
    }
  } finally { await browser.close(); }
  return { observed_at: new Date().toISOString(), origin, passed: results.every(x => x.passed), mode: 'mocked_checkout_no_external_events', real_payment_requests: 0, meta_ingestion_verified: false, cases: results };
}
if (require.main === module) {
  const args = process.argv.slice(2);
  if (!args.includes('--url') || args.some((a, i) => i % 2 === 0 && !['--url', '--pixel-id'].includes(a)) || args.length % 2) {
    console.error('Usage: node scripts/check-website-funnel.cjs --url ORIGIN [--pixel-id 957103396186636]'); process.exit(2);
  }
  const values = Object.fromEntries(Array.from({ length: args.length / 2 }, (_, i) => [args[i * 2], args[i * 2 + 1]]));
  checkFunnel(values['--url'], { pixelId: values['--pixel-id'] || EXPECTED_PIXEL }).then(result => {
    console.log(JSON.stringify(result, null, 2)); process.exitCode = result.passed ? 0 : 1;
  }).catch(() => { console.error(JSON.stringify({ passed: false, failed_stage: 'probe_setup' })); process.exitCode = 1; });
}
module.exports = { CASES, checkFunnel, requestPolicy, validateBase };
