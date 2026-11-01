/** Mira's learned lessons in the browser: chat panel note with Undo, and the admin section. All API traffic mocked. */
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';
const root = fileURLToPath(new URL('../', import.meta.url)), base = process.env.MIRA_TEST_BASE || 'http://127.0.0.1:5198';
const server = process.env.MIRA_TEST_BASE ? null : spawn(process.execPath, ['node_modules/vite/bin/vite.js', '--host', '127.0.0.1', '--port', '5198', '--strictPort'], { cwd: root, env: { ...process.env, VITE_API_URL: base + '/api/v1/admin' }, stdio: 'ignore' });
const delay = ms => new Promise(r => setTimeout(r, ms));
let browser;
try {
  for (let i = 0; i < 100; i++) { try { if ((await fetch(base)).ok) break; } catch {} await delay(100); }
  browser = await chromium.launch({ headless: true, args: ['--no-sandbox'] });
  const page = await browser.newPage({ viewport: { width: 1512, height: 982 } }), errors = [], writes = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.routeWebSocket(/.*/, () => {});
  const time = new Date().toISOString(), brand = { id: 'brand-test', slug: 'carboncraft', name: 'CarbonCraft' }, actor = { id: 'actor-test', name: 'Admin', role: 'admin', is_active: true };
  const conv = { id: 'chat-test', customer: { id: 'customer-test', name: 'Demo customer', phone: 'Synthetic customer', lead_status: 'new_lead', lead_score: 0 }, brand, channel: 'whatsapp', status: 'active', tags: [], created_at: time, last_customer_message_at: time, assigned_to_id: null };
  const taught = (id, status, lesson) => ({ id: 'entry-' + id, kind: 'draft', content: 'Mira, when they say costly, ask what they had in mind first.', status: 'completed', author: 'Admin', created_at: time,
    result: { answer: 'Noted. In this chat I would ask first.', draft: '', next_actions: [], lesson: { id, status, situation: 'A buyer calls it costly', lesson, source: status === 'live' ? 'founder' : 'staff' } } });
  const state = { session_id: 'session-test', owner: 'pilot', status: 'active', summary: 'Synthetic chat.', summary_at: time, last_inbound_at: time, can_edit: true, can_verify_payment: true, can_cancel_followups: true, followups: [], window_open: true, runtime_ready: true, last_error: null, guidance: [], tasks: [], orders: [], actions: [],
    entries: [taught('live-1', 'live', 'Ask what number they had in mind, then match the cheaper route.'), taught('wait-1', 'candidate', 'Offer the next step in the same message as the quote.'), taught('gone-1', 'retired', 'Always lead with the longest explanation.')] };
  const lessons = [
    { id: 'c1', short_id: 'c1', status: 'candidate', situation: 'A buyer asked the price and went quiet', lesson: 'Offer the next step with the number.', stages: ['number'], source: 'self_review', created_by: 'Mira’s review', created_at: time, reviewed_by: null, reviewed_at: null, retired_reason: null, uses: 0, last_used_at: null, conversation_id: 'chat-test' },
    { id: 'l1', short_id: 'l1', status: 'live', situation: 'A buyer calls it costly', lesson: 'Ask what number they had in mind.', stages: [], source: 'founder', created_by: 'Admin', created_at: time, reviewed_by: 'Admin', reviewed_at: time, retired_reason: null, uses: 2, last_used_at: time, conversation_id: null }];
  const learning = { enabled: true, cadence: 'Every 1 day', next_due_at: null, runtime_version: 'learning-test', automatic_publication: false, last_review: null, analysis_history: [] };
  await page.route('**/*', async route => {
    const req = route.request(), u = new URL(req.url());
    if (u.pathname.startsWith('/api/v1/admin/') || u.pathname.startsWith('/admin/')) {
      const p = u.pathname.replace(/^\/(api\/v1\/)?admin/, ''); let data = {};
      if (req.method() !== 'GET' && !p.endsWith('/auth/refresh')) writes.push({ method: req.method(), path: p, body: req.postDataJSON() });
      if (p === '/auth/refresh') data = { agent: actor }; else if (p === '/auth/agents') data = { agents: [actor] }; else if (p === '/brands') data = { brands: [brand] };
      else if (p === '/conversations/counts') data = { all: 1, unassigned: 1, ad_slugs: [] }; else if (p === '/conversations') data = { items: [conv], total: 1, page: 1, total_pages: 1 };
      else if (p === '/conversations/chat-test') data = conv;
      else if (p === '/conversations/chat-test/mira') data = { ...state, review_contract: { version: 4, compatible: true } };
      else if (p === '/conversations/chat-test/mira/handler') data = { state: 'mira', label: 'Mira handling', detail: 'Current owner from the server', assigned_to: null, needs_attention: false, checked_at: time };
      else if (p === '/conversations/chat-test/messages') data = { items: [], total: 0, page: 1, total_pages: 1 };
      else if (p.endsWith('/tags')) data = { tags: [] }; else if (p.includes('quick-replies')) data = { categories: [], replies: [] };
      else if (p === '/customer-pilot/lessons' && req.method() === 'GET') data = { lessons, built_in_count: 15 };
      else if (p === '/customer-pilot/desk') return route.fulfill({ status: 500, json: { detail: 'desk not under test' } });
      else if (p === '/customer-pilot') data = { enabled: true, configured: true, recipient_masked: null, model: 'gpt-6.1-sol', mode: 'production', real_payments: false, native_payment_ready: false, payment_mechanism: 'native', payment_ready: false, sessions: [], tasks: [], recent_runs: [], total_sessions: 0, offset: 0, limit: 100, usage_today: { runs: 0, measured_runs: 0, input_tokens: 0, cached_input_tokens: 0, output_tokens: 0, failed_runs: 0, average_latency_ms: null, since: time, sample_capped: false }, learning_review: learning };
      else if (p.startsWith('/customer-pilot/lessons')) data = { id: 'x', status: 'live' };
      return route.fulfill({ json: data });
    }
    if (u.origin === base) return route.continue(); return route.abort();
  });
  const button = (name, exact = true) => page.getByRole('button', { name, exact });

  // Chat panel: three states of what a reply taught.
  await page.goto(base + '/inbox/carboncraft?conversation=chat-test');
  await button('Work with Mira').click();
  const notes = page.getByRole('status').filter({ hasText: /Learned for all chats|Sent for review|Lesson removed/ });
  await notes.first().waitFor();
  assert.equal(await notes.count(), 3);
  assert(await page.getByText('Learned for all chats:').isVisible() && await page.getByText('Sent for review:').isVisible() && await page.getByText('Lesson removed:').isVisible());
  assert.equal(await button('Undo').count(), 1);  // only the live one can be undone
  await button('Undo').click();
  await page.getByText('Lesson removed:').nth(1).waitFor();
  assert.deepEqual(writes.at(-1), { method: 'POST', path: '/customer-pilot/lessons/live-1/retire', body: { reason: 'Undone from the chat panel' } });
  assert.equal(await button('Undo').count(), 0);

  // Admin section: what Mira has learned.
  writes.length = 0;
  await page.goto(base + '/agent-pilot');
  await button('Learning review', false).click();
  await page.getByRole('heading', { name: 'What Mira has learned' }).waitFor();
  await page.getByRole('heading', { name: /Waiting for your review \(1\)/ }).waitFor();
  await page.getByRole('heading', { name: /Live: Mira carries these in every chat \(1\)/ }).waitFor();
  assert(await page.getByText('15 built-in lessons are always included.').isVisible());
  assert(await page.getByText('Taught by Mira’s review').isVisible() && await page.getByText(/cited 2 times/).isVisible());
  await button('Approve').click();
  assert.deepEqual(writes.at(-1), { method: 'POST', path: '/customer-pilot/lessons/c1/approve', body: null });
  await button('Edit').click();
  await page.getByLabel('What Mira should do').fill('Offer the next step in the same message as the number.');
  await button('Save changes').click();
  assert.deepEqual(writes.at(-1), { method: 'PATCH', path: '/customer-pilot/lessons/c1', body: { situation: 'A buyer asked the price and went quiet', lesson: 'Offer the next step in the same message as the number.', stages: ['number'] } });
  await button('Retire').first().click();
  assert(await button('Confirm retire').isDisabled());
  await page.getByLabel('Why retire this lesson').fill('Wrong for repeat buyers');
  await button('Confirm retire').click();
  assert.deepEqual(writes.at(-1), { method: 'POST', path: '/customer-pilot/lessons/c1/retire', body: { reason: 'Wrong for repeat buyers' } });
  await button('Add a lesson').click();
  assert(await button('Add lesson').isDisabled());
  await page.getByLabel('When this happens').fill('A repeat buyer returns');
  await page.getByLabel('What Mira should do').fill('Greet them by name and skip the introduction.');
  await button('Add lesson').click();
  assert.deepEqual(writes.at(-1), { method: 'POST', path: '/customer-pilot/lessons', body: { situation: 'A repeat buyer returns', lesson: 'Greet them by name and skip the introduction.', stages: [] } });
  assert.deepEqual(errors, []);
  console.log(JSON.stringify({ lessons_ui: 'ok', errors: 0, traffic: 'mocked' }));
} finally { if (browser) await browser.close(); server?.kill(); }
