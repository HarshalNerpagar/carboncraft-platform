# Ops Hub, Stage 2 flows: handoff (2026-11-24)

- **Branch:** `ops/flows-20261123`, from `ops/core-20261123` (2fa5c18), with core `d6f269b` (`scheduler.py`) merged in.
- **Worktree:** `/opt/carboncraft-worktrees/ops-flows`.
- **Owns:** what the team sees and taps in Telegram: order cards, buttons, card movement between topics, undo,
  prompts, digests, reminders, intake, and bridges from the existing systems.
- **State:** everything is dark. It is a no-op unless `ops_config.hub.enabled`, and each feature has its own flag
  (all off by default).

## What was built
| File | What |
|---|---|
| `services/ops/telegram/render.py` | Pure. Card → Telegram HTML + InlineKeyboardMarkup. Everything is escaped, text ≤ 4096 (captions ≤ 1024), ≤ 2 buttons per row, Bot API 9.4 `style`, phone in tappable plain form, `@user` / `tg://user` mentions, `collapsed()` one-liner, `render_hash` |
| `services/ops/flows.py` | Per-stage card builder; `sync_card()`, which edits in place, moves the card between topics and collapses the old one; undo restore; the `t1` and `n1:{undo,det,tl,card,photo,asg,snz}` callbacks; force-reply prompts (`flows_param` actions plus a priority-10 reply handler); `reconcile()`; the `on_edit_target_missing` hook |
| `services/ops/digest.py` | Morning plan, evening summary and weekly scorecard. Pure builders plus read-only `gather_*` |
| `services/ops/reminders.py` | SLA nudge, then one 🚨 escalation. Respects quiet hours and snooze, never repeats. Also runs `flows.reconcile()`, which strips expired Undo buttons. Exposes `ops_minute_tick_task` → `scheduler.run_minute` |
| `services/ops/intake.py` | Adopts new paid orders since the cutover (`intake`), `cutover_candidates()` and `adopt_many()` for triage, and deterministic auto-advance (`auto_advance`) |
| `services/ops/bridges.py` | (a) owed items, (b) payment approvals, (c) shipment AWB sync, (d) the sentinels doc |
| `services/customer_pilot_owed_alerts.py` | +10 lines: the close rule is extracted into `mark_done(task, person, t, channel='WhatsApp')`. `_done` calls it; behaviour is unchanged |
| `services/shipment_service.py` | +3 lines at AWB assignment: `on_awb_assigned()` takes hub-live orders when `shipment_sync` is on; every other order goes through `_mirror_shipped` exactly as before |
| `ops/sentinels/sentinels.py` (+ env example, test) | Optional `SENTINELS_TELEGRAM_THREAD_ID` → `message_thread_id` |

## How a tap flows
1. `t1:<code>:<transition>:<version>` reaches `on_transition_tap`.
2. If the transition needs a value (`book`, `hold`, `problem`, or `shipped` with no AWB yet), go to step 3. Otherwise go
   to step 4.
3. One selective force-reply prompt goes into the same topic, and the tapper is @mentioned. The reply is validated:
   - an AWB is 6–30 letters or digits ("awb", "tracking no" and spaces are dropped);
   - a reason is 3–300 characters.

   The reply then runs through `actions.decide` → `engine.apply`. The prompt is deleted and the reply gets a 👍. A reply
   from anyone else is ignored, so the brain can still read it.
4. `engine.apply(expected_version=…)` runs with the role overrides, and the effect `"*"` calls `sync_card`:
   - **same topic:** `editMessageText` in place;
   - **new topic:** `sendMessage` there, and the old card is edited to `<b>CC-…</b> → moved to 📦 Ready To Ship · by Piyush 14:02` with an empty keyboard;
   - **delivered or cancelled:** the old card collapses and no new card is posted;
   - **undo:** the new card is deleted and the collapsed card is edited back to full (or re-posted).
5. Toasts are ≤ 6 words ("Marked made ✓"):
   - stale version: re-render, then "Card was updated, check again";
   - forbidden: `staff.denied_message`, shown as an alert.
6. "↩ Undo" shows on staff-moved cards for `undo_window_s`. The minute `reconcile()` strips it, and it also follows
   stage moves made without effects (dashboard sync).

One human action produces at most one new bot message.

