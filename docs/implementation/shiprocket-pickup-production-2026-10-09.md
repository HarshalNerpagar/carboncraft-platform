# Automatic forward pickup production — 9 October 2026

The founder explicitly authorised sending the reported paid buyer the secure pickup form and enabling the automated flow for future orders. This supersedes the earlier founder-trial-only rollout restriction. It does not authorise booking without customer address confirmation and genuine courier verification, reopening every historical pickup, or changing payment terms.

## Production scope and mechanism

`SR_FORWARD_PICKUP_ENABLED=true` and `SR_FORWARD_PICKUP_NOTIFICATIONS_ENABLED=true` are active in the API, queue and scheduler. The prospective cutoff is **9 October 2026, 19:35:14 IST**. New eligible India full-service pickup orders enrol automatically after their applicable advance is verified. The stored `order.advance_amount` governs eligibility, including valid signed website advance offers; no blanket ₹1,000 requirement, COD change, price change or extra pickup charge was introduced.

One founder-selected pre-cutoff order is included through the exact UUID setting `SR_FORWARD_PICKUP_EXISTING_ORDER_ID`. The setting applies only with global production enabled and a configured cutoff. Other historical/manual and DTDC requests remain excluded. The old prospective single-order pilot setting retains its original cutoff contract.

After a paid buyer saves an address, the separate durable `whatsapp:form:v1` outbox sends the secure pickup link to that order's WhatsApp buyer. The form is already filled from the saved address; the customer confirms it and, if necessary, enters the genuine Shiprocket courier SMS code on that form. Sending or viewing the link starts neither an OTP nor a courier booking. The existing order-details form also embeds the pickup phase, so customers who continue immediately do not need another invitation.

Known-unsent invitations are cancelled when the customer has already advanced. Concurrent workers send once; uncertain attempts remain held for receipt reconciliation. Verified callbacks restore form invitations as TEXT messages and collection labels as DOCUMENT messages through separate callback prefixes. STOP, actual human ownership, missing contact/channel and messaging-window rules remain enforced. Explicit matching provider receipts distinguish acceptance, delivery and reading.

The existing worker then creates one forward shipment from the customer to Nashik, confirms the pickup schedule and obtains the PDF. A separate outbox sends that label after real scheduling evidence exists. Air-only selection and DTDC → Delhivery → Blue Dart → other eligible air priority remain unchanged. Outbound finished-card shipping stays separate.

## WhatsApp approval and current-order verification

Meta approved the exact **`pickup_confirm_address_v2`** utility template with a dynamic secure URL button. Its copy is transactional saved-order/address confirmation. The first template draft was rejected for category classification and was not used to send any customer message; the approved second version leaves the courier SMS instructions to the form. The existing **`pickup_scheduled_v1`** document utility remains approved for the PDF.

Before enrolling the selected order, read-only checks covered its local pickup/DTDC/shipment ledgers, related orders, all 323 registered Shiprocket pickup addresses and all 50 visible provider orders. No duplicate collection origin, address or order reference was found. The seller session required renewal; normal password/device login on the VPS renewed it successfully with account identity verification. No security bypass, owner code collection or customer OTP request was needed for this renewal.

The selected buyer's pickup invitation was sent and a genuine delivery receipt was recorded. At verification the collection remained `awaiting_confirmation`: no OTP, provider order, AWB or label had been manufactured. Exact customer identity, signed URL and delivery evidence stay in private output files. Mira's existing buyer/brand-bound inbound context replaces the legacy staff-call explanation for this enrolled order.

## Release and validation

Five scoped backend files were overlaid on the current distinct API and worker images, preserving the latest Sol model, confident-estimate guidance, durable checkout/journey and signed advance comparison. No website, Pixel, advertisement, greeting or unrelated scheduler cadence was changed.

- API: `sha256:bf40f304d2177da47487a9f214035f1338c4778eb03b388268896151d6d76701`.
- Queue/scheduler: `sha256:020e01debf99e246b4e84dc3fcff9cf9c55791c238774748ba0ea1830fc9dfbb`.

The actual API candidate passed **212 focused isolated checks**, and the worker candidate passed **55** relevant checks. These include concurrent invitations, uncertain outcomes, receipt recovery, phase-advance races, explicit older-order scope, signed-advance eligibility, ownership and STOP, booking/receipt/tracking safeguards and privacy. Schema, checkout and pickup preflights passed for both immutable images before and after recreation. Intended hashes and eight untouched checkout/Mira/queue/scheduler files were verified per service; host units were drained, frozen for cutover and restored active/unfrozen under the shared release lock.

Live authenticated dashboard login/reload, production banner/counts and the selected customer's public mobile form were verified read-only. Its address was prefilled, PIN lookup succeeded and city/state were non-editable. No browser confirmation, OTP or fake payment/conversion was issued by verification. Physical collection remains a future carrier event, not a claim established by a delivered form.

Persistent production settings are stored in the canonical private `.env`. Immutable deployment/rollback configurations, preceding environment backup, duplicate checks and genuine message evidence are retained outside Git under `output/pickup-production-activation-20261009/`. Rollback must preserve buyer messages, payment records, collection intents and uncertain effects; never delete them or replay a send to clear an error.
