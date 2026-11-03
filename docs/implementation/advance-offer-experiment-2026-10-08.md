# Classic advance experiment — live 8 October 2026

## Closed by founder request — 4 November 2026

The founder ended the comparison and restored the previous homepage hero: **from ₹2,999**, the **₹5,999** struck-through anchor, and **Pre-made designs**. New Classic website bookings use a fixed **₹1,000 advance**, with the existing optional ₹400 full-service pickup fee added separately. Full prices and custom, COD, TapNpay, UAE, balance-payment and existing-order terms are unchanged.

The document proxy no longer enrolls visitors, strips incoming offer headers, and expires old experiment cookies. New payment creation ignores old assignments, normalizes eligible Classic advances to ₹1,000, and rejects stale ₹500 requests before contacting the payment backend. Historical signature verification remains solely for completion of already-issued payments; existing orders continue to use their stored advance. New analytics drop obsolete exposure events and strip experiment labels while preserving normal acquisition and conversion instrumentation.

The pre-change website source checkpoint is **1316b75ec7ea37e54b2f724e6844affa26e57673**. Its production image is retained as **carboncraft-website-rollback:pre-standard-advance-20261104** (`sha256:516a2d379176a964f427dd3edab8229e0af41fe94d267a5a4b77e4b3eb42dab9`). This is a website-only rollback point; unrelated Mira work remains separate. The launch details below are historical, not instructions to resume the experiment.

Release verified on **4 November 2026 at 01:12 IST**, image `sha256:b0893dbc7197864a2dcbf78925ff7e6705511bf6d33d90edd4cd6cb0606af424`, receipt `output/website-releases/20261103T194034Z-3790941/`. Validation passed: 61 website unit tests, 14 release-policy tests, TypeScript, scoped ESLint, candidate and production tracking checks, and nine mocked checkout scenarios on each candidate/production surface (fresh visitors and both retired cookie states, mobile/desktop, verified/unverified callbacks). No real payment requests or external conversion events were sent by the probes. The hero source exactly matches its pre-experiment `bfeddd3` version.

The standard Turbopack build failed in the unchanged Spline Sans Mono Google-font resolver. This release used `npm run build -- --webpack` through a temporary Dockerfile/Compose build override, preserving canonical production build arguments, the prebuild tracking validator, the shared release lock, immutable-image gates and automatic rollback. No dependency, font, tracked Dockerfile, backend service or ad configuration changes were needed. The initial candidate was correctly blocked because the old funnel probe still required random offer assignment; the updated gate instead enforces a fixed ₹1,000 advance and cookie retirement without weakening acquisition, journey or verified-Purchase assertions.

Founder authorised implementation after the lower-advance research, requested a website commit before code changes, and subsequently reconfirmed **“Keep the 50/50 comparison (recommended)”** after seeing the ₹1,000 control. Website checkpoint **bfeddd3** preceded all experiment edits. Implementation commits e1c9440/308f4c8/230e224 preserve that checkpoint and unrelated work.

## Customer behaviour

Eligible visitors receive a stable randomly assigned ₹1,000 or ₹500 online advance for standard Classic catalogue orders. The full selling price remains ₹2,999 self-transfer / ₹3,499 full service. A ₹500 self-transfer booking leaves ₹2,499 before dispatch. Product action: **“Book this design with ₹500”**, or the identical ₹1,000 control wording. The original open homepage price layout was restored at the founder's request; the large white price panel is removed. Both groups receive this common layout, clear total/balance wording and the existing refund-until-engraving terms.

Custom uploads, COD, TapNpay, pre-existing orders and balance payments retain their terms. COD still uses ₹1,000 and the original balance/surcharge calculation. Optional full-service pickup remains ₹400 upfront: treatment pickup booking collects ₹900. No customer fields were added before payment. Existing WhatsApp-first quotations are not automatically ₹500; this is a website offer.

## Quote and evidence contract

