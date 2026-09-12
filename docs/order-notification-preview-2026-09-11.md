# Website order notification fix — production release

Status: deployed to the production backend and queue worker on 2026-09-11 after
the owner's approval. Both services and the public API health endpoint are healthy.

## Approved copy refresh — 2026-09-12 IST

The owner approved richer emoji/formatted copy with the optional real-card-details
note and the same single Add card details button. Registered a NEW utility/en
template `order_confirm_details_v2`, Meta ID `1303253881776527`; initial status
PENDING. The opening `🎉 *Order Confirmed!*` is in the body, without a duplicate
header. Four body parameters and the signed URL button are unchanged.

Source is staged for v2; the running backend and worker still use approved v1.
Do not rebuild/deploy the staged sender while v2 is pending. Once approved, use
`preview_order_messages.py` to validate the exact approved body and existing form
link and send one preview to the owner's +91 8149804558 before rollout. Production
activation is already authorized. No v2 preview has been sent yet.

37 isolated checks passed for confirmation payloads, card-details scheduling and
brand routing. Both currently running production services are healthy.

## Current production: one combined template

The owner subsequently requested ONE message, combining order confirmation,
selected design, amount paid, and the Add card details button. This supersedes the
two-message / 10-minute reminder rollout described below (retained as test history).

Created `order_confirm_details_v1`, Meta ID `2000613250638732`, language `en`,
UTILITY category. Meta approval was verified before rollout. Its definition is
`combined_order_registration_payload()` in `order_message_templates.py`.
It has four body parameters (name, order number, design, amount paid) and one
dynamic URL button (the existing signed order-details token).

The combined sender is live. It resolves the matching brand/order and generates
that order's signed details token. Missing orders/tokens fail without an invalid
send. CarbonCraft's separate automatic details-message gate is disabled, including
when old queued jobs execute. Other brands and manual details requests retain
their existing behavior.

Final combined preview was sent to +91 8149804558 at 15:44 UTC (21:14 IST), and
received a delivered receipt. CRM message ID:
`0da15686-9294-4160-8875-8d3cdc95110a`. It used the owner's historical
CC-2601-0068 with test copy and ₹0; no new order/payment was created.

75 final isolated regression checks passed, including payment verification,
combined-template payload/token handling, queued-message suppression, receipts,
brand attribution, and the existing three-card greeting.

Rollback image tags (retain until the release is accepted operationally):
`carboncraft-backend:before-combined-confirmation-20260911` and
`carboncraft-queue-worker:before-combined-confirmation-20260911`.

The sections below record the earlier two-message investigation and preview;
they are superseded by this single-message production release.

## Confirmed failure and fix

CarbonCraft's approved `order_confirm` template is `en_US` with four body values:
customer name, order number, selected design, amount paid. It has no URL button.
The old request supplied three values and a button; Meta rejected it with 132000,
then the plain-text fallback failed outside the customer-service window.

The staged sender uses the correct approved template payload and no text fallback.
It normalizes recipient numbers, avoids the placeholder greeting “Hi Customer”,
and records API acceptance separately from delivery receipts.

## Card-details flow

- Production-ready default remains approved `card_details_request_v2` (`en`).
- Both browser checkout and Razorpay recovery schedule the same 10-minute reminder.
- For CarbonCraft, paid orders in either service type are eligible while their card
  details remain missing; unpaid, completed, refunded, cancelled and fulfilment
  orders are excluded. Other brands retain self-transfer eligibility.
- The worker rechecks eligibility immediately before sending.
- Definitive rejections release only their own duplicate-send claim; ambiguous
  transport failures retain it for review. Retries are bounded.
- Confirmation and details delivery failures release only the matching attempt's
  claim. A late failed receipt cannot override a delivered/read receipt or unlock
  a newer attempt. There is no uncontrolled automatic resend loop.
- Missing brand channels cannot silently fall back to another brand's sender.

The live website already strips the extra literal placeholder in the legacy v2
button URL. The clean token route and real form were verified read-only. An earlier
backend-only check overstated the effect of the malformed template URL.

## Optional new template

Registered `card_details_request_v3`, Meta ID `2669358683514350`, as a separate
UTILITY template. It was PENDING at test time and is not the default send template.
The existing live template was not edited.

Body:

> Hi {{1}}, your CarbonCraft order {{2}} is confirmed.
>
> Please add your card engraving details and delivery address so we can prepare your order.
>
> If you have already submitted your details, no further action is needed.

Button: **Add card details**, `https://carboncraft.in/card-details/{{1}}`.
Use `scripts/prepare_order_details_template.py` to inspect registration status;
do not enable v3 until Meta reports APPROVED and the owner reviews its preview.

## Owner-number live test

- Sender: CarbonCraft, +91 89990 10753.
- Recipient: owner-provided +91 8149804558.
- Sent 2026-09-11 at approximately 20:41 IST, using the staged sender in a separate
  one-off process. The running production services were unchanged.
- Last inbound WhatsApp message was 2026-09-09 13:56 UTC, over 24 hours earlier.
- `order_confirm` and `card_details_request_v2` both received delivered receipts.
- Test reference: `TEST PREVIEW / CC-2601-0068`; example amount ₹0, no purchase.
- The button opens the owner's existing historical order CC-2601-0068. No new
  order/payment was created, and no form submission was performed by the test.
- CRM message IDs: `a1934bdb-4be2-4ea6-b33b-4460605d1fce` and
  `ee167e03-549d-4aab-a05d-bda4fc0a4a51`.

The test exposed an existing cross-brand CRM logging bug. The two preview records
were reassigned to the owner's CarbonCraft conversation only; the staged logger
fix prevents new records being attached to a different brand's newest thread.

## Validation and remaining rollout gate

66 combined confirmation, details, receipt/Redis, CRM routing and payment-verification tests
passed in isolated network-disabled containers with dummy configuration and a
dedicated temporary Redis server. Uncertain confirmation outcomes retain their
send claim as well. The underlying client's existing transport retry policy is
unchanged; the fix reduces duplicate risk but does not promise exactly-once delivery.

The owner subsequently approved production and the combined release above is live.
No bulk resend of historical missed confirmations was performed. SMTP remains
unconfigured; these changes establish WhatsApp delivery, not email delivery.
