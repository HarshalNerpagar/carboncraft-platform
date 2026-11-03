const test = require('node:test');
const assert = require('node:assert/strict');
const { CASES, requestPolicy, validateBase } = require('../../check-website-funnel.cjs');
const base = 'https://carboncraft.in';
test('the release gate requires 1000 for fresh visits and both retired cookie states', () => {
  assert.equal(CASES.length, 9);
  assert.ok(CASES.every(fixture => fixture.advance === 1000));
  for (const cookieState of ['fresh', 'control_1000', 'treatment_500']) {
    const fixtures = CASES.filter(fixture => fixture.cookieState === cookieState);
    assert.equal(fixtures.length, 3);
    assert.ok(fixtures.some(fixture => !fixture.verified));
    assert.deepEqual(new Set(fixtures.map(fixture => fixture.width)), new Set([390, 1280]));
  }
});
test('only two exact same-origin POST payment routes receive payment fixtures', () => {
  assert.equal(requestPolicy(base, 'POST', base + '/api/razorpay/order', 'fetch'), 'mock_gateway');
  assert.equal(requestPolicy(base, 'POST', base + '/api/orders/create', 'fetch'), 'mock_finalize');
  for (const method of ['GET', 'PUT', 'DELETE']) assert.equal(requestPolicy(base, method, base + '/api/orders/create', 'fetch'), 'mock_api');
  assert.equal(requestPolicy(base, 'POST', 'https://other.invalid/api/orders/create', 'fetch'), 'abort');
});
test('all other APIs mocked; every non-API mutation and external resource blocked', () => {
  for (const method of ['POST', 'PUT', 'DELETE', 'PATCH']) {
    assert.equal(requestPolicy(base, method, base + '/api/track', 'fetch'), 'mock_api');
    assert.equal(requestPolicy(base, method, base + '/designs', 'fetch'), 'abort');
  }
  assert.equal(requestPolicy(base, 'GET', 'https://www.facebook.com/tr', 'image'), 'abort');
  assert.equal(requestPolicy(base, 'GET', 'https://connect.facebook.net/en_US/fbevents.js', 'script'), 'abort');
  assert.equal(requestPolicy(base, 'GET', base + '/hosted-google-tag.js', 'script'), 'abort');
  assert.equal(requestPolicy(base, 'GET', base + '/_next/static/app.js', 'script'), 'continue');
  assert.equal(requestPolicy(base, 'GET', base + '/cdn-cgi/scripts/abc/cloudflare-static/rocket-loader.min.js', 'script'), 'continue');
  assert.equal(requestPolicy(base, 'GET', base + '/cdn-cgi/zaraz/analytics.js', 'script'), 'abort');
  assert.equal(requestPolicy(base, 'GET', base + '/designs', 'document'), 'continue');
});
test('base URL cannot contain credentials, query, private path or fragment', () => {
  assert.equal(validateBase(base), base);
  assert.equal(validateBase('http://127.0.0.1:3308'), 'http://127.0.0.1:3308');
  for (const url of ['https://u:p@carboncraft.in', base + '/track/private', base + '/?token=private', base + '/#private', 'file:///tmp']) assert.throws(() => validateBase(url));
});
