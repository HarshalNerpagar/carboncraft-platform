# Durable checkout deployment repair — 5 October 2026

## Root cause and scope

The intended 1 October journey release was committed in source and its database migration remained applied. Production nonetheless had zero `journey_checkout_intents` and no stored journey context after 1 October 16:15:50 IST. The 5 October backend image lacked the intent model/service/schema and website order/event/webhook integrations.

The original release record confirms a container-only patch and restart: a separate new image was prepared, but the running container retained its earlier image identity. The next scoped Mira release preparation (`output/customer-support-pilot/payment-ownership-2026-10-01/prepare-release.py`) took `docker inspect ... .Image` as its base and overlaid only five Mira files. That source-image lineage omitted the container-only journey changes. Later releases inherited the omission. This establishes the preservation defect; the exact first lost request is not reconstructed from missing historical telemetry. It was not caused by customers choosing not to pay or by the additive database schema.

The repair overlays only the missing journey implementation onto the **current** Mira/logo image. Existing website order and webhook source differed from runtime only by this previously reviewed feature. Model registration was merged with the current runtime file, preserving its current models and excluding unrelated unpublished courier work. No rollback of Mira, pricing, checkout fields, Meta feedback, customer messages or advertising controls is part of this release.

## Verified backend release

At **19:07:48 IST**, API, queue worker and scheduler were recreated on immutable image `carboncraft-journey-repair:20261005`, image ID `sha256:72c2dee707bb5a94b5d3f239ea212f421732acff5a2536687ecd623cc277f124`. All three were healthy. Nine intended file hashes and three current Mira/logo service hashes matched across all three containers. The existing host workers were returned to active service after a no-active-job cutover under `/run/carboncraft-mira-release.lock`.

The published image contains durable pre-provider intent creation, exact provider binding, webhook recovery, callback frozen-cart restoration and replay-safe bounded browser events. No schema change was required because `journey_checkout_001` was already present. No old contacts, orders, attribution or receipts were manufactured or backfilled.

A host-owned `scripts/check-release-checkout.py IMAGE` now checks the immutable candidate's checkout/model/event/recovery integration and actual database columns/uniqueness using a read-only transaction. The broken image fails with the absent intent model; the repaired image passes. `scripts/redeploy.sh` runs it and the existing enum-schema check before API/worker replacements. AGENTS requires the same preflight for scoped publishers. This checks code composition, not future conversion performance, and does not alter ad delivery.

## Validation and live evidence

- **55 backend checks passed; one existing opt-in integration test skipped.** Exact repaired-image tests used the isolated `cc_journey_backend_test_20261001` database, no copied customers, mocked provider operations and mocked customer effects. Coverage includes concurrent retries, ambiguous create, changed carts, provider/brand/amount mismatch, webhook/browser races, recovery after Redis loss, INR/AED payment truth and UPI callback loss.
- Exact candidate against production schema: checkout contract and enum compatibility passed, read-only. Old production image fails the checkout contract before any write.
- Public catalogue → product → zero-field checkout → mocked gateway → mocked finalization passed in persistent and blocked-storage browsers, before and after backend release. All API writes and external analytics/customer destinations were intercepted. No real provider order, payment, receipt or customer message was created. Zero browser errors. Blocked storage still has its documented full-document navigation gap.
- Natural production browsing began storing valid contexts again immediately after release: first aggregate check found **five valid-context events**. This is real post-deployment ingestion, separate from intercepted tests. At 19:14 IST, **30 post-release events all carried valid context**, with zero checkout-starts and zero durable intents yet. A subsequent aggregate check found no synthetic P05 ad ID in these production records. A naturally occurring checkout/payment remains an outcome checkpoint, not a manufactured test charge.

## Checkout experience and contact recovery

The visible checkout is unchanged. It intentionally has no contact form before Pay; Razorpay collects contact inside its modal. A durable intent records the cart and session before opening that modal, not an abandoned modal's unseen name/phone. The founder explicitly retained this fast flow. Provider-only abandoned-payment contact feasibility and any WhatsApp recovery messages remain separate work; no recovery sending was activated here.

## October creative attribution amendment

The founder-authorized new portrait/banknote and Monopoly tests need `portrait-p05` and `monopoly-p05` in the website's readable WhatsApp assistance-marker allowlist and replacement expression. Raw Meta IDs were already generic validated fields. Both markers are now included; old markers are replaced once and original saved source remains unchanged. **44 frontend tests and typecheck passed**, including gateway/finalization raw campaign/ad-set/ad IDs, first-touch persistence and repeated WhatsApp decoration. Website image `carboncraft-website-p05:20261005` (`sha256:ba7a2be6400fb6f00aed55e4d9130c8cbb3bb33dee6b3b97f66fab6b2925692f`) was recreated healthy at **19:13:33 IST**. Public mobile portrait and desktop Monopoly checks at **19:14:37 IST** verified exact raw IDs, frozen checkout context and the two distinct WhatsApp markers without making live writes. The 608-page production build passed. Website source has no other changes since the prior 1 October release; no design, price, input field or visible flow was changed. Rollback image: `carboncraft-website-before-p05:20261005`.

## Rollback and preservation

Private manifest, copied release files, exact compose/overrides, rollback tags, immutable build and verification records are under `output/journey-repair-2026-10-05/`. Config was compared with actual service environment without printing values. Backend rollback tags are `carboncraft-before-journey-repair-{backend,queue-worker,scheduler}:20261005`; they lack journey code and are emergency service restoration references only. Retain all additive schema and collected data. Reconcile against the latest running image before any future rollback so newer features are not discarded.

Unrelated bridge/DTDC/printing, backup and compose working changes remain untouched and uncommitted by this task. No new timer, ad breaker, spending cap or automatic ad stop was introduced.
