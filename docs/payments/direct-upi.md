# Direct UPI payment links

Manual verification phase. No bank API, automatic settlement confirmation, or WhatsApp sends occur in this flow.

## Staff workflow

- Inbox → customer sidebar → order → **Collect via UPI**, or Orders → open order → Payment Summary.
- Create a link for an amount up to the current outstanding balance. Copy its prepared message and paste/send it in the normal customer conversation.
- Customer opens `/pay/<private-token>`, checks the named recipient, pays via supported UPI intent or the locally generated QR, returns and chooses **I've paid**.
- Customer opens the prefilled WhatsApp message, manually attaches their screenshot and presses Send. A click-to-chat link cannot attach or send that screenshot automatically.
- Admin opens **Verify receipt**, checks the actual receiving account and the order, enters the 12-digit UPI UTR and exact received amount, and confirms. Only this step writes a successful ledger payment and updates order balances.
- Different amounts, excess payments or unrelated pending manual payments require staff reconciliation. Never certify a payment from a screenshot alone.

## Configuration

Admin-only gear button in the UPI panel configures the brand's UPI ID, recipient name, account type, and digits-only WhatsApp destination. Profiles are disabled until configured. Details are snapshotted on each request. Changes to the receiving ID/name disable existing unpaid links rather than silently redirecting their money. Disable the profile to pause unpaid checkouts.

Production recipient/destination are configured in the database, not hardcoded in the application. The user's test WhatsApp number is separate from the production screenshot destination.

UPI intent acceptance depends on the app, browser and receiving account; personal IDs may reject merchant-like app launches. QR and copy-ID remain available. Physical Android/iPhone checks are needed before treating app launch as universally supported. The app's registered bank payee name cannot be overridden by the checkout branding.

## Safety and lifecycle

- 256-bit random private URLs; no public customer phone, address or message data.
- Dedicated customer HTML metadata, no indexing, no referrer, no response caching; no agent auth/WebSocket boot on public pages.
- Requests live in `upi_requests`, separately from ledger `payments`. Public reports never credit money.
- Expiry/closure disables this checkout, not the bank account: a previously saved QR can still receive money without bank API controls. Reconcile late receipts manually.
- Seven-day payment-link expiry; expired links can still report an already-made payment. Admin can confirm a real late receipt if amount/balance still match.
- Order row locks serialize link creation and this flow's confirmation. Repeated confirmation is idempotent. Unique request UTRs prevent concurrent reuse; existing ledger UTRs are checked as well.
- Balance changes invalidate old payable links. Cancelled/refunded orders cannot accept new requests. INR only.
- Reporting disables further payment controls. Profile edits and public reports do not automatically send customer messages.
- Up to 30 most recent requests are shown per order. A second active identical request reuses the existing link; a changed requested amount closes prior unpaid requests.
- Existing pending manual payments must be resolved before requesting/confirming another payment, to avoid crediting the same unverified advance twice.
- Administrative confirmation records actor, timestamp, amount and UTR. Future bank integrations should use the same request/ledger separation.

## Validation

`cd dashboard && node tests/upi-checkout.mjs` tests desktop/mobile checkout, auth isolation, lazy QR, copy-ID, public report vs confirmation, closed/error states and CRM create/verify controls with synthetic traffic only.

`backend/tests/test_upi_checkout.py` runs only against the isolated `*_qualification_runtime_test_20260921` PostgreSQL database; it refuses production. Covers actual HTTP, API-key exemption, permissions, concurrency, ledger preservation, duplicate references and expiry/recipient/balance changes. Run `test_d01_payment_truth.py` alongside it for existing money semantics.

Migration `direct_upi_001` adds only two new tables. Rollback by restoring previous backend/dashboard images while retaining tables and audit records; do not drop tables after real receipts are recorded. Pre-change git checkpoint: `d89f9fe`.

## Release 2026-09-24

Feature commit: `fbf96ce` (the backend request/model groundwork was also captured by the concurrent workspace checkpoint `d03e1ae`).

Deployed backend/dashboard tags: `carboncraft-backend:direct-upi-20260924`, `carboncraft-dashboard:direct-upi-20260924`. Rollback tags: corresponding `before-direct-upi-20260924` tags. Both services verified healthy; public checkout HTML returns 200 with private/no-index headers, invalid tokens return 404 without requiring staff login. Migration applied to `direct_upi_001`; CarbonCraft profile enabled with the user-supplied recipient and production WhatsApp destination.

Because unrelated UAE work was progressing in the shared checkout, release artifacts preserve the previously running backend and dashboard and overlay the UPI feature only. The dashboard release context is `/tmp/cc-upi-dashboard/dashboard`; backend context is `/tmp/cc-upi-release`. This avoids shipping incomplete unrelated currency work. The shared Git history retains both sets of work.

Validation: 19 backend checks passed (UPI integration plus payment truth tests); browser checkout and CRM component checks passed. No real customer payment requests or outbound messages were generated. Physical-device UPI app acceptance for the personal receiving ID remains a user acceptance check; no real money transfer was performed.
