/** Sales & Support triage console (/agent-pilot): synthetic data only, every API and WebSocket mocked, no external requests. */
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { mkdir } from 'node:fs/promises';
import { chromium } from 'playwright';

const root = fileURLToPath(new URL('../', import.meta.url));
const base = 'http://127.0.0.1:5194';
const output = process.env.MIRA_TEST_ARTIFACT_DIR || '/opt/carboncraft/output/customer-support-pilot/mira-desk-2026-10-27';
await mkdir(output, { recursive: true, mode: 0o700 });
const server = spawn(process.execPath, ['node_modules/vite/bin/vite.js', '--host', '127.0.0.1', '--port', '5194', '--strictPort'], { cwd: root, env: { ...process.env, VITE_API_URL: `${base}/api/v1/admin` }, stdio: 'ignore' });
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const MIN = 60_000, HOUR = 60 * MIN, DAY = 24 * HOUR;
const ago = (ms) => new Date(Date.now() - ms).toISOString();
const ahead = (ms) => new Date(Date.now() + ms).toISOString();
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

const mira = { label: 'Mira handling', state: 'mira', assigned_to: null, continue_blocked_reason: null };
function item(id, lane, name, changes = {}) {
  return { id, lane, signals: [lane], priority: 50, conversation_id: `conv-${id}`, session_id: `session-${id}`,
    customer: { name, phone_masked: '•••• 0000' }, title: `Synthetic ${lane} item`, why: 'Synthetic reason.', mira_says: null,
    waiting_since: ago(30 * MIN), value_inr: null, order_number: null, handler: { ...mira }, task_ids: [], actions: ['open_chat'], ...changes };
}
function makeDesk() {
  const items = [
    item('priya', 'money', 'Priya Sharma', { priority: 98, signals: ['money', 'leads'], title: 'Payment screenshot after QR · confirm ₹1,000 advance',
      why: 'Sent a screenshot 4 days after the payment QR. Nobody has checked it against the bank yet.',
      mira_says: 'Screenshot shows ₹1,000 to carboncraft@upi, ref 4417 8823 9012. Please confirm it in the bank app, then I will create the order and ask for card details.',
      waiting_since: ago(4 * DAY + 2 * HOUR + 5 * MIN), value_inr: 3499, handler: { state: 'human', label: 'Team handling', assigned_to: 'Sayali', continue_blocked_reason: null },
      task_ids: ['task-p1', 'task-p2'], actions: ['open_chat', 'resolve_tasks'] }),
    item('arjun', 'money', 'Arjun Mehta', { priority: 90, title: 'Says paid by GPay · amount not visible', why: 'Screenshot is cropped; the amount and UPI reference are cut off.',
      mira_says: 'I asked for a clearer screenshot. If the bank shows ₹1,000 from Arjun today, it is his.', waiting_since: ago(7 * HOUR), value_inr: '2999', task_ids: ['task-a1'], actions: ['open_chat', 'resolve_tasks'] }),
    item('unknown', 'money', null, { priority: 80, customer: { name: null, phone_masked: '•••• 4821' }, title: 'Payment screenshot to check', why: 'Sent after the QR for the Gold finish.', waiting_since: ago(50 * MIN), value_inr: 1000 }),
    item('kavya', 'waiting', 'Kavya Iyer', { priority: 88, title: 'Bulk order of 12 cards needs a price', why: 'Mira handed over: bulk pricing needs founder approval.',
      mira_says: 'Quote I would propose: ₹2,799 each for 12 (₹33,588). Needs your approval before I send it.', waiting_since: ago(2 * DAY + 5 * HOUR), value_inr: 33588,
      handler: { state: 'human', label: 'Waiting on team', assigned_to: null, continue_blocked_reason: null }, task_ids: ['task-k1'], actions: ['open_chat', 'resolve_tasks', 'return_to_mira'] }),
    item('rahul', 'waiting', 'Rahul Verma', { priority: 70, title: 'Asked to speak to a person', why: 'Wants to discuss a replacement for a scratched card.', waiting_since: ago(3 * HOUR + 10 * MIN),
      handler: { state: 'human', label: 'Human only', assigned_to: 'Founder', continue_blocked_reason: 'The customer asked for a person. Mira stays out until they say otherwise.' }, actions: ['open_chat', 'return_to_mira'] }),
    item('neha', 'unanswered', 'Neha Gupta', { priority: 85, title: 'Delivery to Dubai · no reply for a day', why: 'Her message 26 h ago has no reply. Mira was paused by the usage limit.',
      waiting_since: ago(26 * HOUR), handler: { state: 'paused', label: 'Mira paused', assigned_to: null, continue_blocked_reason: null }, actions: ['open_chat', 'return_to_mira'] }),
    item('vikram', 'unanswered', 'Vikram Singh', { priority: 60, title: 'Asked if the chip still works after transfer', why: 'No reply from Mira or the team.', waiting_since: ago(80 * MIN) }),
    item('sneha', 'fulfil', 'Sneha Reddy', { priority: 75, order_number: 'CC-1187', title: 'Paid advance · card details missing', why: 'Advance verified 6 days ago. Card number and engraving name not sent yet.',
      mira_says: 'I reminded her twice; the last reminder was read yesterday. A short call may help.', waiting_since: ago(6 * DAY), value_inr: 3499, task_ids: ['task-s1'], actions: ['open_chat', 'resolve_tasks'] }),
    item('aditya', 'fulfil', 'Aditya Rao', { priority: 65, order_number: 'CC-1192', title: 'Paid advance · address missing', why: 'Needs a delivery address before dispatch.', waiting_since: ago(2 * DAY), value_inr: 2999, task_ids: ['task-ad'], actions: ['open_chat', 'resolve_tasks'] }),
    item('ishaan', 'fulfil', 'Ishaan Kapoor', { priority: 55, order_number: 'CC-1201', title: 'Paid in full · confirm design', why: 'Approved preview needs a production check.', waiting_since: ago(20 * HOUR), value_inr: 4499 }),
    item('ananya', 'mira_requests', 'Ananya Desai', { priority: 82, signals: ['mira_requests', 'problems'], title: 'Rush delivery by Friday?', why: 'Wants the card before her anniversary on 31 Oct. Standard production is 7 days.',
      mira_says: 'I can promise Friday only if the workshop starts today. Can I offer express for ₹499?', waiting_since: ago(65 * MIN), value_inr: 3998, task_ids: ['task-an'], actions: ['open_chat', 'resolve_tasks'] }),
    item('rohan', 'mira_requests', 'Rohan Malhotra', { priority: 50, title: 'Can I use the customer’s own logo?', why: 'Uploaded a brand logo; trademark use is unclear.', mira_says: 'I have not promised anything yet.', waiting_since: ago(40 * MIN) }),
    item('meera', 'leads', 'Meera Nair', { priority: 45, title: 'Asked for the advance link, then went quiet', why: 'Chose Black Brass and asked for the advance link 3 days ago.',
      mira_says: 'A follow-up is scheduled for 7 pm. A personal note from the founder may land better.', waiting_since: ago(3 * DAY), value_inr: 3499 }),
    item('karan', 'leads', 'Karan Joshi', { priority: 40, title: 'Compared prices, no decision', why: 'Asked about Platinum vs Gold.', waiting_since: ago(30 * HOUR), value_inr: 4499 }),
  ];
  const activity = [
    [3, 'payment_request', 'Aisha Khan', 'Sent a ₹1,000 payment QR'], [9, 'order', 'Dev Patel', 'Created order CC-1210 after the advance'],
    [22, 'design', 'Tara Bose', 'Shared 2 design previews'], [41, 'quote', 'Om Prakash', 'Quoted ₹3,499 for Black Brass'],
    [70, 'followup', 'Meera Nair', 'Scheduled a follow-up for 7 pm'], [95, 'handback', 'Kavya Iyer', 'Handed to the team: bulk pricing'],
    [130, 'returned', 'Farah Ali', 'Took the chat back after the team replied'], [180, 'failure', 'Neha Gupta', 'Reply failed: usage limit reached'],
    [240, 'payment_request', 'Nikhil Jain', 'Sent a ₹1,000 payment QR'], [300, 'order', 'Ritu Das', 'Created order CC-1205'],
    [420, 'design', 'Sameer Khan', 'Shared a monogram preview'], [600, 'quote', 'Pooja Rao', 'Quoted ₹2,999 for Silver'],
    [800, 'followup', 'Ishaan Kapoor', 'Reminded about the design approval'], [1100, 'payment_request', 'Zoya Sheikh', 'Sent a ₹1,000 payment QR'],
    [26 * 60, 'order', 'Too Old', 'This entry is older than 24 hours'],
  ].map(([minutes, kind, customer, text], index) => ({ at: ago(minutes * MIN), kind, conversation_id: `activity-${index}`, customer, text }));
  return {
    generated_at: new Date().toISOString(),
    mira: { state: 'live', detail: 'Answering customers normally.', model: 'gpt-6.1-sol', mode: 'production', runtime_updated_at: ago(20_000), cooldown_until: null,
      quota: { primary: { used_percent: 24, resets_at: ahead(2 * HOUR) }, secondary: { used_percent: 61, resets_at: Math.floor((Date.now() + 3 * DAY) / 1000) } } },
    today: { conversations: 64, customer_messages: 412, mira_replies: 318, human_replies: 41, mira_median_response_seconds: 18, unanswered_now: 3, orders: 5, advance_collected_inr: 123500, payment_requests_sent: 9, failures: 2 },
    counts: { money: 3, waiting: 2, unanswered: 2, fulfil: 3, problems: 0, mira_requests: 2, leads: 2 },
    items, activity,
    backlog: { stale_tasks: 41, stale_conversations: 23, oldest_task_at: '2026-09-02T10:00:00Z' },
  };
}
const learning = { enabled: true, cadence: 'Every 3 days for 2 weeks, then weekly', next_due_at: new Date().toISOString(), runtime_version: 'learning-test-v1', automatic_publication: false, last_review: null };