## Outbox contract with gateway (forwarded by the orchestrator)
1. **Registering sends.** On `sendMessage`/`sendPhoto` rows, `meta.register = {kind, order_id?, action_id?, stage?, render_hash?}`.
   After a successful send the gateway inserts `OpsTgMessage(chat_id, message_id, thread_id=row.thread_id, …)`. Flows does
   all other bookkeeping itself (`superseded`, `edited_at`, `render_hash`).
2. **Inline image bytes.** `sendPhoto` payload `photo = {"_b64": …, "filename": …, "mime": …}`. The gateway decodes it into
   the `(filename, bytes, mime)` tuple. This is used only for payment screenshots, which are capped at 2 MB.
3. **Missing edit targets.** `outbox.on_edit_target_missing(fn)` with `fn(db, row)` is called when an edit's target message
   is gone. Flows registers it through `getattr` and re-posts the card.
4. **Topics.** The topic goes in `row.thread_id` (it is not in the payload). The gateway maps it to `message_thread_id` and
   applies quiet hours (`disable_notification`).
5. **Tags in `render_hash`.** For bridge messages, `ops_tg_messages.render_hash` carries a tag: `owed:<task id>` and
   `pay:<approval id>`.

## Flags (in `ops_config.hub.flags`, all default off). Flip them in this order
1. `hub.enabled` (orchestrator), with `chat_id` and `topics` from `/setup`. Cards appear only for hub-live orders, so
   nothing is visible yet.
2. **Triage at cutover.** The board calls `intake.cutover_candidates(db, 21)`, then `intake.adopt_many(...)`. Set
   `hub.cutover_date` (ISO date).
3. `auto_advance` moves the money, details and settle steps the DB already proves.
4. `intake` auto-adopts new paid orders from the cutover date.
5. `payment_bridge` turns on 💰 cards with ✅/❌/⏰ (dual-run with WhatsApp).
6. `owed_bridge` turns on owed items with Done ✅ (dual-run with WhatsApp). The WhatsApp `owed_alerts` floor and hours
   apply.
7. `shipment_sync` makes an AWB from `shipment_service` move hub-live orders to `label_ready` instead of `shipped`.
8. **Sentinels.** Set `SENTINELS_TELEGRAM_BOT_TOKEN`, `SENTINELS_TELEGRAM_CHAT_ID` and
   `SENTINELS_TELEGRAM_THREAD_ID=<hub.topics.escalations>` in `/etc/carboncraft/sentinels.env`.

**Optional config:**

| Key | Default |
|---|---|
| `hub.sla_hours` {stage: h} | `flows.DEFAULT_SLA_H`: payment 24, details 48, card pickup 120, design 48, queued 24, making 48, balance 48, ready to ship 24, label 12, packed 12, shipped 240, hold 72 |
| `hub.escalate_factor` | 2 |
| `hub.digest` | `{morning:"10:00", evening:"21:00", weekly:"10:05", weekly_day:0}` (IST) |
| `hub.stage_topics` | per-stage topic override |

Digests use `every_minute` with a 3 h catch-up window and once-per-day dedupe keys, not `scheduler.daily`. `daily`
fires only in the exact minute, so a restart at 10:00 would lose the morning plan.

