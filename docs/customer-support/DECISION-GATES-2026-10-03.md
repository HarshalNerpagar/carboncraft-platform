# Mira decision gates: evidence and state instead of arbitrary expiry

## Incident and authorization

The founder's second screenshot on 3 October showed the private panel declining a real payment instruction because `staff_payment_context` was missing. The preceding release fixed phrase/revision loops but did not exercise an aged private instruction. The customer accepted at 11:43 IST; the private request at 12:54 arrived more than an hour later. The helper returned null, the quote had a separate one-hour expiry, and final dispatch checked that expiry again. Fixing only the first return would not fix execution.

The founder then explicitly authorized reducing hard-coded conversational restrictions. Model judgment interprets intent; the application still controls identity, commercial values, actual payment receipt, approval, ownership, opt-out, messaging eligibility and duplicate side effects. Draft-first staff review remains the default.

## Contract changes

- Shared customer/staff payment evidence has no one-hour quote-age veto. It requires an actually sent, disclosed quote at current prices, unchanged structured terms, complete customer evidence and the actual open customer messaging window. The immutable authorization deadline derives from recorded customer activity plus the existing 23-hour internal cutoff. Staff work never extends it.
- Context includes all intervening discussion after the quote, including human changes. The model distinguishes sending now/paying later, sending tomorrow, refusals and changes. A bounded review that cannot include the complete discussion returns an explicit business-level blocker instead of silently reviving an older agreement. Context reset boundaries remain effective.
- The unconditional payment word blacklist is removed. “But yes,” “no change” and “pay later” do not independently veto a valid semantic decision. Quote identity, full-burst message IDs, reply references, current computed money and exact customer/order binding remain validated. Bare affirmatives still need a real payment-offer reference. Narrow legacy fast paths no longer reject unchanged quotes after one hour.
- Missing or blocked context carries a plain-language reason. The private policy must never ask operators to supply internal field names, run IDs or message IDs.
- Payment-request delivery is explicit and separate from price summaries and staff instructions. A persisted sent payment plus its actual outbound message is required for `request_sent`; delivery/read receipts are separate. The model must not ask whether an unsent request arrived. Missing delivery records do not authorize another payment attempt.
- Unchanged private drafts/tasks/designs remain reviewable after 20 minutes. Current conversation, order/payment, guidance and ownership facts are compared before use. Native payment execution also recomputes its complete preview, then checks locked ledger/recipient/configuration state immediately before provider I/O. Changes still require review; messaging windows still apply. Old executing previews without the new authorization field block cleanly rather than acquiring a new grant.
- Explicit semantic closing decisions are no longer vetoed by any occurrence of “please,” “when” or “price.” Actual questions/requests, payment/design approvals, unresolved replies, full-burst coverage and media remain checked. Legacy workers keep conservative handling.
- Recovery eligibility follows the active inference attempt rather than time spent queued. Only one clean inference retry is permitted, before any commercial/media/provider effect. Unknown provider outcomes never retry automatically; exhausted attempts remain an internal human handoff.
- Incoming provider timestamps are compared at their actual second precision. A same-second reply to a locally stored subsecond offer is not automatically classified as delayed.

## Verification and release record

Private evidence is retained under ignored `output/customer-support-pilot/payment-context-2026-10-03/`. Tests use a disposable PostgreSQL database and mocked provider calls. Model trials are inference-only; they cannot send, complete tasks or write orders/payments. The original aged “Okk” screenshot timeline is replayed separately from the customer's newer messages. The latest real conversation is also checked through the complete model-output → schema → database action-preview path in a read-only transaction.

Rollback checkpoint: `20cdc25`, tag `codex/before-payment-context-20261003`. Exact pre-release images are tagged `carboncraft-before-payment-context-{backend,queue-worker,scheduler}:20261003`. Release overlays contain only eight owned service files; no migration, frontend rebuild, model change, pricing change or unrelated courier/printer changes. Drain current work before image rollback and retain payment/outbox audit records. An old execution grant must not be silently extended or replayed.

The deployment result, final tests and any private review prepared for the incident are recorded at the top of SESSION-STATE.md.
