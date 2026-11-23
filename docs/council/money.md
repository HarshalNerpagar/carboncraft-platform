# Council workstream C: money loop (`council/money-20261123`)

Branch from `rollback/pre-council-20261123` (7991352). Four commits:

| # | Commit | What |
|---|---|---|
| 1 | Route payment disputes to the founder and tell Mira | safety fix, ships on |
| 2 | TapNpay chip check for the base brain | guard, `chip_check.base_brain` default on |
| 3 | Shiprocket pickup jam | broker + backend; root cause below |
| 4 | Escalation skips answered items; this handoff | follow-up to 1, docs |
| 5 | Owner brain gets the dispute line situationally; prompt snapshot hashes | follow-up to 1 |

## 1. Dispute routing (P3 §3c–d, C4 play 5, C5 "C4·5 keep now")

**Before.** A *Not received* tap made a `payment_review` task owned by `father`. `owed_alerts` skips `father`,
so nobody was alerted. Mira saw only `payment_needs_review: true` and kept saying "team is checking". If she
proposed a payment again, the backend re-presented the same QR.

**Now.**
- Every task the approval flow raises (not received, screenshot already used, check could not be sent, amount
  changed) is owned by **`founder`** (`payment_approval.TASK_OWNER`), so it is sent as `owed_item_v1` with a
  Done button. The founder sees: *"Approver says payment not received. Father says the ₹1,000 payment for order
  CC-… has not arrived in the bank."*, the customer's number, the order and the due time (10 team-minutes).
- Other `father`-owned money items (balances, second transfers, international, "link screenshot") now
  **escalate to the founder** once `owed_alerts.escalate_after_minutes` (default 120) have passed. They are not
  escalated while an approval for that chat's orders is still in front of Father (`queued/asked/later`), or when
  closing evidence such as a verified payment has arrived since the item was opened. The usual 48 h floor still
  applies, so **the 15 existing items are not sent** (they are listed in §6 instead).
- The founder is reached at `owed_alerts.people.founder` or at the new **`owed_alerts.founder_phone`**. That
  number is send-only: its Done taps are handled, and its ordinary messages still reach Mira, so the founder's
  own test chats keep working. A number in `people` would be swallowed as staff. If no founder number is set,
  items for the founder fall back to Sayali, which is how `founder` items are already routed today.
- **Mira's context.** `verified_payment_state` and each `order_support.orders[]` entry carry
  `payment_not_received: true` and `payment_not_received_at` (ISO time of the tap). These fields appear only while
  the newest live approval row is `not_received` and the payment is still pending. A newer screenshot, which
  creates a new row, or any money movement ends them. A new policy line, `PAYMENT NOT RECEIVED:`, tells Mira: never
  say it was received, never accuse the customer, no new QR or payment, say the team is checking with the bank and
  will confirm here, and thank them for a UTR or a new screenshot. In the base policy the line is stable (about
  110 tokens). In the owner brain it is situational, sent with the order contract; any dispute always has an order
  in `order_support`. This keeps the owner's stable prefix byte-identical and under its 60 KB budget.
- **Backend guard.** `prepare_offer`, `confirm_payment` and `create_payment_request` refuse a disputed pending
  payment with the fixed notice *"Our team is checking this payment with the bank. We will confirm here
  shortly."* (`PAYMENT_DISPUTE_NOTICE`). The notice only replaces a QR that Mira proposed; it is never sent on
  its own.
- **No new automatic customer message.** The flag `payment_dispute.customer_notice` was **not created**, because no
  sender exists. Building one needs the durable pilot-outbox pattern from `customer_pilot_receipt_notification`
  (about half a day) and the founder's approval of the wording. The proposed texts for his tap are below.

