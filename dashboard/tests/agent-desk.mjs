/** Agent desk browser acceptance: synthetic data, no external requests or messages. */
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { mkdir } from 'node:fs/promises';
import { chromium } from 'playwright';
const root = fileURLToPath(new URL('../', import.meta.url));
const base = 'http://127.0.0.1:5194';
const output = process.env.MIRA_TEST_ARTIFACT_DIR || '/opt/carboncraft/output/customer-support-pilot/agent-desk-2026-09-29';
await mkdir(output, { recursive: true, mode: 0o700 });
const server = spawn(process.execPath, ['node_modules/vite/bin/vite.js', '--host', '127.0.0.1', '--port', '5194', '--strictPort'], { cwd: root, env: { ...process.env, VITE_API_URL: `${base}/api/v1/admin` }, stdio: 'ignore' });
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
let browser;
const now = new Date().toISOString();
const pickups = [{ id: 'pickup-one', order_id: 'order-pickup', order_number: 'CC-TEST-PICKUP', customer_name: 'Synthetic pickup customer', phone: '+919000000001', status: 'verify_address', notice_state: null, created_at: now, note: null }];
const task = { id: 'task-one', session_id: 'session-two', kind: 'order_ready', title: 'Paid order ready for review', summary: 'Advance verified. Review the approved design before engraving.', status: 'open', created_at: now, resolution_note: null };
function makeSession(id, name, changes = {}) {
  return { id: `session-${id}`, conversation_id: `conversation-${id}`, status: 'active', owner: 'pilot', updated_at: now,
    summary: 'Customer wants a black and gold metal card with their initials. Prefers self-transfer and asked how to confirm the order.', last_error: null,
    last_inbound_at: now, last_reply_at: now, customer_name: name, phone_masked: '•••• 0000', needs_attention: false, open_task_count: 0,
    lead: { heat: 'hot', intent: 'buying', goal: 'Black and gold metal card with initials', reason: 'Chose a finish and asked for the advance payment link.', next_action: 'Confirm the ₹1,000 advance, then collect delivery and card details.', source: 'model_assessment', updated_at: now },
    last_action: { status: 'sent', reply: 'You can confirm your order with ₹1,000 advance. The balance is due when your card is ready.', created_at: now },
    design_jobs: [{ id: 'design-one', status: 'sent', brief: 'A clean gold monogram on a black metal card.', finish_id: 'black_brass', created_at: now, error: null }],
    orders: [], followups: [
      { id: 'followup-one', due_at: now, created_at: now, status: 'scheduled', purpose: 'silent_welcome', reason: 'Offer help with the selected design if the customer has questions.', expires_at: new Date(Date.now() + 3600000).toISOString() },
      { id: 'followup-accepted', due_at: now, created_at: now, status: 'sent', purpose: 'consideration', reason: 'Answer the remaining design question.', accepted_at: now },
      { id: 'followup-provider-failed', due_at: now, created_at: now, status: 'sent', purpose: 'consideration', reason: 'Answer the remaining design question.', accepted_at: now, terminal_reason: 'provider_delivery_failed' },
      { id: 'followup-delivered', due_at: now, created_at: now, status: 'sent', purpose: 'consideration', reason: 'Help choose a design.', accepted_at: now, delivered_at: now },
      { id: 'followup-skipped', due_at: now, created_at: now, status: 'skipped', purpose: 'silent_welcome', reason: 'Offer help after the greeting.', terminal_reason: 'customer_replied' },
    ], ...changes };
}
const first = makeSession('one', 'Aarav · test customer');
const second = makeSession('two', 'Meera · test customer', { needs_attention: true, open_task_count: 1, owner: 'human', status: 'paused', lead: { heat: 'warm', intent: 'support', goal: 'Confirm delivery details for a paid order', reason: 'Advance verified. Asked for help with the details form.', next_action: 'Check submitted details and confirm the next production step.', source: 'staff_review', updated_at: now }, followups: [], orders: [{ id: 'order-two', order_number: 'CC-TEST-1024', status: 'confirmed', payment_status: 'advance_paid', amount_inr: '3499', advance_paid_inr: '1000', balance_paid_inr: '0', payment_verified: true, address_received: true, details_received: false, needs_review: true }] });
const third = makeSession('three', 'Rohan · test customer', { lead: { heat: 'cold', intent: 'browsing', goal: 'Explore metal card designs', reason: 'Browsing examples with no stated buying timeline.', next_action: 'Wait for the customer to choose a design.', source: 'model_assessment', updated_at: now }, design_jobs: [], followups: [] });
const data = { enabled: true, configured: true, recipient_masked: '•••• 0000', model: 'gpt-6-astra', subscription_tier: 'pro_20x', mode: 'production', real_payments: true, native_payment_ready: true, payment_ready: true, payment_mechanism: 'hosted_link', sessions: [first, second, third], tasks: [task], recent_runs: [{ id: 'run-one', session_id: first.id, status: 'sent', created_at: now, reply: first.last_action.reply, quote: { currency: 'INR', total_paise: 299900, pay_now_paise: 100000 }, metrics: { input_tokens: 14868, output_tokens: 229 }, designs: [], tasks: [], error: null, latency_ms: 8800 }], total_sessions: 3, offset: 0, limit: 100,
  learning_review: { enabled: true, cadence: 'Every 3 days for 2 weeks, then weekly', next_due_at: now, runtime_version: 'learning-test-v1', automatic_publication: false, last_review: null },
  usage_today: { runs: 42, measured_runs: 40, input_tokens: 594720, cached_input_tokens: 438272, output_tokens: 9160, failed_runs: 1, average_latency_ms: 8800, since: now, sample_capped: false },
  attempt_usage_today: { attempts: 7, measured_attempts: 5, reported_attempts: 6, unreported_attempts: 1,
    input_tokens: 60000, cached_input_tokens: 35000, output_tokens: 1400, reasoning_output_tokens: 0,
    image_attachments: 2, since: now, sample_capped: false, scope: 'service_attempts_only',
    legacy_usage_overlaps: true, subscription_billing_conversion_known: false,
    by_workload: {
      chat: { attempts: 4, measured_attempts: 4, input_tokens: 40000, cached_input_tokens: 30000, output_tokens: 1000 },
      founder: { attempts: 1, measured_attempts: 1, input_tokens: 20000, cached_input_tokens: 5000, output_tokens: 400 },
      design: { attempts: 2, measured_attempts: 0, input_tokens: 0, cached_input_tokens: 0, output_tokens: 0 },
    }, by_model: { 'gpt-6-astra': { attempts: 7, measured_attempts: 5, input_tokens: 60000, cached_input_tokens: 35000, output_tokens: 1400 } } },
  runtime_health: { state: 'ready' , updated_at: now, quota: { primary: { used_percent: 24, window_minutes: 300, resets_at: Math.floor(Date.now()/1000) + 7200 }, secondary: { used_percent: 18, window_minutes: 10080, resets_at: Math.floor(Date.now()/1000) + 86400 } } } };
