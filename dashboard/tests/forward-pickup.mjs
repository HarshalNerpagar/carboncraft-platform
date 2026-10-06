// Synthetic admin/customer collection evidence. No real authentication or booking.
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
    let posts = 0;
    const intent = { id: 'synthetic-intent', state: 'pickup_scheduled', awb: 'SYNTHETIC-AWB', courier: 'Synthetic forward courier', label_ready: true, trial_url: `${base}/synthetic-invitation` };
    await page.route('**/*', async route => {
      const request = route.request(); const url = new URL(request.url());
      if (url.pathname.includes('/api/') || url.pathname.startsWith('/admin')) {
        const path = url.pathname.split('/admin').pop(); let data = {};
        if (path === '/auth/refresh') data = { agent: { id: 'test-admin', name: 'Synthetic admin', role: 'admin', is_active: true } };
        else if (request.method() !== 'GET') { posts += 1; return route.fulfill({ status: 400, json: { detail: 'No mutation permitted in this test' } }); }
        else if (path === '/customer-pilot') data = { enabled: true, configured: true, mode: 'production', sessions: [], tasks: [], recent_runs: [], total_sessions: 0, limit: 100, offset: 0, usage_today: { runs: 0, measured_runs: 0, input_tokens: 0, cached_input_tokens: 0, output_tokens: 0, failed_runs: 0 } };
        else if (path === '/customer-pilot/pickups') data = [{ id: 'test-task', order_id: 'test-order', order_number: 'SYNTHETIC-PICKUP', customer_name: 'Test customer', status: 'verify_address', forward_intent: intent }];
        else if (path === '/forward-pickups') data = { enabled: false, mode: 'founder_trial', seller_session: { state: 'broker_configured' }, intents: [intent] };
        else if (path === '/brands') data = { brands: [{ id: 'test-brand', slug: 'carboncraft', name: 'CarbonCraft', color: '#222' }] };
        else if (path.includes('waiting')) data = { enabled: false, items: [] };
        return route.fulfill({ json: data });
      }
      return url.origin === base && request.method() === 'GET' ? route.continue() : route.abort();
    });
    await page.goto(`${base}/agent-pilot`);
    const trial = page.getByRole('region', { name: 'Forward pickup trial' });
    await trial.getByText('Invited trial only · automatic rollout disabled', { exact: false }).waitFor();
    assert.equal(await trial.getByRole('link', { name: 'Open invited collection form' }).count(), 1);
    assert.equal(await trial.getByText('Pickup scheduled', { exact: true }).count(), 1);
    const pickup = page.getByRole('region', { name: 'Pickup requests' });
    assert.equal(await pickup.getByRole('button', { name: 'Address verified' }).count(), 0, 'Legacy call action is hidden for active intent');
    assert.equal(await pickup.getByText('SYNTHETIC-AWB', { exact: true }).count(), 1);
    assert.equal(await pickup.getByRole('button', { name: 'Download collection label' }).count(), 1);
    assert.equal(posts, 0, 'Viewing the CRM cannot book or send');
    assert.deepEqual(errors, []);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true);
    await page.screenshot({ path: `/opt/carboncraft/output/forward-pickup-crm-${width}.png`, fullPage: true });
    await page.close();
  }
  console.log('PASS: desktop/mobile CRM trial, inbound AWB/label, preserved rollout gate, suppressed duplicate manual action, read-only load');
} finally { await browser.close(); }
