# Preferred WhatsApp payment workflow

**Later implementation:** see [the deployed founder-pilot revision](PILOT-QUALITY-2026-09-29.md). Native receipt replay/amount/currency/monotonicity and scoped founder request concerns below have been addressed with automated tests. The original legacy send methods and hosted-link reconciliation are not broadly rewritten. Founder-only native sending still awaits verified product metadata; the audit below remains the historical rationale and wider-rollout checklist.

29 September 2026. Founder prefers using the existing WhatsApp payment-request/link mechanism instead of relying on manually shared QR codes. This is a source audit and proposed integration; no payment request, provider API call, customer message, or live change was made.

Subsequent current Meta research is in WHATSAPP-NATIVE-JOURNEYS-2026-09-29.md. In particular, the documented India native physical-goods payment payload requires shipping information, so do not assume the website's pay-first/address-after sequence can be reused unchanged. Richer checkout/Enhanced Payment Link features may require explicit account enablement; basic supported payment requests and an official hosted fallback remain separate choices.

The current native-payment contract also requires a unique reference for each order-details message, including later requests for the same business order. Separate business-intent/payment idempotency from message-level reference identity: a deliberate reissued native request must follow the provider's reference rule while remaining bound to the same accepted order/purpose, with earlier pending/paid attempts reconciled. “Reuse an existing request” must not mean violating native payload uniqueness or issuing a second collectible charge blindly. Hosted-link reuse is a separate mechanism.

## Existing mechanisms are distinct

| Path | Observed source behavior |
|---|---|
| Native WhatsApp payment request | `WhatsAppPaymentService` builds an interactive `order_details` message with configured Razorpay payment gateway. Methods cover a new payment order and an existing order's advance/balance. This is an in-chat payment message, not necessarily a hosted URL. |
| Hosted Razorpay link sent through WhatsApp | `PaymentService.generate_payment_link` creates a provider link. The balance-request method uses it for other brands when their channel is not the configured native-payment channel. Link creation itself can send provider SMS and enable provider reminders. |
| Separate UPI/QR checkout | Existing dashboard/inbox UPI collection controls and QR/manual verification are separate paths. They are not proof that the native-payment mechanism has been used or tested for every case. |

Source: `backend/app/services/whatsapp_payment_service.py:221`, `:464`, `:1076`, `:1204`, `:1345`; `backend/app/services/payment_service.py:670`; `dashboard/src/components/payments/UpiPaymentPanel.tsx`; `dashboard/src/pages/Inbox/components/CustomerPanel/OrderHistory.tsx:111`.

The generic `/whatsapp-payments/create` route validates against a legacy product catalogue and creates a new order. It must not be used as a generic “send a link” tool for an existing checkout/order. Catalogue/custom prices differ from the current storefront and founder policy. Source: `backend/app/api/admin/whatsapp_payments.py:37`, `:218`.

## Corrections needed before unattended use

1. **Exactly-once money accounting.** Native `process_payment_webhook` finds by reference and increments `balance_paid` on every success without an observed existing-success/transaction replay guard or row lock. The corresponding webhook wrapper does not add payment-event deduplication; ordinary incoming-message deduplication is a different path. Repeated success events can double-count balance and repeat confirmation messages. Source: `whatsapp_payment_service.py:821–1010`; `backend/app/api/webhooks/whatsapp.py:626–696`.
2. **Mismatch must remain unresolved.** If native webhook amount differs from the expected payment, the method flags the order but substitutes the expected amount, then still marks success/verification when the incoming status is success. A mismatch should instead enter reconciliation without crediting an invented expected receipt or releasing fulfilment. Source: `whatsapp_payment_service.py:868–924`.
3. **State transitions must be monotonic and evidence-driven.** A later failed/unknown status can mark the same payment failed after success; the wrapper maps unknown transaction states to failed. Preserve a verified successful receipt and handle later events explicitly. Do not announce fully paid/ready for shipping merely because one balance event succeeded. Source: `whatsapp_payment_service.py:926–943`, `:981`; `webhooks/whatsapp.py:654–665`.
4. **Explicit amount and brand binding.** New-order native service chooses brand from latest customer conversation. The basic existing-order and advance methods send via the globally configured native channel; the balance method has more explicit brand/channel selection. Bring all methods behind one scoped contract tied to accepted quote, order, payment purpose, customer, conversation/channel and currency. Reject foreign-brand and invalid-amount calls before provider work. Source: `whatsapp_payment_service.py:135`, `:450`, `:524`, `:1076–1343`, `:1392–1430`.
5. **Persist attempt before sending and reconcile uncertain results.** Several send methods create a pending row but commit after the external send and classify any exception as failure. Persist a durable attempt/reference and outbox action before dispatch. A timeout must not mint another charge/request or claim the original was never sent. Reuse an eligible request; replace explicitly when expired or superseded.
6. **Hosted links need payment purpose.** `generate_payment_link` validates with an advance enum, whereas `record_payment_link_paid` is designed around balance reconciliation and updates `balance_paid`. Do not route a new deposit through the balance reconciler unchanged. Persist and validate purpose, quote/attempt, amount/currency and captured provider identity. Preserve existing duplicate-payment checks but test concurrent receipt delivery as well. Source: `payment_service.py:670–728`, `:747–848`.
7. **One reminder authority.** Hosted-link creation currently sets provider SMS notification and provider reminders. Account for these when choosing the support scheduler's reminder policy, to avoid overlapping SMS/WhatsApp nudges or hidden sends. Source: `payment_service.py:694–711`.

