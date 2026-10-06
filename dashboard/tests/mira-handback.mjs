/** Automatic handback controls and foreground activity. All customer traffic is mocked. */
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { mkdir } from 'node:fs/promises';
import { chromium } from 'playwright';

const root = fileURLToPath(new URL('../', import.meta.url));
const base = 'http://127.0.0.1:5193';
const server = spawn(process.execPath, ['node_modules/vite/bin/vite.js', '--host', '127.0.0.1', '--port', '5193', '--strictPort'], {
  cwd: root, env: { ...process.env, VITE_API_URL: `${base}/api/v1/admin` }, stdio: 'ignore',
});
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
let browser;
try {
  for (let i = 0; i < 100; i++) { try { if ((await fetch(base)).ok) break; } catch {} await delay(100); }
  browser = await chromium.launch({ headless: true, args: ['--no-sandbox'] });
  const page = await browser.newPage({ viewport: { width: 1512, height: 982 } });
  const writes = [], errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.routeWebSocket(/.*/, () => {});
  const now = () => new Date().toISOString();
  const after = seconds => new Date(Date.now() + seconds * 1000).toISOString();
  const brand = { id: 'brand-test', slug: 'carboncraft', name: 'CarbonCraft' };
  const actor = { id: 'actor-test', name: 'Sayali', role: 'admin', is_active: true };
  const conv = { id: 'chat-test', customer: { id: 'customer-test', name: 'Synthetic customer', phone: 'Synthetic phone', lead_status: 'new_lead' },
    brand, channel: 'whatsapp', status: 'active', tags: [], created_at: now(), last_customer_message_at: now(), assigned_to_id: actor.id };
  const handling = { enabled: true, mode: 'auto', reason: null, human_until: null, rescue_due_at: null, activity_until: null, waiting_since: null };
  const state = { session_id: 'session-test', owner: 'pilot', status: 'active', summary: '', summary_at: null, last_inbound_at: now(),
    can_edit: true, can_verify_payment: true, window_open: true, runtime_ready: true, last_error: null,
    guidance: [], tasks: [], orders: [], entries: [], actions: [], handling };
  let failActivity = false, failHold = false;
  await page.route('**/*', async route => {
    const req = route.request(), u = new URL(req.url());
    if (u.origin !== base) return route.abort();
    if (!u.pathname.startsWith('/api/v1/admin/')) return route.continue();
    const p = u.pathname.slice('/api/v1/admin'.length);
    let data = {};
    if (req.method() === 'POST' && p !== '/auth/refresh') writes.push({ path: p, body: req.postDataJSON() });
    if (p === '/auth/refresh') data = { agent: actor };
    else if (p === '/auth/agents') data = { agents: [actor] };
    else if (p === '/brands') data = { brands: [brand] };
    else if (p === '/conversations/counts') data = { all: 1, mine: 1, unassigned: 0, ad_slugs: [] };
    else if (p === '/conversations') data = { items: [conv], total: 1, page: 1, total_pages: 1 };
    else if (p === '/conversations/chat-test') data = conv;
    else if (p.endsWith('/mira')) data = state;
    else if (p.endsWith('/mira/handler')) data = { state: state.owner === 'pilot' ? 'mira' : 'human', label: state.owner === 'pilot' ? 'Mira handling' : 'Human handling',
      detail: 'Server-authoritative handling', assigned_to: actor.name, needs_attention: false, checked_at: now(), handling };
    else if (p.endsWith('/mira/control')) {
      const body = req.postDataJSON();
      if (body.action === 'hold' && failHold) return route.fulfill({ status: 409, json: { detail: 'The chat changed. Refresh before setting a hold.' } });
      state.owner = body.action === 'continue' ? 'pilot' : 'human';
      state.status = body.action === 'continue' ? 'active' : 'paused';
      handling.mode = body.action === 'continue' ? 'auto' : body.action === 'hold' ? 'human_only' : 'temporary';
      handling.reason = body.reason || null;
      handling.human_until = body.action === 'pause' ? after(900) : null;
      handling.waiting_since = body.action === 'pause' ? now() : null;
      handling.rescue_due_at = body.action === 'pause' ? after(120) : null;
      handling.activity_until = null;
      data = { status: state.status };
    } else if (p.endsWith('/mira/activity')) {
      if (failActivity) return route.fulfill({ status: 503, json: { detail: 'Temporarily unavailable' } });
      if (handling.mode === 'temporary') { handling.activity_until = after(30); handling.human_until = after(900); handling.rescue_due_at = after(120); }
      data = { handling };
    } else if (p.endsWith('/messages')) data = { items: [{ id: 'msg-test', conversation_id: conv.id, sender_type: 'customer', message_type: 'text', content: 'Can I pay now?', created_at: now() }], total: 1, page: 1, total_pages: 1 };
    else if (p.endsWith('/tags')) data = { tags: [] };
    else if (p.includes('quick-replies')) data = { categories: {}, replies: [] };
    return route.fulfill({ json: data });
  });
  const button = name => page.getByRole('button', { name, exact: true });
  const panel = () => page.locator('aside').filter({ has: page.getByRole('heading', { name: 'Work with Mira', exact: true }) });
  const open = async () => { await button('Work with Mira').click(); await button('Take over').or(button('Continue')).waitFor(); };
  const activityCount = () => writes.filter(write => write.path.endsWith('/activity')).length;
  const composer = page.getByPlaceholder('Type a message... (Shift+Enter for new line)');
  await page.goto(`${base}/inbox/carboncraft?conversation=chat-test`);
  await page.getByTestId('conversation-handler').getByText('Team owner: Sayali', { exact: true }).waitFor();
  await open();
  assert.equal(writes.length, 0, 'opening inbox/panel must never change ownership or signal activity');
  await page.getByLabel('Private instruction to Mira').fill('Help me with this customer.');
  assert.equal(activityCount(), 0, 'private coaching is not customer-composer activity');
  await composer.fill('A draft alone should not take over.');
  assert.equal(activityCount(), 0, 'drafting while Mira owns the chat must not claim it');
  await composer.fill('');
  await button('Take over').click();
  await panel().getByText(/Customer waiting · Mira picks up in/).waitFor();
  assert.equal(handling.mode, 'temporary');
  assert.equal(writes.filter(write => write.path.endsWith('/control')).length, 1);
  assert.equal(conv.assigned_to_id, actor.id, 'accountable teammate remains assigned');
  // Only genuine foreground editing extends temporary human work.
  await composer.focus();
  await delay(200);
  assert.equal(activityCount(), 0, 'focus alone is not work');
  await composer.evaluate(element => { element.value = 'Synthetic event'; element.dispatchEvent(new Event('input', { bubbles: true })); });
  assert.equal(activityCount(), 0, 'scripted input is not genuine work');
  await page.evaluate(() => Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'hidden' }));
  await composer.fill('Background input');
  assert.equal(activityCount(), 0, 'hidden tabs cannot prolong ownership');
  await page.evaluate(() => { delete document.visibilityState; Object.defineProperty(document, 'hasFocus', { configurable: true, value: () => false }); });
  await composer.fill('Unfocused input');
  assert.equal(activityCount(), 0, 'unfocused windows cannot prolong ownership');
  await page.evaluate(() => { delete document.hasFocus; });
  await composer.fill('I am checking your order.');
  await page.waitForFunction(() => document.querySelector('[data-testid="mira-handling-notice"]')?.textContent.includes('Human is working'));
  assert.equal(activityCount(), 1);
  assert.deepEqual(writes.find(write => write.path.endsWith('/activity')).body, {}, 'no text or keystrokes leave the client');
  await composer.pressSequentially(' Please wait.');
  assert.equal(activityCount(), 1, 'rapid input is throttled');
  await delay(10500);
  assert.equal(activityCount(), 1, 'an idle open composer must not send keepalives');
  await Promise.all([page.waitForResponse(response => response.url().endsWith('/activity')), composer.pressSequentially(' Thanks.')]);
  assert.equal(activityCount(), 2, 'fresh genuine input can extend after the throttle');
  // An explicit human-only hold requires a meaningful reason and is visible in the inbox.
  await button('Keep with human').click();
  assert(await button('Save human hold').isDisabled());
  await page.getByLabel('Reason to keep with human').fill('Customer asked to speak to Sayali about a damaged card.');
  failHold = true;
  await button('Save human hold').click();
  await page.getByRole('alert').getByText('The chat changed. Refresh before setting a hold.').waitFor();
  assert.equal(handling.mode, 'temporary', 'a failed hold must not be shown as saved');
  failHold = false;
  await button('Save human hold').click();
  await page.getByTestId('conversation-handler').getByText('Human only · Customer asked to speak to Sayali about a damaged card.', { exact: true }).waitFor();
  assert.equal(handling.mode, 'human_only');
  assert.equal(writes.filter(write => write.path.endsWith('/control')).at(-1).body.reason, 'Customer asked to speak to Sayali about a damaged card.');
  const beforeContinue = writes.length;
  await button('Continue').click();
  await page.getByTestId('conversation-handler').getByText('Mira handling', { exact: true }).waitFor();
  assert.equal(writes.length, beforeContinue + 1, 'Continue is one action, without a second confirmation or customer send');
  assert.equal(handling.mode, 'auto');
  assert.equal(conv.assigned_to_id, actor.id);
  // Timer expiry is not claimed as completed until the backend actually returns Mira ownership.
  await button('Take over').click();
  handling.rescue_due_at = new Date(Date.now() - 1000).toISOString();
  await button('Close Mira panel').click(); await open();
  await panel().getByText('Customer waiting · Mira handback is due', { exact: true }).waitFor();
  assert.equal(state.owner, 'human');
  handling.waiting_since = null; handling.rescue_due_at = null; handling.human_until = after(900);
  await button('Close Mira panel').click(); await open();
  await panel().getByText(/Returns to Mira in/).waitFor();
  // Rollback flag suppresses new hold/timer controls; the original manual control stays usable.
  handling.enabled = false;
  await button('Close Mira panel').click(); await open();
  assert.equal(await button('Keep with human').count(), 0);
  assert.equal(await panel().getByTestId('mira-handling-notice').count(), 0);
  assert.equal(await button('Continue').isDisabled(), false);
  handling.enabled = true; handling.mode = 'blocked'; handling.reason = 'manual_send_unknown';
  await button('Close Mira panel').click(); await open();
  await panel().getByText('Needs team attention · Check whether the last manual reply was delivered', { exact: true }).waitFor();
  assert(await button('Continue').isDisabled());
  assert.equal(await button('Keep with human').count(), 0);
  await panel().getByTestId('mira-continue-blocked').getByText('Cannot continue: Review the handling issue shown above before continuing with Mira.', { exact: true }).waitFor();
  // New servers decide eligibility from current state, even when local legacy checks would allow it.
  const beforeAvailabilityChecks = writes.length;
  handling.mode = 'temporary'; handling.reason = null;
  state.continue_available = false;
  state.continue_blocked_reason = 'A customer reply is still being sent. Wait for delivery confirmation.';
  await button('Close Mira panel').click(); await open();
  const blockedReason = panel().getByTestId('mira-continue-blocked');
  await blockedReason.getByText(`Cannot continue: ${state.continue_blocked_reason}`, { exact: true }).waitFor();
  assert(await blockedReason.isVisible(), 'the actual server blocker must be visible, not only a tooltip');
  assert(await button('Continue').isDisabled());
  assert.equal(await button('Continue').getAttribute('aria-describedby'), await blockedReason.getAttribute('id'));
  assert.equal(writes.length, beforeAvailabilityChecks, 'checking availability must not mutate the chat');
  // Recovered runtime allows one-click handback despite a stale subscription fallback marker.
  handling.mode = 'blocked'; handling.reason = 'subscription_usage_fallback';
  state.owner = 'legacy'; state.status = 'paused'; state.reply_recovery_available = false;
  state.continue_available = true; state.continue_blocked_reason = null;
  await button('Close Mira panel').click(); await open();
  await panel().getByText('Needs team attention · Paused after an earlier subscription limit', { exact: true }).waitFor();
  assert.equal(await button('Continue').isDisabled(), false, 'current server availability overrides a stale blocked mode');
  assert.equal(await panel().getByTestId('mira-continue-blocked').count(), 0);
  await button('Continue').click();
  await page.getByTestId('conversation-handler').getByText('Mira handling', { exact: true }).waitFor();
  assert.equal(writes.length, beforeAvailabilityChecks + 1, 'recovered Continue remains one action without customer sends');
  assert.equal(writes.at(-1).body.action, 'continue');
  assert.equal(handling.mode, 'auto');
  assert.equal(conv.assigned_to_id, actor.id);
  // Availability applies only to Continue; it must not prevent immediate Take over.
  state.continue_available = false;
  state.continue_blocked_reason = 'Mira is temporarily unavailable. Your team can handle this chat.';
  await button('Close Mira panel').click(); await open();
  assert.equal(await button('Take over').isDisabled(), false);
  await button('Take over').click();
  await panel().getByTestId('mira-continue-blocked').getByText(`Cannot continue: ${state.continue_blocked_reason}`, { exact: true }).waitFor();
  assert.equal(writes.at(-1).body.action, 'pause');
  assert.equal(handling.mode, 'temporary');
  delete state.continue_available; delete state.continue_blocked_reason; delete state.reply_recovery_available;
  // Phone layout preserves both the hold controls and private composer.
  handling.mode = 'human_only'; handling.reason = 'Customer requested a callback before discussing the next step.';
  await button('Close Mira panel').click();
  const folder = process.env.MIRA_TEST_ARTIFACT_DIR;
  if (folder) { await mkdir(folder, { recursive: true }); await open(); await page.getByTestId('conversation-handler').getByText(`Human only · ${handling.reason}`, { exact: true }).waitFor(); await page.screenshot({ path: `${folder}/handback-desktop.png` }); await button('Close Mira panel').click(); }
  await page.setViewportSize({ width: 390, height: 844 });
  await open();
  await page.getByRole('dialog').getByText(`Human only · ${handling.reason}`, { exact: true }).waitFor();
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
  assert(await page.getByLabel('Private instruction to Mira').isVisible());
  await button('Edit human hold reason').click();
  assert(await page.getByLabel('Reason to keep with human').isVisible());
  assert.equal(await page.getByLabel('Reason to keep with human').inputValue(), handling.reason);
  if (folder) { await mkdir(folder, { recursive: true }); await page.screenshot({ path: `${folder}/handback-mobile.png` }); }
  await page.setViewportSize({ width: 390, height: 500 });
  const privateComposer = await page.getByLabel('Private instruction to Mira').boundingBox();
  assert(privateComposer && privateComposer.y >= 0 && privateComposer.y + privateComposer.height <= 500, 'short mobile viewport keeps private composer reachable');
  await button('Save human hold').click();
  await page.getByRole('dialog').getByText('Kept with your team until you Continue with Mira. The reason is visible in this chat.', { exact: true }).waitFor();
  assert.equal(writes.filter(write => /\/(messages|send|execute|entries)$/.test(write.path)).length, 0, 'test must not send any customer message');
  assert.deepEqual(errors, []);
  console.log(JSON.stringify({ result: 'passed', activity: 'trusted foreground only; empty payload; throttled; no keepalive', controls: 'temporary/hold/continue; authoritative availability and visible blockers; old-server fallback', layouts: ['desktop', 'mobile'], customer_messages: 0, page_errors: 0 }));
} finally { if (browser) await browser.close(); server.kill(); }
