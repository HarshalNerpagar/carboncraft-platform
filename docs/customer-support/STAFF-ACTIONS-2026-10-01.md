# Reviewed order tasks in Work with Mira

The private panel could draft text, images and approved guides, but had no financial or order command executor. A founder instruction confirming a received QR advance therefore produced more advice instead of updating the existing order.

## Available workflow

Open **Mira → Assign a task**, or **Context & tasks → Assign a task to Mira**. Ordinary private instructions can also prepare a task. Supported first commands:

- Record a received UPI QR **first advance**, confirm the existing order, send payment/order confirmation, and send the approved card-details/delivery form if still needed.
- Send the approved details form for an order whose payment is already verified.

Mira prepares the action from the current staff instruction. Staff see the exact order, payment amount, before/after paid balance and status, and intended notifications. An admin enters the received bank reference and confirms receipt before executing a payment task. Customer screenshots and customer claims cannot verify funds by themselves. No additional model call is needed for execution, panel polling or notification dispatch. The team retains control afterwards.

The task executor is a bounded backend command interface. It does not expose arbitrary SQL, unrestricted order edits, refunds, shipment booking or production approval. Additional payment receipts and orders already in production still use the orders page. Historical ready text drafts do not become executable commands automatically.

## Integrity and delivery

- Authentication, brand/customer/conversation ownership, staff assignment, messaging window and opt-out remain enforced. Only admins can verify QR funds.
- The review is bound to current conversation context and an order/payment snapshot. Changed amounts, ledger or conversation require a fresh review.
- First advance, status, immutable order audit and durable private action commit atomically. Reference locking and duplicate-reference checks prevent a receipt being reused. Double clicks and repeated approval requests cannot credit twice.
- Manual QR payments have their own receipt record and verification provenance. Previous native/hosted requests retain their provider identity; later successes require reconciliation instead of silently adding another advance. Mira's payment context follows the verified manual receipt rather than the old pending request.
- Paid pickup orders enter the existing address verification intake. This does not book a courier or assert an address has been verified.
- Confirmation and details-template delivery have separate durable attempt states. Each attempt is recorded before contacting WhatsApp. Unknown outcomes never auto-retry, and do not roll back money that was actually received. Definitive template rejections release only that attempt's shared template claim; accepted templates register delivery tracking.
- The existing shared template guard prevents competing website reminders from sending a second form. A suppressed send is shown as already requested, not claimed as a new delivery.
- The UI shows the saved order change and each notification outcome separately. An interrupted execution or ambiguous send requires technical review before another send; there is no automatic replay or financial reversal. Known rejected notifications permit the team to continue after review.

## Affected live order

Under explicit founder authorization, the existing affected order was updated with a separate ₹1,000 UPI QR receipt and status Confirmed, leaving ₹3,499 due. Both the confirmation and `card_details_request_v3` template were accepted, delivered and read. Founder attribution and order audit were saved; no duplicate order or charge was created. The chat remains under human control. Identifiers and receipt evidence stay in the ignored private output folder.

## Validation and release

16 new disposable-PostgreSQL tests cover read-only proposals, explicit admin verification, stale context/ledger, wrong-order scope, duplicate/concurrent execution, provider ambiguity, exact template delivery, duplicate form suppression, delivery tracking, later native reconciliation, corrected payment context and paid pickup intake. Existing private collaboration, resources, generated-image, native and hosted payment checks also passed (85 checks); subsequent focused accounting regression runs passed after the context changes. Desktop/mobile browser checks passed (43 assertions) with all writes mocked. Three subscription model trials, with no customer sends, selected the QR task, details-form task and read-only summary correctly. Production dashboard build, focused lint and source checks passed.

No migration or model change. Rollback checkpoint `1a805fb`, tag `codex/before-mira-staff-actions-20261001`. Only seven backend files and the dashboard are overlaid on each running service image. Unrelated bridge, courier, printer and website changes are excluded. Per-service rollback images, model trials and private verification evidence are under `output/customer-support-pilot/staff-actions-2026-10-01/`.

Production verification: all four services are healthy, both subscription workers active, and deployed file/build hashes match. Authenticated read-only browser checks confirmed the affected order's status and amounts, the task entry point, review controls and mobile layout, with no page errors or failed Mira requests. Task preview fixtures existed only in browser responses; business mutations were blocked. A verification-script teardown race was fixed before the clean rerun. Live Mira payment context reports the QR receipt as verified/success, received ₹1,000 and balance ₹3,499.
