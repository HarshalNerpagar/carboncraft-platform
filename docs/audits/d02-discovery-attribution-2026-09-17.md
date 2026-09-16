# D02 separately funded creative discovery: website attribution readiness

17 September 2026. This website-only update supports the founder-authorized three-creative discovery launch. It does not activate ads or establish that any creative will reduce acquisition cost.

## Change

`new-website/lib/acquisition.ts` recognizes three new D02 creative labels: `ace-discovery`, `crown-discovery`, and `zodiac-cancer`. Website-to-WhatsApp help links emit distinct bounded tags:

- `[ad:web-d02-prospecting-ace-discovery]`
- `[ad:web-d02-prospecting-crown-discovery]`
- `[ad:web-d02-prospecting-zodiac-cancer]`

The replacement regex also removes those recognized markers when decorating an existing help link, so repeated processing does not accumulate markers or retain another recognized creative's tag. Existing D01/D02/P03 labels remain supported. Help tags remain inferred browser provenance, never fabricated native Meta referrals.

Raw numeric campaign, ad-set and ad IDs continue through the existing bounded normalization and payment stash/finalization path. The seven-day first-paid-touch policy is unchanged: an earlier valid acquisition record is not reassigned to a newly clicked discovery ad. These three cells can therefore preserve distinct identities without rewriting earlier creative cohorts. Generic/unknown creative labels do not become recognized creative help markers.

No catalogue, product, price, gateway, backend, CAPI, greeting or customer-send change was made. The unrelated working-tree `config/Caddyfile` change is preserved and excluded from this commit/deployment scope.

## Checks

- All **20** `npm run test:d01` tests passed. Existing navigation, help-tag and server-proxy stash/finalization tests now include the new labels; added coverage checks distinct ad-set/ad IDs, old/new marker replacement, preserved earlier first touch and expiry rotation.
- `npm run typecheck` passed.
- Focused ESLint passed on `lib/acquisition.ts`. Changed test file passed ESLint with the two existing CommonJS-loader rules disabled for that command only (`no-require-imports` and `no-assign-module-variable`); no lint config was changed.
- Full `npm run lint` remains unsuccessful with **12 pre-existing violations** in the CommonJS headers/loader of `tests/d01.test.cjs` and untouched `tests/order-guide.test.cjs`. None is on the newly added test lines. Do not report the full lint suite as passing.
- Full production Docker build for `website-next` passed, including Next.js production compilation. Build log: `/tmp/carboncraft-d02-discovery-website-build.log`.
- `git diff --check` passed.

## Deployment and live verification

Deployed only `docker compose up -d --no-deps website-next`. The website container is running/healthy. New image: `sha256:deb5ee2d341a70f5843dfa6c5fbfec5311f0c58f075dca10cf8ff0dfe252ad2f`. Previous image retained as rollback reference: `sha256:0144dc3cb83f1551f87d85ba0b8f27b1605f2b4aff9a670d833471a035ca47f3`.

Live mobile Chromium verification completed **17 September 02:25:38 IST** (`2026-09-16T20:55:38.863Z`). Three isolated browser contexts entered the public catalogue using each new creative label and distinct numeric test fixture ad/ad-set IDs. All navigated to the existing Cancer product page, loaded its actual image, displayed Classic ₹2,999/₹3,499, preserved the original catalogue first touch, generated the expected single WhatsApp help marker and reached checkout with the **Pay ₹1,000** button. Tagged checkout telemetry was inspected in memory. All three had zero page errors and zero payment/order requests.

Analytics were intercepted; third-party analytics and all non-GET requests except intercepted local tracking were blocked, with payment/order endpoints explicitly blocked and counted. No real analytics events, customer messages, orders or payments were sent. No claim is made about actual Instagram-app-to-UPI switching. Browser script/result: `/tmp/cc-d02-discovery-browser.cjs`, `/tmp/cc-d02-discovery-browser-results.json`.

Public `/api/health` returned `status: healthy` at `2026-09-16T20:55:39.023Z`. Root's separate ads launch record must supply real registered ad-set/ad IDs, allocation, guard state and activation read-back. This deployment establishes the website can retain the approved labels and identities; it does not prove ad delivery.
