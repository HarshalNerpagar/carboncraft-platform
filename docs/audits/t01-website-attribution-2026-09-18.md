# T01 Traffic website attribution — 18 September 2026

Founder authorized the four-video Traffic launch (Ace, Trader, Crown, Cancer), ₹1,000/day each. This website change adds T01 recognition and bounded creative-specific WhatsApp assistance tags to `new-website/lib/acquisition.ts`. Exact numeric campaign/ad-set/ad identities survive catalogue browsing, a different selected design, gateway stash and payment finalization. Earlier valid seven-day first paid touches remain unchanged. Tags are inferred provenance, not native Meta referrals.

No prices, product artwork, payment amounts, gateway settings, CAPI or greeting changed. All existing capture/manual-verification/refund predicates remain. Pending browser callbacks do not count as verified first payments, and balance receipts do not create new acquisitions.

Validation: 21 isolated money-path tests, TypeScript check and production Docker build passed. Deployment: `docker compose up -d --no-deps website-next`, website only. Image rollback reference is in `/tmp/carboncraft-t01-previous-website-image.txt`; build log `/tmp/carboncraft-t01-website-build.log`.

Live mobile Chromium at 2026-09-17T22:07:28.938Z (18 September03:37 IST) tested all four exact prepared T01 ad identities from catalogue to Cancer product and ₹1,000 checkout. First attribution, distinct assistance marker, offer and tagged checkout event all verified; no page errors. Analytics and all payment writes were intercepted/blocked. No customer messages, live orders or test payments were created. This does not verify a real Instagram-app-to-UPI-app switch; keep that limitation explicit. Script/result `/tmp/cc-t01-browser.cjs`, `/tmp/cc-t01-browser-results.json`.

The ads repository owns the exact Meta launch receipt and current expiry; this audit does not itself certify delivery.

## Pre-activation reporting correction

The first launch check caught that website events have no `utm_content` column; the browser previously sent it as an ignored top-level field. No T01 ad was activated. Added the bounded creative label to supported event metadata (`meta.utm_content`), and the ads collector now reads that field. Historical events are not backfilled or relabelled. Twenty-two money-path tests and typecheck/focused lint passed, including a regression checking the beacon contract. Rebuilt/redeployed only `website-next`; all four live mobile journeys passed again with metadata asserted (`/tmp/cc-t01-browser-results-v2.json`). This correction does not change payment handling or event definitions.