## Sample cards (fake data; review the copy)
```
<b>CC-2611-0042</b> · 💳 PAYMENT · 5h
🎨 DIY · Matte black · Lion King
💰 <b>Not paid yet · total ₹3,599</b>
📞 Rahul S. · +91 90000 12345
💰 Waiting for advance: check the bank
👉 @kaka
   [⏸️ Hold] [ℹ️ More]

<b>CC-2611-0042</b> · 🧾 QUEUED · ⚠️ 30h
🏭 <b>DIY · Matte black · Lion King · ×2</b>
💰 ₹2,000 / ₹3,599 paid · balance ₹1,599
📞 Rahul S. · +91 90000 12345
🏭 Ready to make
👉 @piyush
   [🏭 Start]
   [⚠️ Problem] [ℹ️ More]

<b>CC-2611-0042</b> · 🏭 MAKING · 5h
🏭 <b>FULL SERVICE · Matte black · Lion King</b>
💰 ₹2,000 / ₹3,599 paid · balance ₹1,599
📞 Rahul S. · +91 90000 12345
📮 Customer card received ✅
👉 @piyush
   [✨ Made] [📷 Photo]
   [⚠️ Problem] [ℹ️ More]

<b>CC-2611-0042</b> · 💰 BALANCE DUE · new
🎨 DIY · Matte black · Lion King
💰 ₹2,000 / ₹3,599 paid · balance ₹1,599
📞 Rahul S. · +91 90000 12345
💰 <b>Collect ₹1,599 before shipping</b>
👉 @kaka
   [🤝 Approve COD]
   [↩ Undo] [ℹ️ More]

<b>CC-2611-0042</b> · 📦 READY TO SHIP · 5h
🎨 DIY · Matte black · Lion King
💰 ₹3,599 paid in full ✓
📞 Rahul S. · +91 90000 12345
📦 Book shipment · to Nashik 422001
👉 @sayali
   [🏷️ Book shipment] [🎁 Packed]
   [⏸️ Hold] [ℹ️ More]

<b>CC-2611-0042</b> · 🏷️ LABEL READY · 5h          (then 🎁 PACKED, 🚚 SHIPPED, edited in place)
🎨 DIY · Matte black · Lion King
💰 ₹3,599 paid in full ✓
📞 Rahul S. · +91 90000 12345
🏷️ AWB 1234567890 · Delhivery
   [🎁 Packed] [🚚 Shipped]
   [⏸️ Hold] [ℹ️ More]

<b>CC-2611-0042</b> · 📮 CARD PICKUP · 5h   (full service)    <b>CC-2611-0042</b> · ⏸️ ON HOLD · 5h
🏭 <b>FULL SERVICE · TAPNPAY · Lion King</b>                     ⚠️ <b>Customer wants a different colour</b>
📮 Waiting for customer's card (pickup)                           [▶️ Resume] [ℹ️ More]
   [📮 Card received] / [⚠️ Problem] [ℹ️ More]

Old card after a move:   <b>CC-2611-0042</b> → moved to 💰 Balance Due · by Piyush 14:02
Prompt:                  ✍️ @sayali reply to this with the AWB number for CC-2611-0042
Reminder:                ⏰ CC-2611-0042 waiting 26h in 🧾 QUEUED · @piyush       (replies to the card)
Escalation (🚨):         🚨 CC-2611-0042 stuck 2d in 📦 READY TO SHIP · owner Sayali · already reminded once
Morning (📋 Today):      ☀️ Today, Tue 24 Nov / Today: 2 to make · 1 to ship · 1 payments to check / lists
Owed item:               📌 Call the customer back / 📞 +91 90000 12345 · CC-2611-0042 / ⏰ due … / 👉 @hitesh  [Done ✅]
Payment check (💰):      [screenshot] 💳 Payment check · CC-2611-0042 / 💰 Expected ₹2,000 / 📞 … / 🕒 Screenshot …
                         ⚠️ Check the bank, not only the screenshot   [✅ Received] [❌ Not received] / [⏰ Later]
```
**ℹ️ More** sends an ephemeral reply to the person who tapped. It shows the full details (city/PIN, AWB, card-received
status, hold reason, time in stage, the last 3 notes) and these buttons: 🕒 Timeline, 💳 Card details, 👷 Assign,
😴 Snooze, plus the danger actions (Hold, Refund asked, Cancel, Returned).

**💳 Card details:**
- Who can use it: the `card_details` permission (production and Founder).
- It decrypts through `app.core.crypto.decrypt_field`, the same path as `GET /admin/orders/{id}/card-details`.
- The reply is ephemeral and goes to the requester only.
- It logs an `ops_order_events` row with `kind="card_details_viewed"`. That row holds no card data.

## Tests
| File | Covers |
|---|---|
| `tests/test_ops_flows_render.py` | Pure, 35 tests. Golden cards (making, balance + undo, ready to ship, queued overdue, unpaid, TapNpay); every stage × contract (≤ 8 lines, ≤ 4096, callback ≤ 64 bytes and decodable, ≤ 2 per row, styles); escaping; phone; clip; collapsed; badges; money; parse; next_actor; details, timeline and card-details text; golden morning, evening and weekly digests; due window; reminder rules and text; quiet hours; auto-advance rules; bridge texts |
| `tests/test_ops_flows_journey_postgres.py` | The full journey from the brief, with the exact Telegram calls per step: adopt → forbidden tap → paid → undo → paid → stale → details → start (in place) → made → stale → balance (auto-advance) → book (force-reply, wrong person ignored, bad AWB re-asked) → packed → shipped → Undo stripped by reconcile, idempotent. Also covers details, timeline, card details (permission, decrypt path, event logged), assign, snooze, photo hint; hub off ⇒ nothing; edit-target-missing ⇒ re-post |
| `tests/test_ops_flows_jobs_postgres.py` | Scheduler jobs registered and dark; reminders (nudge once, quiet hours, escalate once, snooze); digests (once per day, founder DM); intake since cutover, triage, `adopt_many`; intake dark without its flag; shipment sync (flag off ⇒ legacy; hub-live ⇒ `label_ready`, `orders.status` not shipped, tracking unset); owed bridge (posts once, Done gated to the owner, closes through `alerts.mark_done` with channel Telegram); payment bridge (card, permission, `payment_approval._apply` called with a `tg:` decision id, card collapsed, order advanced, double tap ignored); a WhatsApp-decided card collapses; auto-advance |
| `ops/sentinels/test_sentinels.py` | +1 test: thread id posted; General when unset. `python3 -m unittest discover -s ops/sentinels` gives 31 OK |