try {
  for (let i = 0; i < 160; i++) { try { if ((await fetch(base)).ok) break; } catch {} await wait(100); }
  browser = await chromium.launch({ headless: true, args: ['--no-sandbox', '--remote-debugging-port=9224'] });
  const page = await browser.newPage({ viewport: { width: 1512, height: 1100 } });
  const errors = [], posts = [];
  let fail = false;
  let failWaiting = false;
  const waiting = { enabled: true, limit: 100, items: [{ conversation_id: 'waiting-test', customer_name: 'Waiting test customer', owner: 'human', session_status: 'paused', assigned_to: 'Sayali', last_inbound_at: now, needs_attention: true,
    handling: { enabled: true, mode: 'human_only', reason: 'Customer requested a callback', human_until: null, rescue_due_at: null, activity_until: null, waiting_since: now } }] };
  page.on('pageerror', (e) => errors.push(e.message));
  await page.routeWebSocket(/.*/, () => {});
  await page.route('**/*', async (route) => {
    const url = new URL(route.request().url());
    if (url.origin !== base) return route.abort();
    if (!url.pathname.includes('/api/')) return route.continue();
    const path = url.pathname.split('/admin').pop();
    const method = route.request().method();
    let body = {};
    let status = 200;
    if (path === '/auth/refresh') body = { agent: { id: 'test-admin', name: 'Test admin', role: 'admin', is_active: true } };
    else if (path === '/brands') body = { brands: [{ id: 'brand-test', slug: 'carboncraft', name: 'CarbonCraft', color: '#333' }] };
    else if (path === '/auth/agents') body = { agents: [] };
    else if (path === '/customer-pilot/pickups' && method === 'GET') body = pickups;
    else if (path === '/customer-pilot/handback-waiting' && method === 'GET') { body = waiting; if (failWaiting) status = 503; }
    else if (path === '/customer-pilot' && method === 'GET') { body = data; if (fail) status = 503; }
    else if (path.startsWith('/customer-pilot/') && method === 'POST') {
      const payload = route.request().postDataJSON();
      posts.push({ path, payload });
      if (path === '/customer-pilot/pickups/pickup-one') { pickups[0].status = payload.action === 'verify_address' ? 'ready_for_booking' : 'completed'; pickups[0].note = payload.note; if (payload.action === 'complete') pickups.length = 0; }
      if (path.endsWith('/control')) { first.owner = payload.action === 'pause' ? 'human' : 'pilot'; first.status = payload.action === 'pause' ? 'paused' : 'active'; }
      if (path.endsWith('/lead')) first.lead = { ...first.lead, ...payload, source: 'staff_review' };
      if (path.endsWith('/resolve')) { task.status = 'resolved'; task.resolution_note = payload.note; second.open_task_count = 0; }
      if (path.endsWith('/cancel')) first.followups[0].status = 'cancelled';
    }
    return route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
  });
  await page.goto(`${base}/agent-pilot`);
  await page.getByRole('heading', { name: 'Sales & Support', exact: true }).waitFor();
  await page.getByRole('heading', { name: 'Aarav · test customer' }).waitFor();
  const waitingDesk = page.getByRole('region', { name: 'Waiting with team', exact: false });
  await waitingDesk.getByText('Human only · Customer requested a callback', { exact: true }).waitFor();
  await waitingDesk.getByText('Team owner: Sayali', { exact: false }).waitFor();
  assert.equal(await waitingDesk.getByRole('link', { name: 'Open chat with Waiting test customer' }).getAttribute('href'), '/inbox?conversation=waiting-test');
  assert.equal(posts.length, 0, 'the waiting desk is read-only');
  failWaiting = true;
  await waitingDesk.getByRole('button', { name: 'Refresh waiting chats' }).click();
  await waitingDesk.getByRole('alert').waitFor();
  assert.equal(await waitingDesk.getByRole('link').count(), 0, 'stale waiting records must not appear current after a failed refresh');
  failWaiting = false; waiting.enabled = false;
  await waitingDesk.getByRole('button', { name: 'Refresh waiting chats' }).click();
  await waitingDesk.getByText('Automatic handback is not enabled. Waiting chats still need team review.', { exact: true }).waitFor();
  waiting.enabled = true;
  await waitingDesk.getByRole('button', { name: 'Refresh waiting chats' }).click();
  assert.equal(await page.getByText('Payment setup incomplete').count(), 0);
  assert.equal(await page.getByText('Real payments · payment links ready').count(), 1);
  await page.getByRole('region', { name: 'Capacity & usage today', exact: false }).getByText('Scheduled learning-review tokens are shown separately below.', { exact: false }).waitFor();
  const learning = page.getByRole('region', { name: 'Learning review', exact: true });
  await learning.getByText('No review report yet', { exact: true }).waitFor();
  await learning.getByText('Every 3 days for 2 weeks, then weekly', { exact: true }).waitFor();
  assert.equal(posts.length, 0);
  data.learning_review.last_review = { id: 'private-report-id', status: 'review_pending', window_start: now, window_end: now,
    counts: { sessions_sampled: 24, mira_runs: 48, staff_entries: 8, human_continuations: 3, successful_orders: 4, failed_runs: 1 },
    candidates: [{ kind: 'staff_correction', label: 'Staff corrections to review', count: 3, evidence: [{ session_id: 'private-evidence-session-id', conversation_id: 'conversation-one', entry_id: 'private-entry-id' }, { conversation_id: 'conversation-one', entry_id: 'another-private-entry' }] }],
    coverage: { session_cap: 1000, session_sample_capped: true, record_caps: { runs: false, entries: true }, older_history_omitted: true, founder_and_excluded_tests_omitted: true } };
  await page.getByRole('button', { name: 'Refresh', exact: true }).click();
  await learning.getByText('Evidence ready for review', { exact: true }).waitFor();
  await learning.getByText('Review evidence', { exact: true }).click();
  await learning.getByText('Conversations sampled', { exact: true }).waitFor();
  await learning.getByText('Staff corrections to review', { exact: true }).waitFor();
  await learning.getByText('Sample capped.', { exact: false }).waitFor();await learning.getByText('Older history is not included.', { exact: false }).waitFor();
  assert.equal(await learning.getByRole('link', { name: 'Staff corrections to review: review chat 1' }).getAttribute('href'), '/inbox?conversation=conversation-one');
  assert.equal(await learning.getByRole('link').count(), 1, 'duplicate evidence in one chat needs only one link');
  await learning.getByText('Reports need review; they do not change Mira’s knowledge automatically.', { exact: true }).waitFor();
  assert.equal(await learning.getByRole('button').count(), 0, 'report review must not expose an automatic publish action');
  assert.equal((await learning.innerText()).includes('private-evidence-session-id'), false, 'private evidence IDs must not leak into the card');
  assert.equal(posts.length, 0, 'reading evidence must not mutate knowledge or send messages');
  await learning.screenshot({ path: `${output}/learning-review.png` });
  const analysis = learning.getByRole('region', { name: 'Conversation analysis', exact: true }).first();
  const setAnalysis = async value => {
    data.learning_review.last_review.analysis = { attempts: 0, attempt_usage: [], automatic_publication: false, ...value };
    await page.getByRole('button', { name: 'Refresh', exact: true }).click();
  };
  await setAnalysis({ status: 'queued' });
  await analysis.getByText('Analysis queued', { exact: true }).waitFor();
  assert.equal(await analysis.getByText('Read findings and proposed lessons', { exact: true }).count(), 0);
  await setAnalysis({ status: 'running', attempts: 1 });
  await analysis.getByText('Review in progress', { exact: true }).waitFor();
  await analysis.getByText('Token usage not measured', { exact: false }).waitFor();
  await analysis.getByText('1 attempt has no complete token reading', { exact: false }).waitFor();
  await setAnalysis({ status: 'retry_wait', attempts: 1, retry_at: now,
    attempt_usage: [{ attempt: 1, outcome: 'invalid_result', model: 'gpt-6-astra', reported: true, metrics: { input_tokens: 4000, output_tokens: 200 } }] });
  await analysis.getByText('Retry scheduled', { exact: true }).waitFor();
  await analysis.getByText('Next attempt:', { exact: false }).waitFor();
  await setAnalysis({ status: 'failed', attempts: 2, attempt_usage: [
    { attempt: 1, outcome: 'invalid_result', model: 'gpt-6-astra', reported: true, metrics: { input_tokens: 4000, output_tokens: 200 } },
    { attempt: 2, outcome: 'timeout', model: 'gpt-6-astra', reported: false, metrics: {} },
  ] });
  await analysis.getByText('Analysis failed', { exact: true }).waitFor();
  await analysis.getByText('The review could not finish. No lessons were published.', { exact: true }).waitFor();
  await analysis.getByText('4,000 input / 200 output tokens measured', { exact: false }).waitFor();
  await analysis.getByText('1 attempt has no complete token reading', { exact: false }).waitFor();
  await setAnalysis({ status: 'deferred', reason: 'usage_limit' });
  await analysis.getByText('Analysis deferred', { exact: true }).waitFor();
  assert.equal(await analysis.getByText('Read findings and proposed lessons', { exact: true }).count(), 0);
  await setAnalysis({ status: 'no_evidence' });
  await analysis.getByText('Not enough evidence', { exact: true }).waitFor();
  await setAnalysis({ status: 'ready', attempts: 2, model: 'gpt-6-astra', finished_at: now,
    coverage: { eligible_case_pool: 24, cases_sampled: 2, pool_capped: true, max_cases: 12, prompt_chars: 5400,
      redacted: true, text_only: true, case_char_limit: 3800 },
    cases: [{ alias: 'C01', conversation_id: 'conversation-one', categories: ['conversation'], truncated: false },
      { alias: 'C02', conversation_id: 'conversation-two', categories: ['knowledge_gap'], truncated: true }],
    attempt_usage: [
      { attempt: 1, outcome: 'invalid_result', model: 'gpt-6-astra', reported: true, metrics: { input_tokens: 4000, output_tokens: 200 } },
      { attempt: 2, outcome: 'ready', model: 'gpt-6-astra', reported: true, metrics: { input_tokens: 5000, output_tokens: 800, cached_input_tokens: 3200 } },
    ],
    result: { summary: 'Direct payment requests should move to the reviewed payment action once terms are clear.',
      findings: [{ category: 'conversation', case_aliases: ['C01'], diagnosis: 'An accepted offer was followed by another confirmation question.', evidence: 'The customer had already asked for the request.' },
        { category: 'knowledge_gap', case_aliases: ['C02', 'C99'], diagnosis: 'An unusual finish question still needs an approved answer.', evidence: 'The sampled conversation ended with a team question.' }],
      lesson_candidates: [{ case_aliases: ['C01'], lesson: 'Use the customer’s existing acceptance.', applies_when: 'The current offer and customer request agree.',
        counterexample: 'The customer changes service or price.', evaluation_scenario: 'Check a payment request with an unchanged quote and a changed quote.' }],
      questions: [{ case_aliases: ['C02'], question: 'Which finish limitation should the team confirm?' }],
      limitations: ['A small text sample cannot establish overall conversion performance.'] } });
  await analysis.getByText('Analysis ready for review', { exact: true }).waitFor();
  assert.equal(await analysis.getByText('Use the customer’s existing acceptance.', { exact: true }).isVisible(), false, 'written analysis starts collapsed');
  await learning.getByText('Review evidence', { exact: true }).click();
  await learning.screenshot({ path: `${output}/learning-analysis-collapsed.png` });
  await analysis.getByText('Read findings and proposed lessons', { exact: true }).click();
  await analysis.getByText('Proposed lessons · not published', { exact: true }).waitFor();
  await analysis.getByText('The customer changes service or price.', { exact: true }).waitFor();
  await analysis.getByText('Check a payment request with an unchanged quote and a changed quote.', { exact: true }).waitFor();
  await analysis.getByText('Which finish limitation should the team confirm?', { exact: true }).waitFor();
  await analysis.getByText('9,000 input / 1,000 output tokens measured', { exact: true }).waitFor();
  await analysis.getByText('Text only; images were not reviewed.', { exact: false }).waitFor();
  await analysis.getByText('Some chat excerpts were shortened.', { exact: false }).waitFor();
  assert.equal(await analysis.getByRole('link', { name: 'Review source C01', exact: true }).first().getAttribute('href'), '/inbox?conversation=conversation-one');
  assert.equal(await analysis.getByRole('link', { name: 'Review source C99', exact: true }).count(), 0, 'unknown case aliases must not invent source links');
  await analysis.getByText('Attempt details', { exact: true }).click();
  await analysis.getByText('3,200 input tokens cached (included in input)', { exact: false }).waitFor();
  assert.equal(await analysis.getByRole('button').count(), 0, 'no automatic lesson publication or customer action');
  assert.equal(posts.length, 0, 'analysis review does not call mutation endpoints');
  await learning.screenshot({ path: `${output}/learning-analysis.png` });
  data.learning_review.analysis_history = [
    { id: 'private-old-report', window_start: '2026-09-25T00:00:00Z', window_end: '2026-09-28T00:00:00Z',
      analysis: { ...structuredClone(data.learning_review.last_review.analysis),
        cases: [{ alias: 'C01', conversation_id: 'older-conversation', categories: ['conversation'], truncated: false }] } },
    { id: 'private-failed-report', window_start: '2026-09-22T00:00:00Z', window_end: '2026-09-25T00:00:00Z',
      analysis: { status: 'failed', attempts: 2, attempt_usage: [], automatic_publication: false } },
  ];
  await page.getByRole('button', { name: 'Refresh', exact: true }).click();
  const history = learning.getByRole('region', { name: 'Previous conversation reviews', includeHidden: true });
  assert.equal(await history.isVisible(), false, 'older reviews start collapsed');
  await learning.getByText('Previous reviews (2)', { exact: true }).click();
  const oldReady = history.getByRole('article').first();
  const oldFailed = history.getByRole('article').nth(1);
  await oldReady.getByText('Analysis ready for review', { exact: true }).waitFor();
  await oldFailed.getByText('Analysis failed', { exact: true }).waitFor();
  await oldFailed.getByText('2 attempts have no complete token reading', { exact: false }).waitFor();
  assert.match(await oldReady.getByRole('heading').first().innerText(), /25 Sept.*28 Sept.*IST/);
  await oldReady.getByText('Read findings and proposed lessons', { exact: true }).click();
  assert.equal(await oldReady.getByRole('link', { name: 'Review source C01', exact: true }).first().getAttribute('href'), '/inbox?conversation=older-conversation', 'case aliases must resolve within their own report');
  assert.equal(await oldReady.getByRole('link', { name: 'Review source C02', exact: true }).count(), 0, 'older reports must not inherit current case mappings');
  assert.equal((await history.innerText()).includes('private-old-report'), false, 'private report IDs should not be displayed');
  assert.equal(posts.length, 0, 'reading older reviews must remain read-only');
  await history.screenshot({ path: `${output}/learning-analysis-history.png` });
  await learning.getByText('Previous reviews (2)', { exact: true }).click();
  data.learning_review.enabled = false;
  await page.getByRole('button', { name: 'Refresh', exact: true }).click();await learning.getByText('Scheduled reviews are paused.', { exact: true }).waitFor();
  assert.equal(await learning.getByText('Next review:', { exact: false }).count(), 0);
  data.learning_review.enabled = true;
  await page.getByRole('button', { name: 'Refresh', exact: true }).click();await learning.getByText('Every 3 days for 2 weeks, then weekly', { exact: true }).waitFor();
  const attemptUsage = page.getByRole('region', { name: 'Where service usage goes' });
  await attemptUsage.getByText('5 measured of 7 attempts', { exact: true }).waitFor();
  const customerUsage = attemptUsage.getByRole('article').filter({ has: page.getByRole('heading', { name: 'Customer chats', exact: true }) });
  assert.equal(await customerUsage.getByText('40,000', { exact: true }).count(), 1);
  assert.equal(await customerUsage.getByText('30,000', { exact: true }).count(), 1);
  assert.equal(await customerUsage.getByText('1,000', { exact: true }).count(), 1);
  const founderUsage = attemptUsage.getByRole('article').filter({ has: page.getByRole('heading', { name: 'Founder tests', exact: true }) });
  assert.equal(await founderUsage.getByText('20,000', { exact: true }).count(), 1);
  const designUsage = attemptUsage.getByRole('article').filter({ has: page.getByRole('heading', { name: 'Design generation', exact: true }) });
  assert.equal(await designUsage.getByText('Not measured', { exact: true }).count(), 3, 'unknown design usage must not appear as zero');
  assert.equal(await designUsage.getByText('2 without a token reading', { exact: true }).count(), 1);
  assert.equal(await attemptUsage.getByText('2 attempts have unknown token usage, including 1 awaiting a report. Unknown does not mean zero.', { exact: true }).count(), 1);
  assert.equal(await attemptUsage.getByText('These figures overlap the totals above; do not add them together.', { exact: false }).count(), 1);
  assert.equal(await attemptUsage.getByText('Cached input is included in input tokens.', { exact: false }).count(), 1);
  await attemptUsage.screenshot({ path: `${output}/desktop-attempt-usage.png` });
  await page.screenshot({ path: `${output}/desktop-overview.png`, fullPage: true });
  await page.getByRole('button', { name: /^Needs attention/ }).click();
  await page.getByRole('heading', { name: 'Meera · test customer' }).waitFor();
  assert.equal(await page.getByRole('link', { name: 'CC-TEST-1024' }).getAttribute('href'), '/orders?order=order-two');
  await page.screenshot({ path: `${output}/desktop-paid-review.png`, fullPage: true });
  await page.getByRole('button', { name: 'Staff tasks (1)' }).click();
  await page.getByText('Record staff outcome', { exact: true }).click();
  await page.getByLabel('Outcome for Paid order ready for review').fill('Reviewed the submitted details. Ready for design approval.');
  await page.getByRole('button', { name: 'Mark resolved' }).click();
  await page.getByText('Outcome: Reviewed the submitted details. Ready for design approval.').waitFor();
  await page.getByRole('button', { name: /^Conversations/ }).click();
  await page.getByRole('button', { name: /Aarav · test customer/ }).click();
  await page.getByText('Review lead assessment', { exact: true }).click();
  await page.getByLabel('Lead heat', { exact: true }).selectOption('warm');
  await page.getByLabel('Reason for your review').fill('Customer said they will decide next week.');
  await page.getByRole('button', { name: 'Save review' }).click();
  await page.getByText('Staff review saved.').waitFor();
  const followupPlan = page.getByRole('region', { name: 'Follow-up plan' });
  await followupPlan.getByText('Reconnect after greeting', { exact: true }).first().waitFor();
  await followupPlan.getByText('Other follow-ups (4)', { exact: true }).click();
  await followupPlan.getByText('Accepted · delivery unconfirmed', { exact: true }).waitFor();
  await followupPlan.locator('[data-followup-id="followup-provider-failed"]').getByText('Not delivered', { exact: true }).waitFor();
  assert.equal(await followupPlan.locator('[data-followup-id="followup-provider-failed"]').getByText('Accepted · delivery unconfirmed', { exact: true }).count(), 0);
  await followupPlan.getByText('Delivered', { exact: true }).waitFor();
  await followupPlan.getByText('Reason: customer replied', { exact: true }).waitFor();
  assert.equal(await followupPlan.getByRole('button', { name: 'Cancel follow-up' }).count(), 1);
  await followupPlan.getByRole('button', { name: 'Cancel follow-up' }).click();
  await followupPlan.getByText('Cancelled', { exact: true }).waitFor();
  assert.equal(first.owner, 'pilot', 'cancelling a plan must not take over or resume the chat');
  assert.equal(posts.filter(post => post.path.endsWith('/control')).length, 0);
  await page.getByRole('button', { name: 'Take over', exact: true }).click();
  await page.getByRole('button', { name: 'Resume Mira' }).waitFor();
  assert.equal(posts.length, 4);
  assert.deepEqual(posts[1].payload, { heat: 'warm', intent: 'buying', reason: 'Customer said they will decide next week.' });
  const pickupPanel = page.getByRole('region', { name: 'Pickup requests' });
  await pickupPanel.getByText('Call to verify address', { exact: true }).waitFor();
  assert.equal(await pickupPanel.getByRole('link', { name: 'CC-TEST-PICKUP' }).getAttribute('href'), '/orders?order=order-pickup');
  await pickupPanel.getByLabel('Pickup update for CC-TEST-PICKUP').fill('Called and verified the saved pickup address.');
  await pickupPanel.getByRole('button', { name: 'Address verified', exact: true }).click();
  await pickupPanel.getByText('Ready for pickup booking', { exact: true }).waitFor();
  await pickupPanel.screenshot({ path: `${output}/pickup-queue.png` });
  await pickupPanel.getByLabel('Pickup update for CC-TEST-PICKUP').fill('Booked with synthetic courier reference TEST-123.');
  await pickupPanel.getByRole('button', { name: 'Record booking', exact: true }).click();
  await pickupPanel.getByText('No pickup requests need action.').waitFor();
  await page.getByRole('button', { name: 'Reply history' }).click();
  await page.getByText('Quote, actions and recorded usage').click();
  await page.getByText('₹2,999', { exact: true }).waitFor();
  await page.getByLabel('Search conversations').fill('unmatched');
  await page.getByText('No matching conversations').waitFor();
  await page.getByLabel('Search conversations').fill('');
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole('button', { name: /Aarav · test customer/ }).click();
  await page.screenshot({ path: `${output}/mobile-overview.png`, fullPage: true });
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), 'mobile horizontal overflow');
  await attemptUsage.screenshot({ path: `${output}/mobile-attempt-usage.png` });
  assert(await attemptUsage.evaluate((element) => element.scrollWidth <= element.clientWidth), 'attempt accounting mobile overflow');
  await learning.screenshot({ path: `${output}/learning-review-mobile.png` });
  assert(await learning.evaluate(element => element.scrollWidth <= element.clientWidth), 'learning review mobile overflow');
  await page.setViewportSize({ width: 1512, height: 1100 });
  const fallback = makeSession('fallback', 'Existing flow · test customer', { owner: 'legacy', status: 'fallback', last_error: 'subscription_usage_fallback', followups: [], design_jobs: [] });
  data.sessions.push(fallback);
  data.total_sessions = 4;
  data.runtime_health.state = 'usage_limit';
  data.runtime_health.cooldown_until = Math.floor(Date.now() / 1000) + 1800;
  data.runtime_health.quota.primary.used_percent = 100;
  await page.getByRole('button', { name: 'Refresh', exact: true }).click();
  await page.getByRole('button', { name: /Existing flow · test customer/ }).click();
  await page.getByText('Existing flow active', { exact: true }).waitFor();
  await page.getByText('Pro · 20× confirmed', { exact: true }).waitFor();
  assert.equal(await page.getByRole('alert').count(), 0, 'normal quota fallback is informational, not a scary error');
  assert.equal(await page.getByRole('button', { name: 'Resume Mira' }).count(), 0, 'legacy ownership must not permit a manual AI resume');
  assert(await page.getByRole('button', { name: 'Take over', exact: true }).isEnabled(), 'staff can take over fallback chat');
  await page.screenshot({ path: `${output}/desktop-quota-fallback.png`, fullPage: true });
  await page.getByRole('button', { name: /^Needs attention/ }).click();
  assert.equal(await page.getByRole('button', { name: /Existing flow · test customer/ }).count(), 0, 'normal fallback does not count as staff attention');
  await page.getByRole('button', { name: /^Conversations/ }).click();
  await page.getByRole('button', { name: /Aarav · test customer/ }).click();
  assert(await page.getByRole('button', { name: 'Resume Mira' }).isDisabled(), 'quota-blocked human chat cannot resume AI');
  fail = true;
  await page.getByRole('button', { name: 'Refresh', exact: true }).click();
  await page.getByText('Updates are unavailable.', { exact: false }).waitFor({ timeout: 15000 });
  assert(await page.getByRole('button', { name: 'Resume Mira' }).isDisabled(), 'stale state must disable ownership action');
  assert.deepEqual(errors, []);
  console.log(JSON.stringify({ passed: ['learning review cadence, empty report, evidence links, coverage limits and no implicit publication', 'learning review paused scheduling and mobile layout', 'analysis queued, running, retry, failed, deferred and no-evidence states', 'analysis findings, unpublished lessons, questions and scoped source links', 'analysis measured token subtotal and incomplete attempt readings', 'analysis text-only coverage and desktop/mobile no overflow', 'pickup address verification and booking distinction', 'pickup order navigation and recorded staff outcome', 'desktop and mobile layout', 'separate workload usage and cached subset', 'unknown image usage never displayed as zero', 'overlap and attribution disclaimers', 'attempt accounting mobile no overflow', 'hosted readiness', 'attention queue and order link', 'task resolution', 'staff lead review', 'follow-up acceptance vs delivery and skip reason', 'follow-up cancellation preserves ownership', 'ownership controls', 'reply audit', 'search empty state', 'stale data disables controls', 'quota fallback ownership and attention', 'confirmed 20x tier independent of quota', 'quota blocks manual AI resume', 'no page errors or external requests'], screenshots: output }));
  if (process.env.MIRA_KEEP_OPEN === '1') { console.log('Agent desk ready for inspection on CDP 9224'); await new Promise(resolve => process.on('SIGTERM', resolve)); }
} finally { await browser?.close(); server.kill('SIGTERM'); }
