# MetalExpress automatic forward pickup — 10 October 2026

The founder authorised extending the working self-service collection flow to MetalExpress, enabling it in production and sending the selected existing paid buyer their secure form. This is original-card transport from the customer to the Nashik workshop; finished-card delivery remains a separate shipment.

## Production scope and customer journey

MetalExpress enrollment and notifications are enabled independently in API, queue and scheduler through `SR_ME_FORWARD_PICKUP_ENABLED` and `SR_ME_FORWARD_PICKUP_NOTIFICATIONS_ENABLED`. The prospective cutoff is **10 October 2026, 11:30:07 IST**. Exactly one founder-selected earlier order is included through `SR_ME_FORWARD_PICKUP_EXISTING_ORDER_ID`. Other historical, manual, cancelled or DTDC collection attempts are not silently reopened. CarbonCraft's production flags, original cutoff and selected earlier order remain unchanged.

New eligible full-service orders with paid pickup enroll after verified payment and a saved address. Eligibility respects the stored advance amount. MetalExpress payment evidence additionally requires a successful, verified, captured INR Razorpay receipt bound to the same order and brand, with sufficient net funds after refunds and duplicate receipt handling. This release does not change checkout prices, advances, COD terms or accounting.

The customer receives a MetalExpress WhatsApp utility message with a secure `metalexpress.in/pickup/forward/` form. Their address is prefilled; they confirm it and enter the genuine courier SMS code on that form if required. Opening the form does not send an OTP or book a courier. The normal MetalExpress order-details journey also exposes the collection phase. PIN lookup fills non-editable city and state. Mobile screens show progress, verification, scheduling and exception states.

The existing durable worker verifies the origin, creates one forward shipment, requests scheduling, generates the label and sends the PDF only after scheduling evidence exists. Air-only selection remains DTDC, Delhivery, Blue Dart, then other eligible air services, within the existing rate limit. An unavailable eligible service or uncertain provider result remains visible for review rather than silently choosing surface or repeating a booking.

MetalExpress uses its actual registered Shiprocket `work` profile as the workshop destination. Address, contact and postcode come from that profile; the recipient alias and inbound SKU identify MetalExpress. A registered destination being inactive for origin pickup does not invalidate its use as a delivery address. Booking references, signed URLs, PDF names, notifications and sender binding are brand-specific.

## WhatsApp and operations evidence

The separate MetalExpress WhatsApp account approved both exact utility templates: `metalexpress_pickup_confirm_address_v1` (secure URL button) and `metalexpress_pickup_scheduled_v2` (PDF document). The routed sender is verified against that account before sending. Existing ownership, STOP, messaging-window, recipient and durable outbox protections apply. Unknown outcomes require receipt reconciliation, not blind retries. No customer label was used as a template-review sample.

Read-only checks of the selected order's payment, local collection ledgers, related orders, registered origins and provider shipments found no existing duplicate collection. Its single invitation was accepted and a genuine `sent` callback was recorded. At release verification a recipient delivery/read receipt had not yet arrived. The correct MetalExpress sender and order/brand binding were verified. The collection remains `awaiting_confirmation`; no OTP, provider order, AWB or pickup was manufactured on the buyer's behalf. Exact identity, signed URL and receipt evidence remain private outside Git.

The shared pickup desk returns the actual brand, correctly scoped customer link, collection state, message receipts, carrier history and separate staff workshop-receipt evidence. Existing buyer/brand-bound support context remains available to Mira. A sent form is not proof of collection or physical workshop receipt.

## Immutable release and validation

Implementation commit: `4af32e3da1656b515ad8449aa87ac2d806934ae5`.

- API: `sha256:130209dc82077a967aa9620c5d200718edf9e36fbd7353b74a969d54f01a3ae7`.
- Queue/scheduler: `sha256:6e559b0f4e1f30005ac4457ce291387f4d821a8eb87ae9d16fadae206c9a8dc7`.
- MetalExpress website: `sha256:2085e1da21146443c4c797c818d64674e176081fe2cc40c780809892d3dfe0bc`.

The backend overlays preserve the distinct current API and worker bases, Sol, durable checkout/journey and existing CarbonCraft pickup. Both actual immutable images passed schema, checkout and pickup preflights before and after recreation. The API passed **244 focused checks**, workers **71** relevant checks. Eleven intended file hashes and eight retained checkout/Mira/worker files were verified in all three services. Cutover used the shared release lock, drained/froze host workers and restored them active/unfrozen. All services are healthy. No schema migration was needed.

The independent MetalExpress website was built using its canonical production configuration and `npm run build`, then overlaid on its exact current runtime. A MetalExpress-specific immutable baseline comparison preserves its original compiled checkout and instrumentation; its baseline does not contain CarbonCraft's GA/Pixel identifiers. This is not a claim that a new Pixel was installed or delivers events. Three checkout cases and two mobile/desktop collection cases passed with writes and external analytics intercepted. The verifier permits only known same-origin Cloudflare hydration helpers alongside compiled application assets; instrumentation-removal and request-boundary regression checks passed.

The deployed website passed public checks, with 143 compiled and 13 source hashes verified. Signed collection/order-detail routes have private no-store caching, no-referrer, noindex and restricted script/connect policies. Public homepage cache settings remain unchanged. Both required CarbonCraft production tracking/funnel checks passed after website cutover. The selected real mobile form loaded with the saved address, successful PIN lookup and locked city/state; verification did not confirm the address or request an OTP. Authenticated pickup-desk reload and the MetalExpress order's correctly branded link were also checked read-only.

## Rollback and continuation

Private canonical settings, release/rollback Compose files, preceding environment, approved-template evidence and verification artifacts are under ignored `output/metalexpress-pickup-production-20261010/`. MetalExpress website release files also remain on its own host under `/opt/metalexpress/releases/20261010-forward-pickup`.

Previous compatible backend images are API `sha256:bf40f304d2177da47487a9f214035f1338c4778eb03b388268896151d6d76701` and workers `sha256:020e01debf99e246b4e84dc3fcff9cf9c55791c238774748ba0ea1830fc9dfbb`. Previous MetalExpress website: `sha256:e65a7f9fbd456bb57e3aa4122f3cf2813b2eb823efd57e6fe5556af7619d0a81`. Use the retained configurations under the release lock and verify current concurrent features before rollback. Preserve intents, actual messages, receipts and uncertain effects; never delete them or resend merely to clear a UI state.

The selected buyer's next required action is address confirmation and courier verification. Only subsequent actual scheduling, PDF delivery, carrier scans and staff receipt establish those later milestones.
