# Automatic continuation after supervisor payment verification

The founder requested that clicking the order dashboard's payment-verification
action start the appropriate next steps without another private instruction to
Mira. Pickup documents must follow actual customer/courier confirmation.

## Diagnosis and intended sequence

The bank-verification endpoint previously committed the receipt and order status
only. Native/hosted payments had a separate Mira acknowledgement path. The
manual direct-QR operation never triggered it, and pickup intake depended on a
later reconciliation. Merely verifying/reviewing a screenshot is not a reason to
duplicate money, invent customer details or declare a courier booking.

After an admin verifies the actual funds:

1. Commit the verified ledger and a durable continuation event together.
2. Send one factual confirmation showing this payment, order and current balance.
3. Send the existing secure engraving/delivery-details form if still needed.
   Reuse its shared delivery guard; do not repeatedly ask for submitted details.
4. For full service without pickup, include the existing workshop mailing and
   envelope instructions. For pickup, create/reuse the existing intake, collect
   the address on the secure form, and continue through customer readiness and
   genuine courier SMS verification.
5. Let the existing collection worker select/book the courier and confirm its
   schedule. Only then send its real PDF label and packing instructions.

Verification does not start engraving, approve a design, mark a card received
or create a shipment/label. Stored advances govern readiness, including the
signed ₹500/₹1,000 comparison and legitimate ₹1,400 pickup advances.

## Durable event and delivery controls

The payment row is the source event. Versioned work lives in its private
`gateway_response.post_payment_followup`, atomically with verified funds; there
is no fake customer inbound or fabricated inference run. The API wakes an arq
task after commit. The existing 20-second recovery cadence also processes due
events, independently of inbound webhook recovery. An indexed active-work
predicate excludes settled receipts.

Every send rechecks the payment, order, brand/customer/channel binding, holds,
recipient and messaging window. It reserves its provider attempt before I/O.
Concurrent workers and repeated verification cannot credit or send twice.
Ambiguous transport results remain held; a signed Meta callback correlated by
payment/step and actual channel can recover accepted delivery without replay.
Late failures cannot override delivery/read evidence. Definite provider rejection
is visible for review rather than falsely called a success.

Confirmation and form share the existing once-per-order form guard. A previously
accepted form is reused, while an occupied guard with no acceptance evidence
requires delivery review. Within the reply window the acknowledgement is a text
followed by the approved branded form template. Outside the window, a missing
CarbonCraft details form uses the existing approved combined payment/details
utility; other unsupported cases remain visibly blocked instead of sending
free text out of window.

An actual reviewed proof source is bound to the event. Only its obsolete
inference turn is cancelled, and its acknowledgement marks that proof answered.
A later unrelated customer question remains queued.

## Ownership and pickup

Current chat ownership is preserved. The founder was asked separately whether
ordinary temporary human ownership should automatically return to Mira; no
answer or default selection is treated as approval. The transactional sends
themselves need no second Mira instruction.

A completed explicit supervisor-verification event grants the existing pickup
invitation/PDF sender permission for that exact ordinary agent-held chat, without
resuming the conversation model. Customer STOP, human-only requests and
uncertain competing effects still hold it. No general autonomous ownership
override or permission for arbitrary past orders is added.

MetalExpress collection eligibility also accepts the matching supervisor bank
receipt: verified amount, order/brand/customer, UPI/bank method and a recorded
admin approval must agree. Screenshot classification alone remains insufficient;
its existing captured/refund-adjusted Razorpay contract is retained. Pickup
address/customer/courier verification and production cutoffs remain required.

## Dashboard and scope

The order details panel shows pending, sent, blocked or uncertain next steps and
the practical reason for a hold. Metadata-only review of an already-paid proof
does not credit or announce another payment. New events arise from fresh actual
verification; no bulk replay of historical paid orders is performed.

The only schema addition is the active-work index in
`post_payment_followup_001`, after `payment_proof_capture_001`. Sender recovery,
manual-send reservations and private/public Mira dispatch share the same
in-progress/uncertain-send guard. No website, pricing, acquisition, greeting or
unrelated scheduler cadence change is part of this feature.

## Validation and release

**231 backend/pickup checks passed** against the actual immutable candidate:
138 receipt, proof, handback and native-payment checks plus 93 forward-pickup,
MetalExpress, operations and tracking checks on separate disposable databases.
Coverage includes stored advances, paid details, ordinary human ownership,
STOP/human-only, wrong binding, queue loss, uncertain/rejected sends, duplicate
workers, signed callbacks, preserved unrelated questions, and actual pickup
gates. The additive index migration and read-only release contract passed on the
isolated schema. Production TypeScript/build and source/exact-image desktop and
mobile bank-verification/reload/filter/continuation-display checks passed with
all customer/financial operations intercepted.

Initial failures came from synthetic fixture naming/import/attachment fields,
a deliberately left-queued synthetic question interfering with a later global
claim test, and copied production rollout values in an off-by-default pickup
test. They were corrected in test isolation without changing production
ownership or rollout settings.

Rollback checkpoint `4f9fe31`. Release uses scoped overlays on the distinct
current API/queue/scheduler images and the current dashboard. All prior runtime
Python hashes, environment values and compiled release hashes must match after
cutover under the shared release lock. Schema, durable checkout/journey, pickup,
inbound and post-payment contracts are checked on the immutable backend images;
the dashboard API/auth/CORS contract is checked too. Host workers drain and
freeze/thaw for cutover; their code and model remain unchanged.

Private manifests, tests, customer read-only evidence and exact rollback
configuration stay in
`output/customer-support-pilot/post-payment-2026-10-11/`. Preserve receipts,
event states, sent messages, pickup intents and the additive index on code
rollback. Never reset an unknown send to replay it.
