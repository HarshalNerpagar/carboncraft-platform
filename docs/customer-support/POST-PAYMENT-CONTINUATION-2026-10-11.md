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

## Final production verification and complete details handoff

The main continuation release `f72f08e` deployed **21:51:58 IST**. Live inspection
then found the last missing transition: the secure form promoted only Pending
orders, leaving a previously verified Advance received order unchanged after its
real details arrived. Implementation `7ce476a` now confirms Pending/Advance
received only with verified funds meeting the stored advance and no pending
verification flag. Production/dispatch states retain their progress.

**69 additional final checks passed** on the actual API image, including six
specific verification-before-details cases across ₹500/₹1,000/₹1,400 and
underpaid/unverified/already-in-production cases, hosted checkout and UAE cases.
The complete handoff deployed **22:06:59 IST**. Its preflight initially rejected
copying the API checkout file into workers because their preserved variants lack
that API-only advance-offer dependency. No rejected image was switched. The
final overlay changes the same condition in each actual runtime's own file,
retaining all other checkout features.

Final immutable images:

- API: `sha256:fd958682c8f47bc5acdb8ea500bce4261c117e0adb7533228d8cc6dc8860dddd`.
- Queue: `sha256:34d9fc9b321739b29247b7ca4958fff4a8c9ee10f9f155be5cb4790c2ec3052a`.
- Scheduler: `sha256:fad99e6f4b206a3e6d4078201090b8bfb9c0ad3dcc27517e22f8bb2906de88e1`.
- Dashboard: `sha256:434bfb867335d666ff15d7f5add5c270cccef4ebc3b72a172e7c67bec03df9fc`.

All source/dependency Python hashes match (4,274 API and 4,272 in each worker)
and all 23 dashboard release files match. Runtime environments are unchanged.
Every backend image passed schema, checkout/journey, pickup, inbound and
post-payment preflights before and after its cutover; dashboard API/auth/CORS
checks pass. Four containers are healthy; host workers are active/unfrozen.
Public readiness and normal recovery-cron executions are healthy.

The reported buyer's form had already been sent through the earlier manual
follow-up, and the customer submitted genuine details at 20:38 IST. No receipt,
form or historical payment was replayed. After validating the saved verified
₹1,400 advance, the required amount, submitted details and absence of a hold, the
one stale order status was reconciled to Confirmed with a system audit. Funds,
customer data, pickup confirmation and shipping progress were unchanged; no
customer message was sent by that repair. Authenticated final desktop/mobile
and reload checks show the real Confirmed order without page errors or
forwarded financial/customer writes.

The private original and second-stage immutable rollback configurations remain
in the evidence directory. A code rollback must preserve the actual customer
form, verified receipt, audit, status reconciliation and all delivery/pickup
history. No old image's missing feature should be reintroduced by a blanket
rollback.