**Results:**
- Targeted flows suite: **50 passed, 0 failed**.
- `scripts/test.sh --changed` (base dfeb668, 139 files): **3761 passed, 1 failed**.
  - The failure is `test_customer_pilot_public_preview_recovery_postgres.py::test_old_exact_uuid_brief_binds_source`.
    The run was under heavy load (load average about 20, with 4 agents running suites at once).
  - Rerun alone on this branch it gives 13/13 passed. It is load-flaky and not related to flows.
- `ops/sentinels` unittest: 31 OK.

## Deploy steps
1. Merge after core and gateway. There is **no migration**: flows uses only core's tables. No new env is needed for the
   backend.
2. Release the API, queue-worker and scheduler images as usual. Flows adds no routes and no cron jobs. Its jobs run
   through `scheduler.run_minute`, which the gateway's `ops_minute_tick` calls.
3. Turn flags on in the order above, in the founder's test group first.
4. Sentinels (host): add `SENTINELS_TELEGRAM_THREAD_ID` to `/etc/carboncraft/sentinels.env`. The timer picks it up on its
   next run; there is nothing to restart.

## Verification
1. Adopt one test order (`adopt_many`). Its card appears in the topic for its stage, with one person @mentioned.
2. Tap through the stages:
   - each move posts one card and collapses the old one;
   - Undo works for 60 s and then disappears;
   - tapping an old card shows "Card was updated".
3. `Book shipment` asks for the AWB, and the reply books it. The prompt disappears.
4. 10:00 IST: the morning plan appears in 📋 Today. 21:00: the summary appears in 📋 Today and the founder's DM.
5. `SELECT kind, count(*) FROM ops_order_events GROUP BY 1;` includes `transition`, `undo`, `card_details_viewed`.

## Rollback
- Turn the flags off (instant).
- `hub.enabled=false` stops everything.
- Code: revert the merge. The `shipment_service` hunk is a no-op while `shipment_sync` is off. `mark_done` is a pure
  extraction.

## Requests to core
1. **`engine.assign(db, order_id, staff_id, actor, source)`.** Until then, `flows.assign` locks orders → state, writes
   `assignee_staff_id` and records an `assignment` event. This is the one place flows writes `ops_order_state`; the version
   is not bumped. Replace it when core adds `assign`; `flows.assign` already prefers `engine.assign` if present.
2. **Dashboard sync runs no effects.** `record_dashboard_status_change` moves the stage without running effects, so cards
   follow only through the minute `reconcile()` (≤ 1 min, only if `last_activity_at` is within 15 min, which it is).
   Running the `"*"` effects there would make it instant.
3. **The `made` stage is never reached.** `made` resolves straight to `awaiting_balance` or `ready_to_ship`. Fine for UX:
   the toast says "Marked made ✓".
4. **The `paid` and `bal_paid` buttons are hidden until the DB shows the money** (preview guard). The payment bridge and
   `auto_advance` move them. The 💳 card therefore shows only Hold and More, by design.

## Open questions for the founder
1. **CVV.** It is shown in 💳 Card details because the endpoint returns it. Should it stay? (T3 / PCI.)
2. **Who is pinged.**
   - "Details" cards ping Hitesh (the sales specialist), not Sayali.
   - Design cards ping nobody (Hitesh and Piyush are equally specialised).
   - Founder can 👷 Assign.
3. **Digest times.** Morning 10:00, evening 21:00, weekly Monday 10:05 (this overrides the core default 09:45).
4. **Rich messages.** Digests are HTML, not Bot API rich messages, because old phones show a placeholder for rich
   messages. Switch later?
