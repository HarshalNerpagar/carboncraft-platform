# Payment screenshot capture and passive review

The founder requested that incoming customer payment screenshots appear on their orders, with a visible verification indicator and no new notification. A screenshot is evidence for bank verification, not verified funds.

## Mechanism

Incoming customer images (including image documents) in the production Mira scope with an existing active customer/brand order enqueue a durable, unique source-message capture. This happens before the chat ownership guards. A small, separate Sol vision turn distinguishes transaction receipts from QR requests and artwork; it has no customer-send or financial tool. Bounded retries retain the original source and surface exhausted or ambiguous cases privately.

The server selects an explicitly referenced or uniquely matching owned order. Multiple unresolved orders require an internal linking review; the model cannot invent an order binding. The classified image hash must match the source when archiving. Full-resolution originals are copied to the persistent protected media volume and served through staff-authenticated downloads, rather than public upload URLs. Source-message uniqueness prevents repeated webhook/worker delivery from producing duplicate attachments.

The order response and inbox context distinguish receipt-review metadata from recorded payment state. A receipt-only order appears in the existing Needs verification queue, with “Verify screenshot” and “Payment screenshot · verification needed” labels. Order details show the original image and its received time; attachments identify payment evidence separately from artwork. Verified advances and existing buyer status are retained when a later balance screenshot arrives. Failed-payment screenshots are retained as evidence without opening a payment-verification state.

Only the existing supervisor bank-verification operation records funds. It marks the selected screenshot reviewed; another unreviewed image remains visible. Already fully paid orders have a metadata-only review action which cannot add funds. Receipt capture publishes an order-cache refresh event, with no toast, browser notification, WhatsApp send, Purchase event or change of chat handler.

## Boundaries

Receipt classification operates when an existing scoped order receives an image. It does not broadcast to old leads, silently verify screenshots, guess between multiple unresolved orders, fetch arbitrary remote customer URLs, or backfill all historical artwork. The reported historical receipt is separately selected for evidence-only recovery after release. Pricing, stored advances, greetings, follow-ups, website acquisition and carrier workflows are unchanged.

## Release and rollback

The release uses scoped overlays of the distinct current API, queue and scheduler images, plus a dashboard built with the canonical production API configuration. It preserves all unrelated runtime Python hashes. Additive Alembic revision `payment_proof_capture_001` follows `whatsapp_webhook_inbox_001`; its upgrade is tested against an isolated clone of the current production schema, with no customer data. Worker completion routing and accounting support the separate evidence job.

Cutover requires the shared release lock, drained/frozen host workers, exact-image schema/checkout/pickup/inbound/dashboard preflights and source/environment verification. Retained rollback configurations restore the prior images and worker file; preserve the additive evidence schema and originals on rollback. Private release manifests, schema clone, customer evidence, model trials and browser artifacts are under ignored `output/customer-support-pilot/payment-proof-capture-2026-10-10/`.

## Verified production outcome

Implementation `aab0563` was released on 10 October at 23:58 IST. All four services are healthy; API/queue/scheduler exact-image schema, durable checkout, pickup and inbound-media checks passed before and after cutover. All intended files and 1,088 unrelated Python hashes across the distinct runtimes were preserved, alongside the exact environments and Sol model. The installed worker is updated, active and unfrozen. Dashboard production API/auth/CORS and 23 compiled file hashes were verified.

Validation: 125 focused checks against the actual immutable backend image, a further fully-paid metadata-review/replay check, 33 offline worker checks, five actual Sol image-classification trials, 18 dashboard configuration checks, desktop/mobile receipt-flow tests and five private-panel browser regressions passed. The schema upgrade passed on an isolated clone of the current production schema, without customer data.

On 11 October the specifically reported historical receipt was classified and attached on its first worker attempt. Its full original bytes and original received timestamp matched; no customer message was sent. Staff had already confirmed the payment before capture, so its existing funds, fulfillment status and chat owner were preserved. It now has a metadata-only screenshot review action. Read-only live desktop/mobile browser verification confirmed the actual authenticated image, attachment list and verification queue; anonymous download was rejected and no customer/financial writes occurred.

Immutable production images: API `sha256:b3b069e02ff3b5043ccac73666e68828d8393221b1d2cd613e75cc1f056c6a8f`; queue `sha256:e81c9c9df1e87915038f2db77200cb68ace6b46b768b1787ef106ed487a6587e`; scheduler `sha256:9334a78c1900f63c587f53bd519ffb292cfc5c99f0b8b8fa4a767687fdf79636`; dashboard `sha256:902b833ace295209c8fa866a4878afd2e5acc765872de16cda11ab1bb57a8503`. Prior image identities, exact rollback environments and the prior host worker remain in the private release manifest.
