const test = require('node:test');
const assert = require('node:assert/strict');
const { compareTracking, trackingEvidence, policy } = require('../check-metalexpress.cjs');
const markers = 'MetalExpress needsPickup paymentDetails razorpayPaymentId';
const runtime = { fbq: 'undefined', gtag: 'undefined', pixel_init: [], pixel_events: [], google_config: [], google_events: [] };
test('original tracker-free MetalExpress baseline stays tracker-free with complete checkout markers', () => {
  const before = trackingEvidence('', [markers], runtime, []), after = trackingEvidence('', [markers + ' New collection form'], runtime, []);
  assert.deepEqual(compareTracking(before, after), []);
});
test('dropping existing baseline instrumentation is rejected', () => {
  const before = trackingEvidence('G-EXAMPLE123', [markers + ' fbq("init","12345678901"); Purchase'], { ...runtime, fbq: 'function', pixel_init: ['12345678901'], pixel_events: ['PageView'] }, ['connect.facebook.net/en_US/fbevents.js']);
  const after = trackingEvidence('', [markers], runtime, []);
  assert.ok(compareTracking(before, after).some(error => error.includes('baseline_tracking_changed')));
});
test('adding CarbonCraft or another tracker to MetalExpress is rejected', () => {
  const before = trackingEvidence('', [markers], runtime, []), after = trackingEvidence('G-UNASKED123', [markers], runtime, []);
  assert.deepEqual(compareTracking(before, after), ['baseline_tracking_changed:ga_ids']);
});
test('incomplete compiled checkout artifact is rejected even if tracker queues match', () => {
  const before = trackingEvidence('', [markers], runtime, []), after = trackingEvidence('', ['MetalExpress paymentDetails razorpayPaymentId'], runtime, []);
  assert.ok(compareTracking(before, after).includes('compiled_checkout_marker_missing:needsPickup'));
});
test('only known same-origin Cloudflare hydration helpers can run; analytics remain blocked', () => {
  const request = url => ({ url: () => url, method: () => 'GET', resourceType: () => 'script' });
  const origin = 'https://metalexpress.in';
  assert.equal(policy(origin, request(origin + '/cdn-cgi/scripts/5c5dd728/cloudflare-static/email-decode.min.js')), 'continue');
  assert.equal(policy(origin, request(origin + '/cdn-cgi/scripts/7d0fa10a/cloudflare-static/rocket-loader.min.js')), 'continue');
  assert.equal(policy(origin, request(origin + '/0i9f/')), 'abort');
  assert.equal(policy(origin, request('https://www.googletagmanager.com/gtag/js?id=G-EXAMPLE123')), 'abort');
  assert.equal(policy(origin, { ...request(origin + '/api/orders/create'), method: () => 'POST' }), 'mock');
});
