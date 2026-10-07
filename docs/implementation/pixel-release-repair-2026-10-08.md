# 8 October 2026 — website Pixel root repair

## Incident and responsibility

Our Codex-operated homepage release compiled a standalone Next.js website with an incomplete local environment file, then copied those compiled files into a Docker overlay. This bypassed canonical Compose build arguments and silently omitted the Meta Pixel. The prior image had the Pixel; the final7Octoberhomepageimage did not. Visual checks, hashes and HTTP health passed because they did not assert acquisition instrumentation. This was our release configuration and verification failure. See [exact root-cause evidence](../audits/pixel-release-root-cause-2026-10-08.md).

The final bad image was created7October02:17IST; restoration completed8October01:58:23IST. Adjacent earlier overlay releases also briefly lacked the Pixel, so this window should not be presented as exhaustive historical downtime. The effect on lost sales cannot be quantified from current evidence. Missing browser feedback/reporting is established; all recent poor sales cannot be attributed to it.

## Verified immediate restoration

Rebuilt current sourcea5436946aa6fa0989099fedf66c740f06f150158 through canonical website Dockerfile with resolved production build arguments, preserving current homepage,310-designcatalogue, self-transfer video and pickup features. No unrelated Caddy change was deployed. Candidate browser test first verified correctPixel957103396186636/init/PageView/SDKloadattempt and no runtime errors. Three intercepted payment-flow cases passed on the candidate before cutover.

Website-only cutover used frozen resolved Compose, immutable image and shared `/run/carboncraft-mira-release.lock`; retained rollback image and checked unchanged current image/source before recreation. `--no-deps --no-build` avoided backend changes. Health passed; production browser checks and three payment-flow cases passed afterwards. Live image **sha256:a84c82cfee31f84dde6e3fe825661496e958fdc83a5e6615cba421105262434e**, tag`carboncraft-website-pixel:20261008`; previous`sha256:5c4cbc7107e490ac3fc05fb0a38dbfee5c6b7507f2e47773c4d227aea42dec2c` retained. Canonical mutable website tag now points to repaired image. Backend remains`sha256:b677227160d495c762eb357daccef3be0d315814f9a82b6f04bb77ef1b17441e` healthy.

Production tracking test observed01:58; production payment-fixture suite01:59:14. Independent agent also verified live homepage/catalogue02:00:37. Meta SDK/events were intercepted, so these checks prove executable initialization and dispatch, not provider event ingestion. No fake Purchase or real payment was created. Historical missing events were not backfilled.

## Permanent prevention

- `npm run build` now invokes production configuration validation before Next compiles. Missing/wrong production Pixel or existing GA property fails clearly. Next's own environment loader is used; no secret values are printed. Dev remains unaffected. Explicit isolated catalogue previews cannot qualify as production artifacts.
- The canonical Dockerfile uses the same npm hook. Direct host builds—the actual failing path—also use it. An arbitrary direct Next command can bypass npm hooks, which is why an independent artifact gate is also required.
- `scripts/check-release-website.py IMAGE` launches the actual immutable artifact in a temporary loopback-only container. It tests homepage/catalogue compiled configuration, executed Pixel/GA initialization, exactly one initialPageView, SDKloadattempt, no browsererrors, no preview marker, plus the intercepted checkout funnel. A missingdependency or missingtest fails the release instead of silently skipping coverage.
- `scripts/deploy-website-next.sh` becomes the shared supported release command. Existing website redeploy/off-hours entrypoints delegate to it; no timer was created or enabled. It serializes cutovers, freezes Compose settings, preserves observed runtimeenvironment, validates the immutable candidate before replacing production, and verifies expected liveimage, health and browser/funnel behaviour. Candidate rejection preserves current production and restores the mutabletag. Post-cutover failure restores and verifies the previous image/tag. Sanitized receipts record outcome; secret-bearing temporary configuration is removed.
- CoreAGENTS and releaseREADME require these checks for scoped overlays too. Old private output scripts are historical evidence, not approved release entrypoints. Build-only prevention changes live in host source/release tooling; they do not require a second website runtime deployment because they change neither application behaviour nor compiled customer UI.

These controls reject the reproduced defect on supported release paths. They do not make root-level manual bypass impossible or guarantee no future software defect. They are website release validation, with no ad pause, budget, cap, expiry, scheduler, automatic campaign restart or customer messaging changes.

## Verification evidence

The actual brokenimage fails the new gate despiteHTTP200; the repairedimage passes. Negative configuration and browser fixtures cover missing/wrong Pixel, absentGA, preview artifacts, missing/duplicatePageView, SDKloadabsence, browser errors and network-write isolation. Shell cutover tests exercise rejectedcandidate, successful release, post-checkrollback and rollbackverification. Final release/safety suite: **13 tests passed, zero failures** (including five deployment branch tests and four request-policy tests). The actual npm prebuild hook rejected missing Pixel configuration and accepted the correct configuration. Final public tracking gate passed at 02:06 IST; the durable three-case public funnel passed at 02:04:32 IST.

Independent source suite:44passed,0failed. Candidate and live each pass three intercepted cases: mobileportrait and desktopMonopoly verifiedfirstadvance₹1,000INRPurchase with stableeventID, plus unverifiedpaymentcallback with0Purchase. Acquisition rawIDs, journeycontext and WhatsAppmarker persist. Separate source tests cover balance-not-Purchase, reloaddedup, storage failure and SPAevents. Full [checkout audit](../audits/checkout-tracking-audit-2026-10-08.md).

Natural read-only backend evidence:21durableintents across5–7October, all21provider-bound and validcontext,5linkedCRMorders. Collection continued during frontendPixeloutage. No analogous backend journey regression found. Existing backend checkout-image contract passed. Stale source comments claiming CAPIcoverage are not runtime evidence; no CAPIwork was performed.

Private evidence under`output/pixel-restore-2026-10-08/`:manifest/deployment/buildlogs,broken/goodrelease-gate receipts,candidate/livebrowserfunnel receipts. Frozen Compose contains credentials and must remain private. Reports/tests contain no customer records or secrets. No source of missing attribution was fabricated.
