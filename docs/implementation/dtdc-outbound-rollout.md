# DTDC outbound release

This release adds a DTDC panel to CRM order details, direct booking with a saved address, and unique customer address links at `/delivery/address/<token>`. It covers workshop-to-customer shipping only. It was deployed to production on 2026-09-26 after the user requested deployment.

## Configuration and deployment order

1. Back up the production database with the existing backup procedure. Apply Alembic revision `dtdc_outbound_001` using the new backend image **before** starting the updated web/worker processes. The migration adds only tables and a provider column; existing shipments default to Shiprocket.
2. The migration imports the exact confirmed batch `7X123270319` through `7X123270348` under customer `PO4362`: 319 used, 29 available. It does not recreate the existing test shipment or associate it with an arbitrary CRM order.
3. Set `DTDC_API_KEY` in the VPS secret environment (never source control), `DTDC_CUSTOMER_CODE=PO4362`, `DTDC_PUBLIC_URL=https://carboncraft.in`, and `DTDC_ENABLED=true` for backend and queue-worker. Compose propagates these variables. Leave `DTDC_COD_ENABLED=false` until COD is separately validated. All new booking defaults to disabled.
4. Build/restart the backend and ARQ queue-worker with the same source version, then dashboard and website-next through the existing VPS deployment process. No new domain or provider-hosted infrastructure is required. Existing website server-side API-key configuration remains required.
5. Check `/admin/dtdc/config` as an authenticated agent. It must report enabled and 29 available if no further bookings have occurred. Check worker health: its cron drains durable due jobs at seconds 0, 20, 40.
6. Use an intended real outbound order for the first enabled booking. Verify CRM recipient/settings, one AWB allocation, delayed label readiness, private download, printing and native tracking. Do not use already-booked `7X123270319` for a new booking.

## Operator workflow

- From an eligible CarbonCraft order, open shipping details and select the DTDC panel.
- Set actual packed weight/dimensions and declared value. The suggested standard parcel is 300 g / 15 × 10 × 5 cm; declared value starts from that order's amount, not a global ₹3,999.
- Choose Create address link, then copy it to the customer. Generating/replacing a link claims the order for this shipping intent but does not allocate an AWB. A replaced link becomes invalid. The link expires after seven days.
- Alternatively, choose Book with saved address. Both paths share the same durable operation and order lock.
- Customer submits address, reviews it and chooses Confirm delivery. Their phone is normalized to ten digits for DTDC; CRM customer identity is not changed. The destination snapshot and order shipping address are updated.
- Worker reserves/sends one docket; label download/print becomes available after DTDC finishes sync. Refreshing the page does not rebook.
- Use Revoke link / release order before submission (or while waiting for stock) to release the order for Shiprocket. Once a docket is reserved/submitted, resolve that booking before switching provider; the app will not silently create a second shipment.

## Limits and exception handling

- DTDC serviceability is not available in the supplied API documentation. Operators explicitly choose DTDC for the route. Shiprocket remains an explicit alternative. No fabricated PIN coverage, rate, or automatic fallback is implemented.
- COD remains disabled by default. The schema keeps declared value and collection amount separate for a later validated rollout.
- Existing legacy Shiprocket links remain standalone and unchanged; use the new order-specific links for CRM-linked booking.
- DTDC booking rejection enters review. Timeout/crash enters uncertain and reconciles the same docket/reference; it does not repeat a booking or free that AWB. After ten unresolved worker attempts automatic reconciliation stops; staff may request another reconciliation. Correcting rejected requests, carrier cancellations and contact with DTDC remain manual operations in this release.
- Labels are privately stored in the database and streamed through an authenticated CRM endpoint. The print bridge uses the same stored PDF. No DTDC key or private label URL is sent to customer pages.
- Exact common tracking codes map to CRM transport states; unknown codes remain visible as native text. Outbound is marked shipped only on collection/transit events, not on booking. Terminal delivery stops polling. Broader event-code mapping should be verified with live DTDC examples as they arrive.
- Customer pages do not announce physical dispatch at booking, and no new automatic WhatsApp messages are sent. Address-link sharing is manual.
- Stock counter appears on the DTDC panel. Replenishment uses an explicitly assigned CSV: `python scripts/import_dtdc_awbs.py assigned.csv`. CSV needs `awb,state` columns with `available` or `used`. Existing entries are never reset by reimport.
- The new links are bearer credentials. Avoid copying them to public places. Restrict access to reverse-proxy/access logs; redact `/delivery/address/<token>` and `/delivery-address/<token>` paths in production log ingestion. The page is noindex, no-store and no-referrer, and first-party analytics skips the route. Initial GA/Meta script initialization is skipped on the private route; verify any externally injected analytics separately before enabling it there.

## Rollback

Set `DTDC_ENABLED=false` to pause new bookings/submissions. Retain the API key and worker so accepted shipments continue reconciliation, tracking and labels. Queued unsent operations wait while disabled. Do not switch accepted or uncertain bookings to Shiprocket automatically. Keep additive schema/history; downgrade refuses to delete DTDC tables when intents exist.

## Verification

Automated tests run against a disposable database named `dtdc_test` and a mocked carrier; they never require the production DTDC key. Run:

```
python -m pytest --confcutdir=tests/dtdc tests/dtdc -q -p no:cacheprovider
```

