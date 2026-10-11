# DTDC docket conflict prevention and delivery evidence — 10 October 2026

The founder authorised investigation and repair of conflicting docket records, including whether DTDC can require delivery OTP. This work does not authorise another live test booking, consumption of replacement dockets, a false delivery confirmation or guessed carrier security fields.

## Root cause and measured scope

CarbonCraft reserved from local assigned stock and submitted softdata before checking carrier occupancy. DTDC can retain/update an existing docket's softdata, so checking the returned reference after submission is insufficient. The previously documented Remora recovery added carrier preflight/history checks to its worker; CarbonCraft's separate worker had not received that protection. Shared PostgreSQL row locking and external allocation exclusivity were functioning correctly; they cannot record a manual booking made outside that inventory.

The reported docket's integration record has the current CRM UUID reference and Faridabad label, but carrier creation/history predates our submission. The founder's public-tracking screenshot shows another reference and Delhi destination under that same docket. It establishes a carrier-record conflict, not the actual identity/location of the physical recipient. Exact receiver, street, GPS, signature and original-booking/change history remain a carrier investigation. No complaint or customer message was sent by this repair.

A bounded read-only audit made 99 carrier GETs: 97 available air dockets plus the two existing booked intents. Seventeen locally available numbers already existed at DTDC; 80 returned the exact observed not-found error. Neither network/auth failures nor empty responses were classified as absence. Both existing booked intents contained carrier history from before their CRM submission.

The 17 occupied stock rows were quarantined in a snapshot-checked transaction, with an append-only incident audit, raw-proof hashes and no existing local/inbound/external allocation overwritten. Other assigned, used, surface and Remora-reserved stock remains unchanged. Quarantine is excluded from allocation and preserved by re-import. Today's 80 not-found observations are not permanent availability certificates: every first submission still performs current carrier checks.

## Durable booking and reconciliation

```mermaid
stateDiagram-v2
    queued --> checking_carrier
    checking_carrier --> ready_to_submit: exact carrier absence
    checking_carrier --> review: occupied or inconclusive
    ready_to_submit --> checking_carrier: stale or changed proof
    ready_to_submit --> review: final read or eligibility conflict
    ready_to_submit --> submitting: final absence and ownership check
    submitting --> booked: accepted and history consistent
    submitting --> uncertain: interrupted or ambiguous POST
    uncertain --> booked: matching current history
    booked --> review: identity or history conflict
```

Only HTTP 400 with `error.code=WRONG_INPUT` and exact message `Reference number is not valid` on the tracking GET establishes absence. Any existing record blocks a first POST, even with a matching customer reference. Authentication errors, throttling, malformed bodies, outages and transport errors require review.

The initial check is a durable read-only phase, separate from the submission marker. Its proof is bound to the assigned AWB, immutable payload hash and bounded age. A second GET immediately before submission narrows the window for an outside manual booking. Fresh lease ownership, account/service/AWB ownership, saved destination, order eligibility and COD are rechecked before POST. The submitting marker commits first; a restart or ambiguous POST reconciles by GET and never repeats the write. Label generation uses a separate claim after the first booking tick.

Claim IDs and deadlines are checked after carrier I/O. Stale workers cannot overwrite newer claims, cache an untrusted label or project acceptance. Order/intent/AWB locking is consistent with submission. No atomic carrier-side create-if-absent contract has been documented: a very small external race still exists between the final GET and POST. Staff must use the shared assigned inventory rather than independently booking numbers marked available there. No software-only claim is made that a GET reserves a number inside DTDC.

Every reconciliation compares docket, customer reference, service aliases, COD/account evidence where available and strict millisecond creation/event history against submission, with a 60-second clock allowance. An overwritten current reference does not excuse older history. Explicit contradictory origin/destination PINs also block. Missing route fields remain unknown; a matching label is not operational route proof.

Conflicts are latched with first evidence and a bounded audit tail. The docket is quarantined, polling/status projection stops and the intent needs review. The immutable request, acknowledgement and original PDF remain retained. Cached bytes cannot bypass the label endpoint or either print-enqueue/bridge boundary. A later clean response, refresh, re-import or repeated customer submission cannot silently clear the conflict, free the number or create another shipment.

## Delivery truth and OTP capability

Carrier-reported delivery is separate from verified delivery. Automatic order-delivered projection requires consistent current booking/history, matching route PINs and literal `true` OTP evidence on the current delivered event. Pickup/hub OTPs, null, false, strings/numbers and conflicting duplicate delivery scans do not qualify. Missing routing or OTP proof leaves carrier delivery visible but unverified; it does not manufacture receipt or overwrite order/payment terms.

DTDC's [Personal Courier page](https://www.dtdc.com/personal-courier/) advertises MyDTDC OTP delivery. The supplied PO4362/B2C PRIORITY API documentation provides no verified mandatory-delivery-OTP request field or account configuration contract. Its OTP response examples include non-delivery events. The dashboard/API therefore expose this capability as **not verified**, not enabled. No guessed field, fabricated OTP, carrier setting change or new SMS was sent.

The founder is checking the dashboard. Needed evidence is the exact option, account/service/shipment scope, supported API request and whether completion can bypass verification. Only after that contract is established can mandatory carrier OTP be mapped and tested on an explicitly selected shipment. A CRM-generated receipt code cannot control a DTDC driver's scan.