> **English:** Hi {name}, our team checked the bank for your {amount} payment for order {order} and it has not
> shown up yet. Could you share the UTR / transaction ID from your payment app? We will check again and confirm here.
>
> **Hinglish:** Hi {name} ji, order {order} ke {amount} payment ko humari team ne bank mein check kiya, abhi tak
> credit nahi dikh raha. Kya aap apne payment app se UTR / transaction ID share kar sakte hain? Hum dobara check
> karke yahin confirm karenge.
>
> **Hindi:** नमस्ते {name} जी, ऑर्डर {order} के {amount} पेमेंट को हमारी टीम ने बैंक में चेक किया, अभी तक क्रेडिट
> नहीं दिख रहा। क्या आप अपने पेमेंट ऐप से UTR / ट्रांज़ैक्शन ID भेज सकते हैं? हम दोबारा चेक करके यहीं कन्फ़र्म करेंगे।

## 2. TapNpay chip check for the base brain (P3 §3a step 6, §9 #5)

The gate (`payments.py` `create_payment_request`) ran only when `brain_for == 'owner'`. With owner share at 0%,
every real customer could get a TapNpay QR with no chip photo. Now both brains are gated:
- **Owner brain:** unchanged. It needs a customer picture after the first TapNpay quote **and** `chip_cleared=true`.
- **Base brain:** it needs the deterministic half, a customer picture after the first TapNpay quote. An explicit
  `chip_cleared=false` also blocks. The base policy has no instruction to set `chip_cleared`, so it is not required.
  The base policy already tells Mira to check chip photos (the 5 Oct guidance).

This is purely a guard. The only visible change is that a TapNpay QR without a chip photo becomes the existing
`TAPNPAY_CHIP_NOTICE` ("please send a clear photo of the chip…"). Flag: `customer_pilot.chip_check.base_brain`,
**default on**; an explicit `false` restores the owner-only gate. No prompt change. A staff-approved request still
skips the gate.

## 3. Shiprocket pickup jam: diagnosis (all read-only)

**Root cause.** The broker journal (`/var/lib/carboncraft-shiprocket/broker-journal.json`) has held challenge
`a8c87a56…` as `active` since **2026-10-14 20:07 UTC**, in state `unknown`. That challenge is intent `4ed5b0f5`,
order **CC-2610-0072**, location 128740832.
- `attempts=1`: the customer entered the code. Either the confirm call failed, or the code was confirmed but the
  location readback never showed `phone_verified=1`. That second case is exactly `test_provider_confirmed_code_but_unverified_readback_is_unknown`.
- `Broker.expire()` deliberately never clears an uncertain record ("remain locked until operator reconciliation"),
  but **no reconciliation tool or alert existed**. Every OTP request since then has returned `busy` with
  `retry_after: 0`.
- The backend maps `busy` to `verification_queue` with `next_run_at = now + 60 s`. The scheduler retries roughly
  every 5 minutes, forever. No SMS is sent, because the broker answers before any send.
- The unit has `StandardOutput=null` / `StandardError=null` and `log_message` is a no-op, so it logged nothing.
- Bookings after Oct 14 that needed no new phone verification still went through. The last was Oct 21
  (intent `1e366c59`). Every new address from Oct 16 on is stuck.
- `GET /status` (identity read only) returns `{"state":"login_required","blocked_unknown":true}`. The seller
  session has **also expired**, because nothing has touched it since Oct 14 (`connected()` is never reached while
  the slot is held). `renew.py`, the headless email/password login on the verified device, can renew it
  automatically once the slot is free. Chromium 1243 and Playwright are present.

**The 7 stuck intents** (`verification_queue`, `otp_requested=true`): CC-2610-0076 (Oct 16), CC-2610-0092 (Oct 24),
CC-2610-0098 (Oct 30), CC-2611-0038 (Nov 12), CC-2611-0050 (Nov 16), and two MetalExpress orders, ME-2611-0003
(Nov 16) and ME-2611-0004 (Nov 22). Also: CC-2610-0072 is in `review_required` (the stuck one). CC-2610-0065 and
CC-2610-0077 are in `review_required` for other reasons. 2 are in `pickup_exception`, 2 in `awaiting_confirmation`.

