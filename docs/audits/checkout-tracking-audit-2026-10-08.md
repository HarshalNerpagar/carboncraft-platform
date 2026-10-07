# Independent checkout and browser tracking audit — 8 October 2026

Observed 01:57–02:00 IST. Audit-only agent; production deployment belongs to the root release task. No customer payment, message, provider order, CRM mutation, Meta campaign change or SDK event was sent by these tests.

## Result

The repaired candidate and subsequently deployed production website pass the observed browser contract. An independent review found no analogous loss of durable checkout intents in the current backend. This does not prove Meta received the queued test events or that every browser journey can be reconstructed.

## Built candidate and production browser checks

Candidate: `carboncraft-website-pixel:20261008`, local port3308. Production release reported by root: immutable image `sha256:a84c82cfee31f84dde6e3fe825661496e958fdc83a5e6615cba421105262434e`.

Three cases on both candidate and public production, using Chromium/Playwright:

- Portrait tag, mobile390: correct Pixel957103396186636, one initial PageView, catalogue/product/checkout PageViews, one InitiateCheckout, one Purchase with verified INR1000 and stable first-paid event ID.
- Monopoly tag, desktop1280: same event assertions.
- Unverified payment response, mobile390: no Purchase despite the simulated gateway success callback. Unknown creative tag remains a generic bounded campaign marker rather than inventing a known creative.

All three preserve raw campaign/ad-set/ad IDs, the same acquisition and journey payload in both gateway-order and finalization requests, and WhatsApp prefill markers without duplicate marker insertion. No new checkout contact fields; no page errors. Every external request is aborted and every API request intercepted; all payment responses are fixtures. The Meta SDK is blocked deliberately: these prove browser dispatch to its bootstrap queue, not ingestion or attribution in Meta.

Catalogue cards can perform full-document navigation, which legitimately resets a document-local Pixel queue. Assertions therefore verify each route's PageView instead of requiring one queue to retain three documents. No SPA defect was established. Source regression tests separately verify one PageView per pathname transition and bootstrapping races.

Evidence: private `output/pixel-restore-2026-10-08/{checkout-tracking-smoke.cjs,candidate-checkout-smoke.json,production-checkout-smoke.json}`. Production check completed 8Oct01:59:14IST. Script accepts `CC_AUDIT_BASE` and `CC_AUDIT_OUTPUT`; it always mocks API writes and aborts external traffic.

## Existing code regression suite

`NODE_ENV=production node --test tests/d01.test.cjs tests/journey.test.cjs`: **44 passed, zero failed**. Includes first-paid-only Purchase, false/unverified response rejection, balance as a custom event, reload duplicate suppression, pending bootstrap queue, independent analytics sinks, malformed/blocked storage, paid first-touch preservation, raw ad identity, two observed creatives in one session, private-path exclusions in normalized attribution, and frozen checkout context through gateway/finalization.

These source-level tests would not, by themselves, detect a missing production build argument. The immutable built-image browser check is essential to prevent recurrence of that release failure.

## Natural production evidence

Executed PostgreSQL reads through current backend with `SET TRANSACTION READ ONLY`, exact CarbonCraft brand selected by unique name. No records or identifiers printed, only aggregate counts.

| IST date | Durable intents | Provider bound | CRM order linked | Valid context | Session present |
|---|---:|---:|---:|---:|---:|
|5Oct after19:07:48repair|3|3|1|3|3|
|6Oct|9|9|1|9|9|
|7Oct|9|9|3|9|9|

After the bad website build time7Oct02:17:39IST, first-party store still received 38 checkout-started,9 payment-started and2 payment-success observations on7Oct; all have stable event IDs. These are event counts, not unique buyers or verified payment totals. Early8Oct contained6 checkout-started observations at audit time. Natural intent capture and receipt linkage continued through the frontend Pixel outage. The host-owned `scripts/check-release-checkout.py b677227160d4` also passed against the current immutable backend image: durable intent schema, webhook/callback integration and event replay contract were present; database reads were read-only.

## Other observations and limits

- Current strict CSP is scoped to private customer forms, not public catalogue paths; no public CSP blocker was established.
- Pixel Purchase is dispatched only after the browser receives a verified first-paid response. If a WebView closes before callback, successful backend reconciliation need not produce a browser Purchase. Do not claim full payment coverage from restoring Pixel alone.
- `app/api/webhooks/razorpay/route.ts` has stale comments asserting server CAPI and a numerical WebView-loss estimate. They are not runtime evidence; this audit did not activate CAPI or prove those claims. Current stable browser event ID uses first-paid order identity, so any future CAPI work must explicitly reconcile that contract rather than copy the old payment-ID comment.
- Meta SDK receipt, real Razorpay provider confirmation and cross-device attribution are outside the mocked browser tests. Genuine provider-captured CRM evidence remains authoritative.

## Durable release coverage added

Promoted the intercepted browser tests into `scripts/check-website-funnel.cjs --url ORIGIN`, using the pinned Playwright dependency under `scripts/website-release`. The gate emits sanitized JSON and a failing exit status for any failed case. Three request-policy regression tests prove the two payment endpoints receive fixtures, all other APIs are mocked, all non-API mutations/external resources are blocked, URL credentials/private paths are rejected, and hosting-proxied analytics scripts stay blocked. A narrow Cloudflare RocketLoader allowance preserves public website hydration; blocking that loader initially caused a test-harness failure, not another production outage. Service workers and WebSockets are blocked. The final durable gate passed all three cases on production. The release-prevention agent integrates this gate alongside Pixel/GA checks before and after cutover. No release, commit or app-code change was performed by this independent audit agent.