Webhook signature verification exists in the WhatsApp and Razorpay ingress routes. The issues above are downstream business-accounting and orchestration gaps, not a claim that unsigned events are universally accepted. This audit did not reproduce these cases against a live provider or change payment data.

## Proposed single payment-request contract

`prepare_payment_request(order_id, accepted_quote_version, purpose, conversation_id, idempotency_key)` returns the expected charge, currency, payment mechanism, reusable attempt/reference and dispatch proposal. The model cannot supply arbitrary money or choose a different payee.

1. Resolve the accepted order/basket and current verified/pending payments. If already paid or a receipt is awaiting reconciliation, resolve that state rather than asking again.
2. Compute the required amount from the quote and payment plan. Keep deposit, product discount, optional ₹400 pickup and later balance separate. Discount does not authorize changing the required deposit policy.
3. Reuse the correct unexpired attempt, or create one idempotently. Preserve checkout-intent and direct conversation linkage. One basket recovered through WhatsApp must not become two orders when the original website attempt later captures.
4. Choose supported native WhatsApp Pay or an official hosted checkout for the actual brand/market. No personal-payee QR or hardcoded currency/template substitution. Both mechanisms pass the same ownership and send-eligibility checks.
5. Send clear purpose, order reference, total, pay-now amount, remaining balance and real expiry. Persist provider acceptance and delivery separately. Customers may pay later or switch apps; modal closure is not proof of failure.
6. Reconcile a trusted receipt exactly once. Validate reference, provider transaction, amount, currency, purpose and state. Persist the receipt and emit durable payment/fulfilment events before queuing a confirmation.
7. Cancel obsolete sales recovery jobs and advance to delivery-details/pickup readiness as appropriate. An incoming payment cannot establish design approval or physical QA.

For a price change or discount after a link has been issued, create a new accepted quote revision and explicitly handle the prior payable attempt. If the old amount arrives, reconcile it as an exception rather than silently applying it to a different quote or charging twice.

## Required acceptance checks

- Same success event twice and concurrently: one credit, one resulting confirmation/action.
- Wrong amount/currency/order/channel: reconciliation task, no fabricated paid state.
- Failure/unknown after verified success: no rollback of trusted receipt without explicit reversal evidence.
- Provider timeout after link creation or send: recover/reuse/reconcile, no blind duplicate.
- Accepted discount plus pickup: correct base reduction, full ₹400 pickup retained, consistent amount across chat/checkout/order.
- Recovered website attempt later captures: same intent/one commercial outcome, no second charge request.
- Deposit and balance links: correct ledger fields and payment-purpose classification.
- Already paid, claimed paid, expired link, changed quote and human takeover: correct suppression/replacement behavior.
- Brand/market switching and wrong-recipient request: rejected before external action.
- Provider reminders and support reminders: one intentional, logged customer-contact policy.

Implement and test these corrections before exposing payment actions to the agent. Existing QR payments/claims still need reconciliation during migration; preference for the new path does not mean historical pending receipts can be discarded.
