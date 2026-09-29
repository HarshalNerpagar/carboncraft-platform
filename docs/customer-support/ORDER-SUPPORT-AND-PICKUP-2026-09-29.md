# Order support and paid pickup intake

29 September 2026. Founder reported a website buyer receiving the order guide and a generic escalation instead of order support. Founder then requested that verified paid orders carry their pickup choice into an address-verification workflow.

## Confirmed causes

The reported checkout customer and WhatsApp sender had different stored phone identities. The conversation model received only the payment helper's latest active same-customer order, with no dedicated order-reference lookup or ownership-verification path. First-contact onboarding also did not distinguish existing-order support from a new sale.

The checkout builder included the pickup fee in the amount/deposit, but discarded `needsPickup` as a dedicated persisted field. The existing public pickup form creates a standalone provider order; it is not an order-bound address-verification form. Do not automatically submit that form or represent its provider order creation as a scheduled collection.

## Deployed behavior

- Fresh, brand/customer-scoped order context includes website, WhatsApp and staff orders; exact references can retrieve older/delivered orders. No address, card fields, other customer's phone or secure token enters model context. A legacy default courier is hidden until tracking/shipment evidence exists.
- Existing buyers and explicit order-support enquiries bypass the buying guide and three-minute onboarding delay. Recorded status is answered directly, without another advance request or an unnecessary human takeover.
- Unlinked references create an exact-reference staff review. Internal lookup distinguishes a different customer record from a missing same-brand reference; customer/model context does not disclose another order's existence or details. No automatic identity merge. Staff verifies alternate-number ownership; this release does not add an alternate-number linking UI.
- `orders.pickup_requested` persists website `needsPickup` and native WhatsApp quote entitlement. Callback/webhook enrichment preserves an existing true choice.
- Verified website payment, native production payment and secure address completion synchronise an idempotent pickup work item. A 60-second reconciliation job covers other payment sources, missed callbacks and restarts without model calls. Unpaid, underpaid, review-held, self-transfer, non-India and refunded/cancelled orders cannot start pickup intake.
- Missing address: awaiting-address work item and the order-bound secure details form. Saved address: call-to-verify work item; no repeated form request. Address changes invalidate prior verification. Actual customer-to-workshop courier booking remains a staff step after the call; finished-card outbound shipping is untouched.
- Agent desk has a pickup queue with order links, verification outcomes and manual booking reference recording. It does not call a courier when staff click “Address verified” or “Record booking”.
- A deterministic pickup notice can send once to the stored buyer inside an active customer-service window, respecting staff takeover/STOP. Outside that window the existing paid-order utility confirmation supplies the secure details link; pickup-specific free text is deferred. Uncertain provider sends are visible for review and never blindly retried.

The incident order's saved cart independently confirmed pickup purchase; its saved address was reused to create `verify_address`. A specific ownership-review task was added to the alternate-number chat without resuming it or messaging that unverified number. Live read showed its pickup-specific notice still unsent; the task remains available for the team's call.

## Validation and operations

223 regression tests passed. A further 79 targeted pickup, order, money-truth and UAE compatibility checks passed; counts overlap. Eight order tests were repeated after masking the legacy courier default. Twenty synthetic browser checks passed, including verification vs booking actions. Three Astra no-send replays passed proposal validation and behavior checks for linked status, alternate identity and missing pickup address. No replay sent a real customer message or created a courier shipment.

Migration: `order_pickup_001` after `customer_pilot_usage_001`. Backend, queue, scheduler and dashboard rebuilt; chat/design workers restarted with their existing code. Production, native payments, model and quota fallback settings unchanged. Live desktop/mobile verification passed with the real pickup task, no overflow or failed desk requests. Private evidence/database backup/source archive: ignored `output/customer-support-pilot/order-support-fix/`.

Rollback: rebuild backend/queue/scheduler/dashboard from the preceding committed source (`d2cc178`, also archived privately). Leave additive schema in place. Old running-image tags/commits could not be saved because Docker reported missing content digests; do not assume `pre-order-support` images exist. The database dump and committed source archive are the verified rollback materials. Do not restore the whole database over subsequent customer activity for a code rollback.
