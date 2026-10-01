# Checkout consent and inbox ownership, 1 October 2026

## Observed problem

An explicit customer request, “Ok send me the payment interface”, followed a teammate’s explanation of a ₹4,499 customised full-service card and ₹1,000 advance. The gateway always rendered another review question; its affirmative shortcut also did not recognise “Ok” plus “payment interface”. The next yes finally dispatched one native WhatsApp order-details request. The customer did not need another consent question for the unchanged quote.

The other reported catalogue message was human-authored, with no Mira run attached. It was not an unsolicited two-minute Mira follow-up. Conversation ownership cannot be inferred from the wording or author of the latest message alone.

## Behavior

- English/Hinglish requests for the current payment link/request/interface, including polite questions, accept an existing bound offer without another model call.
- When a customer explicitly asks to pay an advance after a price explanation by Mira or an identified teammate, the gateway compares the model’s computed quote with that explanation. Same-chat sent message, current burst, exact reply target, price/advance/service, quote freshness and available structured quote must agree. A yes to that explanation’s explicit payment question is also actionable. Failed or stale messages, different prices, changed service and ambiguous replies keep the review step.
- A valid direct request uses the same native request creation, ledger, outbox, payment verification and address-after-advance workflow. It records the customer message and accepted quote message as consent evidence. It does not mark paid, book a courier, or bypass human ownership. Existing orders/payments and uncertain delivery still prevent duplicate requests.
- The prompt tells Mira to set the payment action for an explicit request. Changed terms also use the bound payment review action, rather than an ordinary unbound “shall I send?” reply.
- Inbox now has a compact handling strip under the chat toolbar: **Mira handling**, **Human handling** with assigned name, **Mira paused/stopped**, **WhatsApp flow**, **Mira unavailable**, **Resolved**, or **No active handler**. Team-attention state is visible beside it. It reads real session/control state, not model inference or message prose.
- Status is fetched only for the open chat, refreshed every 15 seconds and on relevant invalidations/focus, and falls back to “Handler status unavailable” on fetch failure. It is separate from the expensive private-panel context fetch and uses no subscription inference.

## Validation and deployment

Passed: 151 focused backend checks, 18 payment/takeover checks and 60 final checkout/turn checks (overlapping suites); 25 panel and 13 long-thread browser checks; three final no-send Astra intent/schema/rendering replays; TypeScript/Vite build and focused lint. Results are recorded under ignored `output/customer-support-pilot/payment-ownership-2026-10-01/`. No customer messages or payment requests are sent by these tests. Existing customer requests are not replayed.

Authenticated live read-only verification showed **Mira handling** for the reported checkout chat and **Human handling** for the founder chat. Desktop/mobile had no overflow, page errors or failed Mira requests. Source hashes matched in all three backend services; dashboard and both subscription workers are healthy. Existing customer messages, requests and orders were not replayed or modified by verification.

No schema migration or model change. Deployment copies only the five changed backend files into each currently deployed service image plus the built dashboard; unrelated website, checkout-recovery and printer work is excluded. Exact prior service images are tagged `carboncraft-before-checkout-ownership-{service}:20261001`.

The direct path deliberately requires a fresh identifiable price/advance explanation; it does not interpret arbitrary quoted amounts as authorisation. International/COD/full-payment changes keep existing review rules. This is a checked consent path, not permission for the model to charge arbitrary amounts.