**Fix (code).**
- **Broker:**
  - an uncertain slot past its expiry now answers **`reconcile_required`** instead of `busy`, and `/status` gains
    `reconcile_required`;
  - a `--reconcile [--apply] [--without-lookup]` CLI reads the location (GET only) and marks the record
    `verified` (`phone_verified=1`) or `expired`; it never sends a code and never activates a location;
  - JSON event lines go to the journal: states, 8-character ids and exception type names, never phones, codes
    or bodies;
  - the unit now logs to the journal.
- **Backend:**
  - `reconcile_required`, or an old broker's `busy` with no wait while `/status` says `blocked_unknown`, moves
    the intent to `login_required` with `otp_requested=false`, `next_run_at=null` and a plain error. The form
    says "Courier verification is paused on our side…" instead of the false "Another address is being verified".
  - It logs `shiprocket_pickup_broker_blocked` (error).
  - It raises **one founder-owned `pickup` owed item per order chat**: *"Courier pickup blocked: CC-…"*.
  - Turning `otp_requested` off is deliberate. Once the slot clears, no stale codes fire at customers who left
    the form weeks ago; each customer requests a fresh code.

## 4. Flags and config (all in `system_settings.customer_pilot`)

| Key | Default (absent) | Meaning |
|---|---|---|
| `owed_alerts.founder_phone` | absent → founder items fall back to Sayali | send-only founder number for alerts |
| `owed_alerts.escalate_after_minutes` | 120 | grace before a Father item escalates |
| `chip_check.base_brain` | on | `false` = owner-only chip gate (old behaviour) |
| `payment_dispute.customer_notice` | not created | see §1 |

Dispute routing and Mira's dispute fact have no flag (safety fix).

## 5. Deploy, in this order

1. **Merge and release the backend.** `scripts/release-backend.sh <slug>` (backend, queue worker and scheduler
   images: the owed tick and the payment approval run in the worker, the pickup `process_due` in the scheduler).
   No migration, and no `customer-pilot/worker.py` change.
2. **Founder number** (after the founder confirms which number):
   ```sql
   UPDATE system_settings SET customer_pilot = jsonb_set(customer_pilot, '{owed_alerts,founder_phone}',
     to_jsonb('+91XXXXXXXXXX'::text), true) WHERE id = 1;
   ```
   `customer_pilot.recipient` ends in …4558, which may be his. Use it only if he confirms:
   `jsonb_set(customer_pilot, '{owed_alerts,founder_phone}', customer_pilot->'recipient', true)`.
3. **Let the new backend take the 7 intents off the retry loop first.** This takes about 5 minutes and must happen
   before the broker is unblocked, otherwise the old loop would fire 7 stale OTP SMS. Check:
   ```sql
   BEGIN READ ONLY;
   SELECT state, otp_requested, count(*) FROM shiprocket_pickup_intents
    WHERE state NOT IN ('completed','cancelled') GROUP BY 1,2 ORDER BY 1;   -- expect no verification_queue/true rows
   SELECT state FROM shiprocket_pickup_otp_reservations;                     -- expect reconcile_required
   ROLLBACK;
   ```
4. **Broker:** copy `shiprocket-broker/broker.py` to `/usr/local/lib/carboncraft-shiprocket-broker/broker.py` and
   `shiprocket-broker/carboncraft-shiprocket-broker.service` to `/etc/systemd/system/`. Then run
   `systemctl daemon-reload && systemctl restart carboncraft-shiprocket-broker`. Check with
   `journalctl -u carboncraft-shiprocket-broker -n 5`, which should show `broker_started` with `"stuck": true`.
   The offline tests are `/var/lib/carboncraft-shiprocket/venv/bin/python -B -m unittest test_broker test_renew`
   (36 OK).
