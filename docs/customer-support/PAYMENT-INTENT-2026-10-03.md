# Payment intent and reviewed advance requests

3 October 2026. Founder reported repeated payment confirmation questions after explicit QR requests and an inability to act through the private Mira panel. This release fixes the decision-to-action contract. It does not change prices, payment providers, subscription model, or customer-message permissions.

## Proven causes

The affected customer had already received a structured ₹4,899 full-service customised-card quote with pickup, ₹1,400 payable now and ₹3,499 remaining. For both “Thik hai qr dalo” and the quoted “Okk”, the model selected the payment action and correct quote. A second backend acceptance gate rejected the natural wording and replaced the intended action with the fixed review question. No payment-provider request was attempted for either turn.

The previous gate also depended on the immediately preceding message/revision, so intervening trust answers and message bursts could lose the accepted price. Expanding a positive-word regex alone would leave those structural problems intact. Separately, the private action schema/executor supported receipt recording, details forms and pickup changes but had no advance-request command. The model accurately reported that limitation.

The 48-hour audit found ten fixed review offers across four conversations; not every offer was erroneous. In the other three conversations, five of eight offers repeated after apparent customer acceptance/request. One subsequently received a delivered/read native request, another moved to manual QR reconciliation, and another requested a callback. Historical conversations are not replayed by this release.

## Decision and payment architecture

The model interprets customer language once and can return a structured payment decision: explicit request or acceptance of an offer, the actual sent quote-run ID, and every customer message ID in the pending burst. The backend checks source identity, actual disclosure, current commercial calculation, delivery failures, quote freshness, reply target, complete burst coverage and changed/deferred terms. It derives the amount from the stored quote. A customer message can never provide a payable amount or arbitrary payment URL.

The existing one-hour quote freshness limit remains; an expired quote needs a fresh commercial review. The sent-quote resolver preserves full price disclosure through unchanged partial restatements and support/trust replies. An explicitly quoted unchanged payment offer remains bound to the original question. Changed terms, unanswered questions, negative/deferred intent and ambiguous references do not authorize a charge request. Consent rejection happens before public proposal/effect persistence, allowing the existing one clean validation retry.

Autonomous customer turns and reviewed private tasks share one payment preparation function, including exact unpaid-order reuse, paid-order protection, native/deferred-address configuration checks and durable payment reservations. A final locked order/payment check runs before provider I/O, so newly paid, cancelled, repriced or review-flagged orders cannot receive the stale request. Specifically selected non-AMEX designs cannot be inferred to match from price alone. A timeout or uncertain provider result is recorded for reconciliation; it does not trigger a fresh payable request.

## Private panel

A current instruction such as “Send the advance request; the customer asked for QR” prepares `send_advance_request`. The review shows recipient, advance, total, balance, service/pickup and the existing order or new-order state. Staff must explicitly approve execution, preserving the founder’s draft-first choice. It prepares a real WhatsApp Review and Pay request, not a text claiming one was sent, and does not mark money received.

Execution rechecks the actual quote/customer evidence, actor permissions, scope, ownership revision, current order/payment state, recipient/channel and configuration immediately before the provider call. The private entry retains the commercial reservation and each send outcome. Duplicate approval is idempotent. Human ownership remains unchanged.

Verified provider payment receipts can continue with the receipt and secure card/delivery-details template for that specific reviewed request while the chat remains human-controlled. This requires the exact persisted task, authorized approving actor (who may differ from the drafting teammate), accepted source message and unchanged revision. It is not general permission to resume Mira. Early callbacks wait for source-message persistence; duplicate callbacks do not duplicate notifications. STOP, newer activity, closed window, disabled scope or changed ownership prevent stale continuation.

## Validation and release

Deployed as `6a9e8fd`. All 303 checks passed against the exact backend release image; 82 desktop/mobile browser checks and the production dashboard build passed. Live file hashes, four healthy containers, two active subscription workers and public HTTP 200 checks are recorded in SESSION-STATE.md. Five synthetic no-send model trials covered a QR request quoting reassurance, quoted “Okk”, pickup removal, a UPI-method question and the private advance command. All selected the appropriate action/no-action and passed schema, quote binding and rendering checks. These trials did not send customer messages or create live orders/payments.

Source rollback: `3322969`, tag `codex/before-payment-intent-20261003`. Exact production-image rollback tags and scoped file hashes are retained with private release evidence. No database migration. Unrelated working-tree printer/courier changes are excluded from deployment.

Private incident evidence, synthetic trials, database/browser checks and deployment manifests: `output/customer-support-pilot/payment-intent-2026-10-03/` (ignored). Do not commit customer identities, messages, payment references or provider credentials.
