// Synthetic customer workflow. Every API mutation is intercepted; no courier or SMS is sent.
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || '../../../dashboard/node_modules/playwright');
const assert = require('node:assert/strict');
const base = process.env.PREVIEW_URL || 'http://127.0.0.1:3120';
const token = `${'synthetic'.repeat(4)}.${'a'.repeat(64)}`;

(async () => {
  const browser = await chromium.launch({ headless: true, args: ['--no-sandbox'] });
  try {
    for (const width of [1280, 390]) {
      const page = await browser.newPage({ viewport: { width, height: 900 } });
      const errors = []; page.on('pageerror', error => errors.push(error.message));
      let view = { state: 'awaiting_confirmation', can_confirm: true, address: null, order_number: 'ME-SYNTHETIC-PICKUP' };
      let confirmations = 0, sends = 0, verifications = 0;
      let analyticsRequests = 0;
      await page.route('**/*', async route => {
        const request = route.request(); const url = request.url();
        if (url.includes('/api/track') || /google-analytics|googletagmanager|connect\.facebook/.test(url)) analyticsRequests += 1;
        if (url.includes('/api/shipping/pincode/')) {
          await new Promise(resolve => setTimeout(resolve, 250));
          return route.fulfill({ json: { success: true, city: 'Nashik', state: 'Maharashtra' } });
        }
        if (url.includes('/api/orders/card-link/synthetic-details')) return route.fulfill({ json: {
          success: true, order_number: 'ME-SYNTHETIC-PICKUP', already_submitted: true, pickup_token: token,
        } });
        if (url.includes(`/api/pickups/${token}`)) {
          if (request.method() === 'GET') return route.fulfill({ json: view });
          if (url.endsWith('/confirm')) {
            confirmations += 1;
            const body = request.postDataJSON(); assert.equal(body.ready, true); assert.equal(body.phone, '9999999999');
            await new Promise(resolve => setTimeout(resolve, 100));
            view = { state: 'awaiting_otp', address: body, can_verify_otp: true, can_request_otp: true, retry_after: 60 };
            return route.fulfill({ status: 202, json: view });
          }
          if (url.endsWith('/otp/request')) { sends += 1; return route.fulfill({ status: 202, json: view }); }
          if (url.endsWith('/otp/verify')) {
            verifications += 1; assert.match(request.postDataJSON().code, /^\d{6}$/);
            if (verifications === 1) return route.fulfill({ status: 400, json: { detail: 'The courier code is incorrect. Please try again.' } });
            view = { state: 'booking', address: view.address, can_verify_otp: false, can_request_otp: false };
            return route.fulfill({ status: 202, json: view });
          }
          throw new Error('Unexpected pickup action');
        }
        if (!url.startsWith(base) || request.method() !== 'GET') return route.abort();
        return route.continue();
      });
      await page.goto(`${base}/pickup/forward/${token}`);
      await page.getByRole('button', { name: 'Review collection address' }).waitFor();
      assert.equal(confirmations + sends + verifications, 0, 'Opening the link is read-only');
      assert.equal(await page.getByText('MetalExpress', {exact:true}).count() > 0, true);
      assert.equal(await page.getByText('CarbonCraft', {exact:true}).count(), 0);
      assert.match(await page.title(), /MetalExpress/);
      assert.equal(analyticsRequests, 0, 'Private invitation stays out of analytics');
      const fields = { 'Full name': 'Test Customer', 'Mobile number': '9999999999', 'Email address': 'synthetic@example.test', 'Flat / house, building and street': '10 Synthetic Building, Test Street', 'PIN code': '422003' };
      for (const [label, value] of Object.entries(fields)) await page.getByLabel(label, { exact: true }).fill(value);
      await page.getByText('City and state verified from your PIN code').waitFor();
      assert.equal(await page.getByLabel('City', { exact: true }).inputValue(), 'Nashik');
      assert.equal(await page.getByLabel('State', { exact: true }).inputValue(), 'Maharashtra');
      assert.equal(await page.getByLabel('City', { exact: true }).getAttribute('readonly'), '');
      assert.equal(await page.getByLabel('State', { exact: true }).getAttribute('readonly'), '');
      await page.getByRole('button', { name: 'Review collection address' }).click();
      assert.equal(await page.getByRole('button', { name: 'Confirm collection address' }).isDisabled(), true);
      assert.equal(await page.getByText('This is the correct collection address. I’ll pack my card before the courier arrives.').count(), 1);
      await page.getByRole('checkbox').check();
      await page.getByRole('button', { name: 'Confirm collection address' }).dblclick();
      await page.getByLabel('Six-digit courier code').waitFor();
      assert.equal(confirmations, 1, 'Double click produces one confirmation');
      assert.equal(await page.getByRole('button', { name: /Request another code in/ }).isDisabled(), true);
      await page.getByLabel('Six-digit courier code').fill('111111');
      await page.getByRole('button', { name: 'Verify courier code' }).click();
      await page.getByText('The courier code is incorrect. Please try again.').waitFor();
      assert.equal(await page.getByLabel('Six-digit courier code').inputValue(), '', 'OTP cleared after rejection');
      await page.getByLabel('Six-digit courier code').fill('222222');
      await page.getByRole('button', { name: 'Verify courier code' }).click();
      await page.getByRole('heading', { name: 'Arranging your courier' }).waitFor();
      assert.equal(await page.locator('[class*=animate-spin]').count() > 0, true, 'Booking visibly processes');
      assert.equal(await page.getByText('Please wait for the next step').count() > 0, true);
      assert.equal(await page.getByLabel('Six-digit courier code').count(), 0);
      view = { state: 'pickup_scheduled', awb: 'SYNTHETIC-AWB', courier: 'Synthetic forward courier', label_ready: true, pickup_date: '2026-10-07' };
      await page.reload();
      await page.getByRole('heading', { name: 'Your pickup is scheduled' }).waitFor();
      assert.equal(await page.getByRole('link', { name: 'Download collection label' }).count(), 1);
      assert.equal(await page.getByRole('heading', { name: 'Before the courier arrives', exact: true }).count(), 1);
      assert.equal(await page.getByText(/Wed, 7 Oct(?:,)? 2026/).count(), 1);
      assert.equal(await page.getByRole('button', { name: 'Confirm collection address' }).count(), 0);
      assert.equal(confirmations, 1); assert.equal(sends, 0); assert.equal(verifications, 2);
      view = { state: 'login_required', message: 'We are reconnecting the courier account. Your address is saved.', can_request_otp: true, can_verify_otp: false };
      await page.reload(); await page.getByRole('heading', { name: 'We are reconnecting to the courier' }).waitFor();
      assert.equal(await page.getByRole('button', { name: 'Review collection address' }).count(), 0);
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true, 'No horizontal overflow');
      await page.goto(`${base}/card-details/synthetic-details`);
      await page.getByRole('heading', { name: 'All set!' }).waitFor();
      await page.getByRole('heading', { name: 'Arrange your card collection' }).waitFor();
      assert.equal(await page.getByLabel('Card number', { exact: true }).count(), 0, 'Resume pickup without re-entering card details');
      assert.deepEqual(errors, []);
      assert.equal(analyticsRequests, 0);
      await page.screenshot({ path: `/opt/carboncraft/output/metalexpress-forward-pickup-${width}.png`, fullPage: true });
      await page.close();
    }
    console.log('PASS: desktop/mobile read-only load, ready/address review, duplicate clicks, genuine-code UX, code clearing, cooldown, booking status, label, session pause and overflow');
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exit(1); });
