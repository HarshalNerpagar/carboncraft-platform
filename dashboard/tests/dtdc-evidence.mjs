/** Run the compiled dashboard; all API calls and external traffic are intercepted. */
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';
const dist = fileURLToPath(new URL('../dist/', import.meta.url));
const server = createServer(async (req, res) => {
  const path = new URL(req.url, 'http://localhost').pathname;
  const filename = path.startsWith('/assets/') || path === '/build-config.json' ? path : '/index.html';
  try {
    res.setHeader('Content-Type', filename.endsWith('.js') ? 'text/javascript' : filename.endsWith('.css') ? 'text/css' : filename.endsWith('.json') ? 'application/json' : 'text/html');
    res.end(await readFile(dist + filename));
  } catch { res.writeHead(404); res.end(); }
});
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
const base = `http://127.0.0.1:${server.address().port}`;
const brand = { id: 'synthetic-brand', slug: 'carboncraft', name: 'CarbonCraft' };
const order = { id: 'synthetic-order', order_number: 'TEST-DTDC', brand, brand_id: brand.id,
  customer: { id: 'synthetic-buyer', name: 'Synthetic buyer', phone: '+919000000000' },
  status: 'confirmed', card_type: 'matte_black', service_type: 'diy', quantity: 1,
  amount: 2999, advance_paid: 1000, advance_amount: 1000, balance_paid: 0, balance_due: 1999,
  created_at: '2026-10-10T01:00:00Z', updated_at: '2026-10-10T01:00:00Z',
  shipping_name: 'Synthetic recipient', shipping_phone: '9000000000', shipping_address: 'Synthetic street',
  shipping_city: 'Nashik', shipping_state: 'Maharashtra', shipping_pincode: '422003',
  shipment: { id: 'synthetic-shipment', provider: 'dtdc', status: 'pickup_scheduled' } };
const browser = await chromium.launch({ headless: true, args: ['--no-sandbox'] });
try {
  for (const width of [390, 1440]) {
    for (const conflict of [true, false]) {
      const page = await browser.newPage({ viewport: { width, height: 900 } });
      page.setDefaultTimeout(10000);
      let unexpectedWrites = 0;
      const errors = [], paths = []; page.on('pageerror', error => errors.push(error.message));
      await page.routeWebSocket(/.*/, () => {});
      await page.route('**/*', async route => {
        const request = route.request(), url = new URL(request.url());
        if (url.origin === base && request.method() === 'GET') return route.continue();
        if (url.hostname !== 'api-dashboard.carboncraft.in') return route.abort();
        const path = url.pathname.split('/admin').pop();
        paths.push(path);
        if (request.method() !== 'GET' && path !== '/auth/refresh') { unexpectedWrites++; return route.abort(); }
        let data = {};
        if (path === '/auth/refresh') data = { agent: { id: 'synthetic-admin', name: 'Synthetic admin', role: 'admin', is_active: true } };
        else if (path === '/brands') data = { brands: [brand] };
        else if (path === '/customers') data = { customers: [], total: 0 };
        else if (path === '/forward-pickups') data = { intents: [], counts: {}, total: 0 };
        else if (path === '/upi/requests') data = { items: [], balance: '0', enabled: false };
        else if (path === '/orders') data = { orders: [], total: 0, page: 1, total_pages: 1 };
        else if (path === '/orders/synthetic-order') data = order;
        else if (path === '/dtdc/config') data = { enabled: true, inventory: { available: 80 }, delivery_otp: { capability: 'not_verified', enforced: false } };
        else if (path === '/dtdc/orders/synthetic-order') data = { id: 'synthetic-intent',
          state: conflict ? 'review' : 'booked', awb: 'SYNTHETIC-AWB', shipment_id: 'synthetic-shipment',
          // Deliberately stale label_ready tests the UI's independent trust guard.
          label_ready: true, error: conflict ? 'Carrier history conflicts with this booking.' : null,
          evidence: { booking_identity: conflict ? 'conflict' : 'valid', blocked: conflict,
            route: 'unknown', delivery_reported: !conflict, delivery_otp_verified: false,
            mandatory_delivery_otp: 'not_verified', reason_codes: [] } };
        else if (path?.includes('payments') || path?.includes('timeline') || path?.includes('attachments') || path?.includes('files/order')) data = [];
        return route.fulfill({ json: data });
      });
      await page.goto(base + '/orders?order=synthetic-order');
      const panel = page.locator('section').filter({ has: page.getByRole('heading', { name: 'DTDC · Delivery to customer', exact: true }) });
      try { await panel.waitFor(); } catch (error) {
        console.error(JSON.stringify({ errors, paths, text: (await page.locator('body').innerText()).slice(-1400) }));
        throw error;
      }
      await panel.getByText('Mandatory delivery OTP has not been confirmed', { exact: false }).waitFor();
      if (conflict) {
        await panel.getByText('Label download and printing are blocked.', { exact: false }).waitFor();
        assert.equal(await panel.getByRole('button', { name: 'Download DTDC label' }).count(), 0);
        assert.equal(await panel.getByRole('button', { name: 'Print label', exact: true }).count(), 0);
      } else {
        await panel.getByText('DTDC reported delivery; delivery OTP verification is unavailable.').waitFor();
        await panel.getByText('DTDC tracking has not confirmed the destination.').waitFor();
        assert.equal(await panel.getByRole('button', { name: 'Download DTDC label' }).count(), 1);
      }
      assert.equal(unexpectedWrites, 0); assert.deepEqual(errors, []);
      await page.close();
    }
  }
  console.log(JSON.stringify({ compiled_dashboard_cases: 4, passed: true, real_writes: 0 }));
} finally { await browser.close(); await new Promise(resolve => server.close(resolve)); }