The server assigns and signs a random browser quote. Assignment persists for up to60days; privacy wording states its purpose. This is a browser experiment identifier, not verified customer/cross-device identity. Quote, market, service, full price, pickup and exact advance are checked before a₹500 provider order is created. There is no general₹500 allowance for unsigned requests.

The durable intent stores the validated quote before gateway creation. Browser callback and webhook restore the original paid cart, preserving the quote even when the browser cookie changes. First-paid evidence still requires actual captured provider amount/currency/order agreement. Purchase value is the actual first cash received; booked value stays separate, and balance never acquires the order twice. Experiment identifiers/signatures stay first-party; tokens and random experiment visitor IDs are excluded from Meta/GA parameters.

Offer exposure and funnel events are stamped with server-verified labels. Direct Classic checkout links also record exposure before payment. The aggregate read-only reporter joins canonical qualifying payment proof to exact intent/provider/order links. It reports distinct converted browsers, orders, advance cash, booked value, missing exposure and equally mature D7 rates. Missing/staff-assisted links are not invented, and shared Meta spend does not establish exact arm CPA.

## Verified release

First public checks passed **8 October03:34–03:35IST**; the reporting baseline is2026-10-07T22:04:30Z. Founder-requested shared hero correction was verified at approximately03:47IST without changing assignments or resetting history. Latest website image **sha256:516a2d379176a964f427dd3edab8229e0af41fe94d267a5a4b77e4b3eb42dab9**. Current API image **sha256:41ac604aad40d4d2dc44a41102df97423045ef4ee401b3fb98fe2464123110ed**; source hashes/health verified. Current arq worker and scheduler remain on their prior3f39c91 image, preserving ongoing jobs: only the API executes changed pricing/webhook functions. Current Mira and checkout features were preserved in a scoped overlay on the actual current release.

Supported website deployment used production configuration validation, immutable candidate tests, the shared release lock, retained rollback and live checks. API schema, durable checkout and WhatsApp inbound contracts passed read-only preflights. A reporting-query alias error discovered during final verification was corrected in an immutable API image and verified against the real database; payment endpoints were unaffected and no advertising stop followed.

Tests: **48 frontend contract/tracking/journey tests,8 new backend financial tests,18 existing payment-truth tests,13 release/safety tests** passed. Six isolated actual-Next-proxy/browser cases cover control1000, treatment500, pickup900, COD1000/total3399, TapNpay2000 and custom1000/total3999. Six candidate and six public mocked-callback cases verify both amounts on mobile/desktop, stable attribution, one verified Purchase and zero Purchase for unverified callbacks. Typecheck/build pass. Test APIs/providers/analytics were isolated or intercepted: **no real test payments, customer sends or fake Meta conversions**. SDK initialization/dispatch checks do not prove Meta ingestion.

At03:49:38IST, the live read-only report contained4 recorded exposed browsers in each group and0 qualifying linked first payments. This verifies natural collection of both offer labels, not an uplift or lack-of-demand verdict. No natural first payment under the new quote was yet observed at that checkpoint. Late outcomes and equally aged cohorts remain necessary.

Advertising stays on the existing P08₹3,000 configured allocation; no ad setting, cap, end date, automatic stop, new scheduler, greeting or template was changed. Initial review after14days is manual. Common wording/hero changes versus the older website cannot independently be credited to the advance amount.

Private release/test receipts, sanitized aggregate reports and screenshots: `output/advance-offer-2026-10-08/`. Operator report:

```sh
docker exec carboncraft_backend python -m app.services.advance_offer_report --since 2026-10-07T22:04:30+00:00
```

[Wording rationale](../research/advance-offer-wording-2026-10-08.md), [business research](/opt/carboncraft-ads/docs/research/2026-10-08/ADVANCE_500_EXPERIMENT.md). Do not describe the test as a permanent site-wide₹500 price change or reconstruct unseen ad exposures from its browser identifiers.