Set an isolated `DATABASE_URL`, development `SECRET_KEY`, and mock DTDC key. The tests explicitly refuse any database name other than `dtdc_test` and rebuild that database's model tables. They cover duplicate/concurrent submissions, stock exclusion/exhaustion, replaced/expired links, delayed PDFs, ambiguous responses, crash recovery, reference mismatch, cancelled orders, authentication and printing.

Verified during implementation (2026-09-26):

- All 15 isolated backend tests passed, including blocking accidental prepaid booking for an outstanding COD order.
- Dashboard and Next.js production builds passed; dashboard TypeScript and new UI lint checks passed.
- Alembic upgrade passed on the disposable database and seeded exactly one used and 29 available dockets.
- Browser tests exercised customer address entry/review/confirmation/reload and CRM link replacement/direct booking. The mocked carrier received one booking per operation, followed by delayed label retrieval.
- No production migration, deployment, customer message, or live carrier booking was performed during this implementation.

## Production deployment — 2026-09-26

- Deployed application commit `0b1507b`; rebuilt/recreated backend, queue-worker, scheduler, dashboard and website-next. All five services are healthy.
- Pre-deployment backup: `backups/hourly/backup_20260926_212000.tar.gz`, with checksum. Previous images retained as `carboncraft-rollback-dtdc:<service>` tags.
- Applied `dtdc_outbound_001`; API key stored only in the protected VPS environment. Outbound enabled; COD disabled.
- Authenticated production config reports 29 available and one used docket. Backend readiness and DTDC worker cron execution passed.
- Browser verification: Orders → open an eligible CarbonCraft order → Shipping & Tracking → DTDC · Delivery to customer. Both Create address link and Book with saved address are visible.
- Public address API rejects invalid tokens with 404. No live booking, address-link creation or customer notification was triggered by verification.

## Controlled inbound trial — 2026-10-05

Founder authorized one customer-to-workshop test for order CC-2610-0029. Operator-only integration is in `app/services/dtdc_pickup_service.py` and `scripts/dtdc_pickup_trial.py`. `dtdc_pickup_trial_001` adds a separate attempt table; it does not repurpose outbound order shipment state. The CLI has prepare, submit and refresh actions. Prepare requires explicit authorization notes and parcel value; it reserves one shared air docket and holds the pickup task. Submit commits before carrier I/O; later calls cannot repeat submission. Refresh only tracks/fetches a label and never marks the manufactured card delivered. No customer messages or automatic booking jobs were added.

This is an address-swap experiment using the documented forward softdata endpoint, not a verified DTDC reverse-pickup contract. The initial POST was made with air docket 7X123398774, customer-origin PIN 248001, workshop destination PIN 422003, 300 g, 15 × 10 × 5 cm, ₹100 declared value and no COD. DTDC rejected it with **Auto allocated hub not found**. A read-only tracking check returned **Reference number is not valid**. No label/collection was confirmed. The docket was retained as `pickup_reserved` at this stage; the same-docket research below supersedes this initial state. The existing pickup task retains the error for staff review; order status, balance, outbound shipment and tracking are unchanged.

The request, response summary and tracking check are private under `output/dtdc-pickup-trial-20261005/`, excluded from Git. Ask DTDC to confirm customer-origin hub allocation for PIN 248001, account reverse-collection enablement, supported endpoint/fields and whether the supplied 7X air series is valid for inbound collection. Do not automatically retry using guessed service/hub codes.

Validation: 22 isolated DTDC tests passed, covering existing outward behavior and new inbound concurrency, no duplicate submissions, retained rejected/uncertain AWBs, address changes and separation of inbound delivery from customer order delivery. The additive migration passed first on isolated PostgreSQL and then production after a backup. The trial ran through a one-shot operator container using the production runtime configuration; no broad backend restart or public pickup booking capability was enabled.

### Same-docket research and accepted booking

The founder explicitly authorized further tests using **only 7X123398774**. Before each attempt, tracking had to return the exact not-found response and the durable attempt had to be explicitly rejected; uncertain/accepted attempts were not resubmitted. Every variant and raw response is retained in the private evidence and database `response.trial_history`. No additional pool allocation occurred.

The bulk `/api/customer/integration/consignment/softdata` endpoint distinguishes HTTP 200 from per-consignment success. Reverse + string COD zero was rejected as COD; omitting COD reached the more precise **Invalid Consignment Type - 'reverse' for forward customer**. This account therefore rejected true reverse consignments in this test. DTDC's own `https://smarttrack-ctbsplus.dtdc.com/ratecalapi/PincodeApiCall` reported the 248001 → 422003 route B2C-serviceable with B2C PRIORITY, source branch **U10 / DEHRADUN BRANCH** and destination branch P19. This proves general route coverage, not doorstep pickup scheduling.

The next bulk request succeeded with `consignment_type=Forward`, `hub_code=U10`, `origin_details.address_hub_code=U10`, the same customer/workshop addresses and docket, and no COD field. The carrier returned `success=true`, the same reference and `self_pickup_enabled=false`. Tracking matched the case-normalized customer reference, origin hub U10 and no COD, initially at `softdata_upload`. All booking mutations stopped on acceptance. The docket is now `pickup_used`; it must never be allocated again. Label generation initially awaited booking sync, and physical collection has not been established by API acceptance.

The operator integration now resolves the origin branch from the DTDC route response before reservation, rejects mismatched/unserviceable/ambiguous routes, uses the bulk endpoint and checks its inner success/reference. It omits COD entirely and accepts carrier uppercasing of the generated UUID reference. General customer-facing pickup automation remains disabled pending physical collection validation. 26 isolated DTDC tests passed after this change.
