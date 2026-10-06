// Synthetic inbound desk/receipt interaction. No courier/customer transport.
import assert from 'node:assert/strict';
import { chromium } from 'playwright';
const base = process.env.PICKUP_TEST_URL || 'http://127.0.0.1:5203';
assert(['127.0.0.1', 'localhost'].includes(new URL(base).hostname));
const browser = await chromium.launch({ headless: true, args: ['--no-sandbox'] });
try {
  for (const width of [1440, 390]) {
    const page = await browser.newPage({ viewport: { width, height: 900 } });
    const errors = []; page.on('pageerror', error => errors.push(error.message));
    await page.routeWebSocket(/.*/, () => {});
    let mutations = 0, received = false, lastQuery;
    const intent = { id: 'synthetic-intent', order_id: 'synthetic-order', order_number: 'TEST-PICKUP', purpose: 'order', customer_name: 'Synthetic customer', state: 'completed', awb: 'TEST-AWB', courier: 'Synthetic Air', label_ready: true, can_record_receipt: true, card_count: 2, address: { name: 'Synthetic customer', city: 'Nashik', pincode: '422003' }, steps: [{ step: 'awb', state: 'succeeded' }, { step: 'location', state: 'rejected', validation: { http_status: 422, fields: { address: 'invalid_length', unexpected_private: 'DO-NOT-SHOW', phone: '9000000001' } } }], tracking_events: [{ status: 'IN TRANSIT', recorded_at: '2026-10-07T05:00:00Z', provider_at: null, source: 'poll' }] };
    await page.route('**/*', async route => {
      const request = route.request(); const url = new URL(request.url());
      if (url.hostname === 'api-dashboard.carboncraft.in' || url.pathname.startsWith('/api/')) {
        const path = url.pathname.split('/admin').pop(); let data = {};
        if (path === '/auth/refresh') data = { agent: { id: 'test-admin', name: 'Synthetic admin', role: 'admin', is_active: true } };
        else if (request.method() === 'POST' && path.endsWith('/receipt')) {
          mutations += 1; const body = request.postDataJSON(); assert.equal(body.physically_received, true); assert.equal(body.card_count, 2); received = true; data = { received_at: '2026-10-07T06:00:00Z', card_count: 2 };
        } else if (request.method() !== 'GET') { assert.fail('Unexpected mutation'); }
        else if (path === '/forward-pickups') {
          lastQuery = url.searchParams;
          data = { enabled: false, mode: 'founder_trial', total: 1, counts: { awaiting: 0, scheduled: 0, travelling: 0, carrier_delivered: received ? 0 : 1, received: received ? 1 : 0, attention: 0, cards_travelling: 0 }, intents: [{ ...intent, ...(received ? { can_record_receipt: false, workshop_received_at: '2026-10-07T06:00:00Z', workshop_receipt: { card_count: 2, received_at: '2026-10-07T06:00:00Z', agent_id: 'test-admin' } } : {}) }] };
        } else if (path === '/customer-pilot/pickups') data = [{ id: 'legacy-task', order_id: 'legacy-order', order_number: 'LEGACY-PICKUP', customer_name: 'Synthetic earlier customer', status: 'awaiting_address' }];
        else if (path === '/brands') data = { brands: [{ id: 'test-brand', slug: 'carboncraft', name: 'CarbonCraft' }] };
        return route.fulfill({ json: data });
      }
      return url.origin === base && request.method() === 'GET' ? route.continue() : route.abort();
    });
    await page.goto(`${base}/pickups`);
    await page.getByRole('heading', { name: 'Card collections', exact: true }).waitFor();
    await page.getByText('Physical receipt of the card has not been confirmed by the workshop.').waitFor();
    assert.equal(mutations, 0);
    assert.equal(lastQuery.get('show_trials'), 'false');
    assert.equal(await page.getByRole('button', { name: 'Download collection label' }).count(), 1);
    await page.getByRole('region', { name: 'Earlier manual pickup requests' }).getByRole('link', { name: 'LEGACY-PICKUP' }).waitFor();
    await page.getByText('Booking history', { exact: true }).click();
    await page.getByText('Collection street address: Check the length of this value.', { exact: true }).waitFor();
    assert.equal(await page.getByText('DO-NOT-SHOW', { exact: false }).count(), 0);
    assert.equal(await page.getByText('9000000001', { exact: false }).count(), 0);
    await page.getByText('Courier tracking history', { exact: true }).click();
    await page.getByText('IN TRANSIT', { exact: true }).waitFor();
    await page.getByText('Update received', { exact: false }).waitFor();
    await page.getByRole('button', { name: 'Record physical workshop receipt' }).click();
    await page.getByLabel('Cards actually received').fill('2');
    const submit = page.getByRole('button', { name: 'Confirm workshop receipt' });
    assert.equal(await submit.isDisabled(), true);
    await page.getByLabel('I have checked and physically received these original cards at the workshop.').check();
    await submit.click();
    await page.getByText('Workshop receipt confirmed', { exact: false }).waitFor();
    assert.equal(mutations, 1);
    assert.deepEqual(errors, []);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true);
    await page.screenshot({ path: `/opt/carboncraft/output/pickup-operations-${width}.png`, fullPage: true });
    await page.close();
  }
  console.log('PASS: desktop/mobile inbound totals, carrier/physical receipt distinction, explicit count+confirmation, read-only load, no duplicate mutation');
} finally { await browser.close(); }