5. **Reconcile** (the founder's go-ahead is recommended):
   ```bash
   P=/var/lib/carboncraft-shiprocket/venv/bin/python; B=/usr/local/lib/carboncraft-shiprocket-broker/broker.py
   $P $B --reconcile                              # dry run; today -> "login_required" (session expired)
   $P $B --reconcile --apply --without-lookup     # mark a8c87a56 expired; frees the slot; no provider call
   ```
   After that, the next customer request triggers the automatic seller renewal. Check `GET /status` (or the journal
   `seller_renewal_finished`). If it says `login_required` again, the founder must log in to Shiprocket **once on
   the verified device / normal panel**. MFA or CAPTCHA cannot be automated. Note that a panel login invalidates
   the broker's cached token, which is the RESUME boundary in P3 §6.
6. **People:** tell the 7 customers to tap "request code" on their form, or arrange collection by hand. Separately,
   decide CC-2610-0072 (`review_required`): after a session exists, `--reconcile` (with lookup) on a fresh stuck
   slot shows whether location 128740832 verified.

**Verification after release**
```sql
BEGIN READ ONLY;
-- disputes are founder-owned and alerted
SELECT kind, owner, title, notified_at FROM customer_pilot_tasks WHERE created_at > now() - interval '1 day'
  AND (owner = 'founder' OR title LIKE 'Courier pickup blocked:%') ORDER BY created_at DESC;
-- no father item escalated that evidence already answered
SELECT count(*) FROM customer_pilot_tasks WHERE owner = 'father' AND notified_at > now() - interval '1 day';
-- jam state
SELECT state, otp_requested, error IS NOT NULL has_error, count(*) FROM shiprocket_pickup_intents GROUP BY 1,2,3;
ROLLBACK;
```
Logs: `docker logs carboncraft_queue_worker 2>&1 | grep -E 'owed_alert_sent|payment_dispute_opened'`;
`docker logs carboncraft_scheduler 2>&1 | grep shiprocket_pickup_broker_blocked` (one line per stuck intent, then quiet).

**Rollback**
- Code: `scripts/release-backend.sh --rollback output/releases/<file>.json`. The broker: copy back the previous
  `broker.py` (identical to `rollback/pre-council-20261123:shiprocket-broker/broker.py`) and the unit, then
  daemon-reload and restart. The journal format is unchanged; a reconciled record just carries extra keys.
- Chip gate only: `UPDATE system_settings SET customer_pilot = jsonb_set(customer_pilot,'{chip_check}','{"base_brain": false}'::jsonb, true) WHERE id = 1;`
- Founder alerts only: remove `founder_phone` (items then go to Sayali):
  `UPDATE system_settings SET customer_pilot = customer_pilot #- '{owed_alerts,founder_phone}' WHERE id = 1;`

## 6. The 15 open Father-owned money items (read 2026-11-23, nothing written)

None of these will be alerted (the 48 h floor applies). Order numbers only; no names or phones.

| Opened | Item | Ledger now | What it needs |
|---|---|---|---|
| Nov 4 | Check advance receipt, CC-2611-0023 | order **cancelled**, ₹1,000 pending, 2× not_received | Close (dispute already handled by hand) |
| Nov 4 | Approver says payment not received, CC-2611-0023 | same | Close, same order |
| Nov 4 | Check claimed advance, CC-2611-0024 | pending, ₹1,000 pending, no screenshot row | Bank check of the claim, or close as unpaid |
| Nov 6 | Check additional payment, CC-2610-0103 | advance ₹1,000 verified; ₹3,499 balance open | Bank check of the Nov 6 ₹2,000 + ₹1,499 transfers, then record the balance |
| Nov 6 | Reconcile both new transfers, CC-2610-0103 | same | Duplicate of the row above; close one |
| Nov 12 | Failed payment / alternative QR (website order CC-2609-0021) | advance verified Sep 15 | Decide the balance route; no QR exists for a website order |
| Nov 12 | Link payment screenshot to its order (customer has ME-2611-0002) | advance verified Nov 10 | Link it, or close if it is the verified advance |
| Nov 13 | Reconcile new payment, CC-2611-0032 | advance ₹1,000 verified Nov 7; balance ₹1,999 | Bank check of the Nov 13 screenshot (slightly above the balance) and record it |
| Nov 14 | Arrange payment for the New Zealand quote (₹6,999 incl. shipping) | no order | International payment route (founder decision) |
| Nov 14 | Link payment screenshot to its order (same chat as the NZ quote) | no order | Match it to the NZ deal |
| Nov 16 | Arrange balance-only payment, CC-2611-0050 (website) | ₹1,400 of ₹4,899 paid | Send a balance route |
| Nov 17 | Check balance payment, CC-2611-0053 | advance verified; ₹2,999 balance | Bank check of the balance screenshot and record it |
| Nov 20 | Confirm claimed advance, CC-2611-0059 | **verified Nov 20 12:07, after the item** | Close (already answered) |
| Nov 21 | Check claimed full payment, CC-2611-0063 | **fully paid, verified Nov 21** | Close (already answered) |
| Nov 22 | Confirm advance receipt, CC-2611-0067 | **verified Nov 22 15:44, after the item** | Close (already answered) |

In short: 5 can simply be closed (the two CC-2611-0023 rows, 0059, 0063, 0067) and one CC-2610-0103 row is a
duplicate. 4 are balance receipts that need a bank check plus a ledger entry (0103, 0032, 0053, plus the 0050
route). 3 need a decision (0024, the NZ deal with its screenshot, CC-2609-0021). 1 is a screenshot link
(ME-2611-0002).

**Why 0059/0063/0067 are still open (found here, not fixed).** `customer_pilot_owed.close_on_evidence(limit=200)`
sweeps only the **200 oldest** open owned items, and 309 are open. These three have 258–293 older open items
ahead of them, so their `payment_verified` evidence is never read. This starves evidence-closing for every owner,
not only Father. Commit 4 makes escalation check the evidence itself, so the founder is never sent an
already-answered item. The general fix is one line (a higher limit, or newest-first) but changes closure for all
owners. It is left to the orchestrator or workstream E.

## 7. Tests

- Backend, targeted, run during development (private DBs):
  - `test_customer_pilot_owed_alerts_postgres.py` and `test_payment_approval_postgres.py`: 109 passed, now more
    (escalation, founder send-only number, dispute fact, QR guard, evidence skip);
  - `test_customer_pilot_final_safety_postgres.py`, `_multicard_`, `_owner_brain`: 303 passed (base-brain gate,
    flag off, explicit false);
  - `test_shiprocket_forward_pickup_postgres.py`, `_operations_`, `_metalexpress_flow_`: 93 passed (stuck slot,
    old-broker busy, ordinary busy, founder item);
  - prompt, prompt budget, policy and owner brain: passed.
- Full suite `scripts/test.sh --all` at commit 4: **3,424 passed, 2 failed, 30 skipped**. Both failures were
  prompt snapshot tests caused by the new line: `design_studio::test_with_every_flag_off…` (hash) and
  `order_guide_links::…base_prompt_is_untouched` (owner policy ≥ 60 KB). Commit 5 fixes both. A re-run of the 9
  prompt, policy, payment and order files gave 423 passed and no new failures. Nothing in `KNOWN_FAILURES.txt` was
  added. Intended snapshot changes: `system_prompt`, `situational` and `base_developer` hashes. `owner_policy` and
  `owner_developer` are unchanged.
- Broker: `python -B -m unittest test_broker test_renew`: 36 OK (8 new).
- No live model calls, no Shiprocket writes, no messages. The only provider read was one `GET /status` to the
  broker (identity read).

## 8. Questions for the founder

1. Which number should get money alerts (`owed_alerts.founder_phone`)? Is it the …4558 number?
2. Disputes: approve one of the customer texts in §1 so the automatic notice can be built behind
   `payment_dispute.customer_notice` (off until you tap)? Or keep it a call/manual message?
3. Pickup: go ahead with the broker reconcile (§5 step 5)? If renewal asks for a login, you will need to log in
   once. Then who tells the 7 customers to request a new code: Sayali, or Mira through a reviewed send?
4. CC-2610-0072: re-verify that customer's pickup, or arrange it by hand?
5. Close the 5 already-answered or cancelled money items from §6?