let browser;
const passed = [];
const check = (label) => passed.push(label);
try {
  for (let i = 0; i < 200; i++) { try { if ((await fetch(base)).ok) break; } catch { /* starting */ } await wait(100); }
  browser = await chromium.launch({ headless: true, args: ['--no-sandbox'] });

  /** One mocked backend per page; returns the mutable state and recorders. */
  async function openDesk(page, { clock = false } = {}) {
    const state = { desk: makeDesk(), failDesk: false, hangDesk: false, deskGets: 0, posts: [], legacy: [], hung: [], external: 0, errors: [] };
    page.on('pageerror', (error) => state.errors.push(`pageerror: ${error.message}`));
    page.on('console', (message) => { if (message.type() === 'error' && !/Failed to load resource|\[API\] Server error \(503\): \{detail: Synthetic outage\}/.test(message.text())) state.errors.push(`console: ${message.text()}`); });
    await page.routeWebSocket(/.*/, () => {});
    await page.route('**/*', async (route) => {
      const request = route.request();
      const url = new URL(request.url());
      if (url.origin !== base) { state.external += 1; return route.abort(); }
      if (!url.pathname.startsWith('/api/v1/admin/')) return route.continue();
      const path = url.pathname.slice('/api/v1/admin'.length);
      const method = request.method();
      let body = {};
      if (path === '/auth/refresh') body = { agent: { id: 'test-admin', name: 'Test admin', role: 'admin', is_active: true } };
      else if (path === '/brands') body = { brands: [{ id: 'brand-test', slug: 'carboncraft', name: 'CarbonCraft', color: '#333' }] };
      else if (path === '/auth/agents') body = { agents: [] };
      else if (path === '/customer-pilot/desk' && method === 'GET') {
        state.deskGets += 1;
        if (state.hangDesk) { state.hung.push(route); return; }
        if (state.failDesk) return route.fulfill({ status: 503, json: { detail: 'Synthetic outage' } });
        body = { ...state.desk, generated_at: new Date().toISOString() };
      } else if (path === '/customer-pilot/desk/tasks/resolve' && method === 'POST') {
        const payload = request.postDataJSON();
        state.posts.push({ path, payload });
        const before = state.desk.items.length;
        state.desk.items = state.desk.items.filter((entry) => !entry.task_ids.some((id) => payload.task_ids.includes(id)));
        for (const lane of Object.keys(state.desk.counts)) state.desk.counts[lane] = state.desk.items.filter((entry) => entry.lane === lane).length;
        body = { resolved: payload.task_ids.length, skipped: before === state.desk.items.length ? payload.task_ids.length : 0 };
      } else if (path === '/customer-pilot/desk/backlog/close-stale' && method === 'POST') {
        const payload = request.postDataJSON();
        state.posts.push({ path, payload });
        body = { closed: state.desk.backlog.stale_tasks };
        state.desk.backlog = { stale_tasks: 0, stale_conversations: 0, oldest_task_at: null };
      } else if (/^\/conversations\/[^/]+\/mira\/control$/.test(path) && method === 'POST') {
        const payload = request.postDataJSON();
        state.posts.push({ path, payload, headers: request.headers() });
        const id = path.split('/')[2];
        state.desk.items = state.desk.items.filter((entry) => entry.conversation_id !== id);
        for (const lane of Object.keys(state.desk.counts)) state.desk.counts[lane] = state.desk.items.filter((entry) => entry.lane === lane).length;
        body = { status: 'active' };
      } else if (path === '/customer-pilot' && method === 'GET') {
        state.legacy.push(`${path}?${url.searchParams}`);
        body = { learning_review: learning, sessions: [], tasks: [], recent_runs: [] };
      } else if (path.startsWith('/customer-pilot') || path.startsWith('/forward-pickups')) {
        state.legacy.push(path);
      } else if (method !== 'GET') {
        state.posts.push({ path, payload: request.postDataJSON?.() ?? null, unexpected: true });
      }
      return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) });
    });
    if (clock) await page.clock.install();
    await page.goto(`${base}/agent-pilot`);
    await page.getByRole('heading', { name: 'Sales & Support', exact: true }).waitFor({ timeout: 60_000 });
    await page.getByRole('region', { name: 'Needs a person' }).getByRole('article').first().waitFor();
    return state;
  }

  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const state = await openDesk(page);
  const queue = page.getByRole('region', { name: 'Needs a person' });
  const article = (title) => queue.getByRole('article', { name: title });
  const refresh = async () => {
    const before = state.deskGets;
    await page.getByRole('button', { name: 'Refresh', exact: true }).click();
    for (let i = 0; i < 100 && state.deskGets === before; i++) await wait(50);
  };

  // Screenshots with realistic data before any mutation.
  await page.getByText('Created order CC-1210 after the advance').waitFor();
  await page.screenshot({ path: `${output}/mira-desk-desktop.png`, fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  await wait(300);
  await page.screenshot({ path: `${output}/mira-desk-mobile.png`, fullPage: true });
  await page.setViewportSize({ width: 1440, height: 900 });

  // Header.
  await page.getByText('CarbonCraft · Mira', { exact: true }).waitFor();
  await page.getByText('What needs a person, and what Mira already handled.', { exact: true }).waitFor();
  const pill = page.locator('header [data-testid="mira-state"]');
  assert.match(await pill.innerText(), /^Mira is\s*Live$/);
  assert.equal(await pill.getAttribute('title'), 'Answering customers normally.');
  assert.match(await page.locator('header').innerText(), /Updated \d+s ago/);
  assert.equal(await page.getByTestId('mira-banner').count(), 0, 'no banner while Mira is live');
  check('header, live state pill with tooltip, updated age, no banner when live');

  // Today strip.
  const today = page.getByRole('region', { name: 'Today' });
  const metric = (label) => today.locator(`[data-metric="${label}"]`);
  assert.match(await metric('Customers talked to').innerText(), /64/);
  assert.match(await metric('Mira replied').innerText(), /318\s*in 18s/);
  assert.match(await metric('Human replies').innerText(), /41/);
  assert.match(await metric('Advance collected').innerText(), /₹1,23,500/);
  assert.match(await metric('Payment requests sent').innerText(), /9/);
  assert.match(await metric('Orders').innerText(), /5/);
  assert.equal(await metric('No reply now').locator('.text-status-urgent').count(), 1, 'unanswered > 0 is red');
  check('today metrics with en-IN rupee grouping, median response and red unanswered count');

  // Lane filter counts and filtering.
  const lanes = [['All', 14], ['Confirm payments', 3], ['Waiting on team', 2], ['No reply yet', 2], ['Paid orders', 3], ['Deadlines & problems', 0], ['Mira needs a decision', 2], ['Leads going cold', 2]];
  for (const [label, count] of lanes) assert.equal(await queue.getByRole('button', { name: `${label} ${count}`, exact: true }).count(), 1, `${label} pill`);
  assert.equal(await queue.getByRole('button', { name: 'All 14', exact: true }).getAttribute('aria-pressed'), 'true');
  assert.match(await queue.getByRole('button', { name: 'Deadlines & problems 0' }).getAttribute('class'), /text-ink-faint/, 'empty lanes are muted');
  assert.equal(await queue.getByRole('article').count(), 14);
  const firstTitles = await queue.getByRole('heading', { level: 3 }).allInnerTexts();
  assert.equal(firstTitles[0], 'Payment screenshot after QR · confirm ₹1,000 advance', 'All is sorted by priority');
  assert.equal(firstTitles[1], 'Says paid by GPay · amount not visible');
  await queue.getByRole('button', { name: 'Confirm payments 3' }).click();
  assert.equal(await queue.getByRole('article').count(), 3);
  assert.equal(await queue.getByRole('article', { name: 'Bulk order of 12 cards needs a price' }).count(), 0);
  await queue.getByRole('button', { name: 'Deadlines & problems 0' }).click();
  await queue.getByText('No deadlines or problems right now.', { exact: true }).waitFor();
  await queue.getByRole('button', { name: 'Confirm payments 3' }).click();
  await queue.getByRole('button', { name: 'All 14' }).click();
  check('lane pills with counts, muted empty lane, priority sort, lane filtering and per-lane empty state');

  // Item content.
  const priya = article('Payment screenshot after QR · confirm ₹1,000 advance');
  const priyaText = await priya.innerText();
  assert.match(priyaText, /Confirm payments/);
  assert.match(priyaText, /Priya Sharma/);
  assert.match(priyaText, /Nobody has checked it against the bank yet\./);
  const quote = priya.getByTestId('mira-says');
  assert.match(await quote.locator('figcaption').innerText(), /^Mira$/i);
  assert.match(await quote.locator('blockquote').innerText(), /ref 4417 8823 9012/);
  assert.equal(await priya.locator('[data-tone]').getAttribute('data-tone'), 'urgent');
  assert.match(await priya.locator('[data-tone]').innerText(), /waiting 4 d 2 h/);
  assert.match(priyaText, /₹3,499/);
  assert.match(priyaText, /Team handling · Sayali/);
  assert.equal(await priya.getByTitle('Leads going cold').count(), 1, 'other signals render as chips');
  assert.equal(await priya.getByRole('link', { name: 'Open chat with Priya Sharma' }).getAttribute('href'), '/inbox?conversation=conv-priya');
  assert.equal(await priya.getByRole('button', { name: 'Return to Mira' }).count(), 0, 'no return action unless offered');
  const arjun = article('Says paid by GPay · amount not visible');
  assert.equal(await arjun.locator('[data-tone]').getAttribute('data-tone'), 'warn');
  assert.match(await arjun.innerText(), /₹2,999/);
  const unknown = article('Payment screenshot to check');
  assert.equal(await unknown.getByRole('link', { name: 'Open chat with •••• 4821' }).getAttribute('href'), '/inbox?conversation=conv-unknown');
  assert.equal(await unknown.locator('[data-tone]').getAttribute('data-tone'), 'calm');
  assert.equal(await unknown.getByTestId('mira-says').count(), 0);
  assert.equal(await unknown.getByRole('button', { name: 'Mark done' }).count(), 0, 'no Mark done without tasks');
  check('item content: customer, title, why, Mira quote, waiting tone, rupee value, handler, signal chips, phone fallback, Open chat href');

  // Mark done: cancel, validation, exact body, refresh.
  await priya.getByRole('button', { name: 'Mark done' }).click();
  await priya.getByRole('button', { name: 'Cancel' }).click();
  assert.equal(await priya.getByLabel('What did you do?').count(), 0);
  await priya.getByRole('button', { name: 'Mark done' }).click();
  await priya.getByLabel('What did you do?').fill('ok');
  assert(await priya.getByRole('button', { name: 'Save' }).isDisabled(), 'notes under 5 characters are rejected');
  const note = 'Confirmed ₹1,000 from Priya in the bank app (ref 4417).';
  await priya.getByLabel('What did you do?').fill(note);
  const getsBeforeResolve = state.deskGets;
  await priya.getByRole('button', { name: 'Save' }).click();
  await queue.getByRole('button', { name: 'Confirm payments 2' }).waitFor();
  assert.equal(await queue.getByRole('article', { name: 'Payment screenshot after QR · confirm ₹1,000 advance' }).count(), 0);
  assert.deepEqual(state.posts.at(-1), { path: '/customer-pilot/desk/tasks/resolve', payload: { task_ids: ['task-p1', 'task-p2'], note } });
  assert(state.deskGets > getsBeforeResolve, 'desk refetched after the write');
  check('Mark done: inline note, cancel, 5-char minimum, exact POST body and refreshed queue');

  // Return to Mira, and the blocked reason instead of the button.
  const kavya = article('Bulk order of 12 cards needs a price');
  await kavya.getByRole('button', { name: 'Return to Mira' }).click();
  await queue.getByRole('button', { name: 'Waiting on team 1' }).waitFor();
  const control = state.posts.at(-1);
  assert.equal(control.path, '/conversations/conv-kavya/mira/control');
  assert.equal(control.payload.action, 'continue');
  assert.match(control.payload.request_key, uuid);
  const rahul = article('Asked to speak to a person');
  assert.equal(await rahul.getByRole('button', { name: 'Return to Mira' }).count(), 0, 'blocked reason replaces the button');
  assert.match(await rahul.getByTestId('continue-blocked').innerText(), /The customer asked for a person\. Mira stays out until they say otherwise\./);
  assert.equal(await article('Delivery to Dubai · no reply for a day').getByRole('button', { name: 'Return to Mira' }).count(), 1);
  check('Return to Mira posts continue with a UUID request key; blocked reason shown instead of the button');

  // Activity, health and learning review.
  const activity = page.getByRole('region', { name: 'What Mira did' });
  await activity.getByText('Last hour', { exact: true }).waitFor();
  assert.equal(await activity.getByText('This entry is older than 24 hours').count(), 0, 'entries older than 24 h are hidden');
  assert.equal(await activity.getByRole('link').first().getAttribute('href'), '/inbox?conversation=activity-0');
  assert.equal(await activity.getByRole('link').count(), 12, 'first 12 entries');
  await activity.getByRole('button', { name: 'Show all 14' }).click();
  assert.equal(await activity.getByRole('link').count(), 14);
  const health = page.getByRole('region', { name: 'Mira health' });
  const healthText = await health.innerText();
  assert.match(healthText, /gpt-6\.1-sol/);
  assert.match(healthText, /5-hour window\s*24% used/);
  assert.match(healthText, /Weekly window\s*61% used/);
  assert.match(healthText, /Failures today\s*2/);
  assert.equal(await health.getByRole('progressbar').count(), 2);
  assert.equal((healthText.match(/Resets /g) || []).length, 2, 'ISO and epoch-second reset times both render');
  await page.getByRole('button', { name: /Learning review/ }).click();
  await page.getByRole('region', { name: 'Learning review', exact: true }).getByText('No review report yet', { exact: true }).waitFor();
  assert.deepEqual(state.legacy, ['/customer-pilot?offset=0&limit=1'], 'only the opened learning review touches the legacy overview');
  check('activity timeline grouping, 24 h window, chat links and show all; health model, quota bars and failures; collapsed learning review');

  // Close stale tasks: two-step confirm.
  const backlog = page.getByRole('region', { name: 'Backlog' });
  assert.match(await backlog.innerText(), /41 old tasks on 23 quiet chats \(oldest 2 Sept\)/);
  await backlog.getByRole('button', { name: 'Close stale tasks' }).click();
  await backlog.getByText('Close 41 tasks older than 7 days?', { exact: true }).waitFor();
  await backlog.getByRole('button', { name: 'Cancel' }).click();
  assert.equal(await backlog.getByText('Close 41 tasks older than 7 days?').count(), 0);
  assert.equal(state.posts.filter((post) => post.path.endsWith('/close-stale')).length, 0, 'cancel does not write');
  await backlog.getByRole('button', { name: 'Close stale tasks' }).click();
  await backlog.getByRole('button', { name: 'Close 41 tasks' }).click();
  await backlog.getByText('Closed 41 tasks.', { exact: true }).waitFor();
  assert.deepEqual(state.posts.at(-1), { path: '/customer-pilot/desk/backlog/close-stale', payload: { older_than_days: 7, note: 'Closed tasks older than 7 days from the Sales & Support backlog.' } });
  assert.equal(await backlog.getByRole('button', { name: 'Close stale tasks' }).count(), 0);
  check('close-stale two-step confirm, cancel without write, exact POST body and result');

  // Limited banner.
  state.desk.mira = { ...state.desk.mira, state: 'limited', detail: 'Usage limit reached on the 5-hour window.', cooldown_until: ahead(90 * MIN) };
  await refresh();
  const banner = page.getByTestId('mira-banner');
  await banner.waitFor();
  assert.match(await banner.innerText(), /Mira is paused by the usage limit until .+\. Customers are not being answered automatically\./);
  assert.match(await pill.innerText(), /^Mira is\s*Limited$/);
  state.desk.mira = { ...state.desk.mira, state: 'offline', detail: 'Worker has not checked in for 12 minutes.', cooldown_until: null };
  await refresh();
  await page.getByText('Mira is offline. Customers are not being answered automatically.', { exact: true }).waitFor();
  state.desk.mira = { ...state.desk.mira, state: 'live', detail: 'Answering customers normally.' };
  await refresh();
  await page.getByTestId('mira-banner').waitFor({ state: 'detached' });
  check('limited and offline banners with impact line; banner removed when live again');

  // Failed refresh pauses every write but keeps Open chat.
  state.failDesk = true;
  await page.getByRole('button', { name: 'Refresh', exact: true }).click();
  await page.getByText('Updates are failing.', { exact: true }).waitFor({ timeout: 15_000 });
  for (const button of await queue.getByRole('button', { name: 'Mark done' }).all()) assert(await button.isDisabled(), 'Mark done disabled while stale');
  for (const button of await queue.getByRole('button', { name: 'Return to Mira' }).all()) assert(await button.isDisabled(), 'Return to Mira disabled while stale');
  assert(await queue.getByRole('link', { name: 'Open chat with Arjun Mehta' }).isVisible());
  state.failDesk = false;
  await refresh();
  await page.getByText('Updates are failing.', { exact: true }).waitFor({ state: 'detached' });
  assert(await article('Says paid by GPay · amount not visible').getByRole('button', { name: 'Mark done' }).isEnabled());
  check('failed refresh shows stale notice and disables writes; recovery re-enables them');

  // Empty states.
  const saved = structuredClone(state.desk);
  state.desk.items = []; state.desk.activity = [];
  for (const lane of Object.keys(state.desk.counts)) state.desk.counts[lane] = 0;
  await refresh();
  await queue.getByText('Nothing needs a person right now.', { exact: true }).waitFor();
  await page.getByRole('region', { name: 'What Mira did' }).getByText('Quiet so far today.', { exact: true }).waitFor();
  await queue.getByRole('button', { name: 'Confirm payments 0' }).click();
  await queue.getByText('No payments waiting. Mira is collecting them.', { exact: true }).waitFor();
  await queue.getByRole('button', { name: 'All 0' }).click();
  state.desk = saved;
  await refresh();
  await queue.getByRole('article').first().waitFor();
  check('empty queue, empty lane and quiet activity states');

  // Mobile: no horizontal overflow, including an open note form.
  await page.setViewportSize({ width: 375, height: 812 });
  await wait(300);
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), 'mobile horizontal overflow');
  await article('Says paid by GPay · amount not visible').getByRole('button', { name: 'Mark done' }).click();
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), 'mobile overflow with note form');
  await page.screenshot({ path: `${output}/mira-desk-mobile-375.png`, fullPage: true });
  check('375 px mobile layout without horizontal overflow');

  assert.equal(state.posts.filter((post) => post.unexpected).length, 0, 'no unexpected writes');
  assert.equal(state.external, 0, 'no external requests');
  assert.deepEqual(state.errors, []);
  await page.close();

  // Data older than 60 s disables writes even without an error (request hung).
  const slow = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const slowState = await openDesk(slow, { clock: true });
  const slowQueue = slow.getByRole('region', { name: 'Needs a person' });
  assert(await slowQueue.getByRole('button', { name: 'Mark done' }).first().isEnabled());
  slowState.hangDesk = true;
  await slow.clock.fastForward(65_000);
  await slow.getByText('This view is out of date.', { exact: true }).waitFor({ timeout: 10_000 });
  assert(await slowQueue.getByRole('button', { name: 'Mark done' }).first().isDisabled(), 'writes disabled after 60 s without fresh data');
  assert(await slow.getByRole('region', { name: 'Backlog' }).getByRole('button', { name: 'Close stale tasks' }).isDisabled());
  for (const route of slowState.hung) await route.fulfill({ json: slowState.desk }).catch(() => {});
  assert.deepEqual(slowState.errors, []);
  await slow.close();
  check('data older than 60 s disables writes');

  console.log(JSON.stringify({ result: 'passed', checks: passed.length, passed, screenshots: output }, null, 1));
} finally { await browser?.close(); server.kill('SIGTERM'); }