## Release verification and operational continuation

Scoped immutable overlays retain the current distinct API, queue and scheduler bases, including concurrent Mira preview features, checkout/journey, stored advance comparison and CarbonCraft/MetalExpress pickup. The outward-only runtime client's existing surface is preserved while adding strict absence classification. The already tracked shared external-allocation model registration is included so schema tooling retains the shared audit table; no production schema migration or Remora role/function change is needed.

The actual API candidate passed **140 isolated checks**, including crash recovery, concurrent/expired claims, manual booking between checks, changed orders/addresses/COD, shared-pool ownership races, old history with a current UUID, strict delivery OTP/route interpretation and blocked cached labels/printing. No real carrier booking was used by tests. The compiled dashboard passed four mobile/desktop conflict and unverified-delivery cases with all actual writes and external requests blocked, plus build-configuration checks.

Schema, durable checkout and forward-pickup preflights are required on all three exact immutable backend images before cutover; the dashboard artifact has its own API/auth/CORS preflight. Cutover uses the shared release lock, preserves exact environments and all unrelated source hashes, retains rollback and drains/freezes/thaws host workers. Production image identities and final live verification are recorded in the dated continuation below and private deployment journal.

Raw customer/booking proof, signed-label files, stock snapshots and deployment/rollback configurations remain private under ignored `output/dtdc-delivery-diagnosis-20261010/` and `output/dtdc-conflict-root-repair-20261010/`. Keep disputed dockets and their audit history intact. Parcel recovery and the exact delivery-OTP setting remain dependent on carrier evidence rather than another softdata overwrite.

## Production continuation

Implementation `474ed5b81c9cbfc1c3deddebf1e13526ceaa312b` is deployed. All services are healthy:

- API: `sha256:f77a61d68de51feb12f3439a44c23d666c844233aa536c93ab2b7e3cdee0dbe6`.
- Queue: `sha256:02971ee3de885af0415badae19b217d7e49ee4bc8e978662b66acd46a4eee479`.
- Scheduler: `sha256:9cbc4a40c76a649b1413d3566a2f0887125d94ff0e8bdfbdcf3f71f5d9e79ba8`.
- Dashboard: `sha256:b76a31e92347298a8b3c79707fc009ecf54ebd6bf0aa0b88f51ca714854e6ed0`.

All exact-image preflights passed before and after cutover. Six intended Python file hashes, **800 other Python file hashes** across the distinct runtimes and 23 compiled dashboard files were verified. Exact prior environments, Sol, checkout/journey, shared allocation records and both production pickup flows are preserved. Host workers are active/unfrozen. No website, Pixel, advertising or unrelated cadence was changed.

The two historically conflicting booked intents were reconciled with fresh read-only carrier pulls and quarantined with append-only order audit entries. Their payments and confirmed order states remain unchanged. Original PDFs and acceptance records remain stored, but label use is blocked. The live authenticated dashboard shows the reported order under review; its label GET returns **409**, download/print controls are absent, and pickup desk reload/login/cookie checks pass without browser errors. Today's official-public tracking screenshot remains separate evidence; this release does not repair DTDC's external record or locate the physical recipient.

Prior rollback bases: API `sha256:b50b7d09d0acd94a70a0d97fbc556c9fe620f87a808b7570a0dcba9b67086ceb`, queue `sha256:582398e519b6632fcff20ddc53d588e34591631cceabd98a5d76f7b7813575ac`, scheduler `sha256:82e3c9ce37aa892e65a943e0623e9f2e820b47e8fd53023c8a6aa9fcb9c6cc54`, dashboard `sha256:181025b7370d8f707efb75c893c82b8d661281d3eb3473e2513c1a1b3716953e`. Retain quarantines, intents and actual audit/message/payment evidence during rollback. Older code lacks these label guards: inspect that limitation before exposing disputed labels through an older image. Never restore a stock snapshot to clear quarantine.

## 11 October — manual booking and fresh carrier label evidence

The founder confirms the reported docket was first used manually. New screenshots show DTDC's own portal retaining the original manual recipient/reference and delivered operational history, while Print/Download from that portal produces the later API recipient/UUID reference under the same AWB. A fresh tracking/PDF pull on 11 October reproduces the API reference, stale booked-at-hub status and API recipient label. The integration feed contains a softdata-update event immediately after our 6 October submission, with original 5 October booking history retained. This rules out a discrepancy caused solely by our cached PDF.

The established failure is acceptance of conflicting softdata on an occupied docket and inconsistent booking identity across carrier views. The most supported mechanism is update/upsert-like softdata behavior combined with operational details retaining the manual booking and label generation reading the later softdata. DTDC's internal implementation and whether this behavior is intended or defective remain unverified. Do not assert separate databases, issuance to two accounts, or two physical shipments. The portal's sender address still matches the workshop; a branch/header origin PIN alone is not proof of the wrong sender address.

The Delhi delivery record may belong to the original manual parcel. It does not establish that the intended API parcel was handed over or misdelivered. The newly visible receiver/address and carrier-recorded receipt name improve the evidence, but signed/photo/GPS POD and actual parcel handover history are still needed. Preserve the quarantine rather than posting another update. Private screenshot hashes, fresh responses/PDF and follow-up analysis are retained in ignored `output/dtdc-delivery-diagnosis-20261011/`.
