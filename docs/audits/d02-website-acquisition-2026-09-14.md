# D02 website acquisition and unconfirmed-payment wording

Published 14 September 2026 around 03:48 IST under the founder's explicit new paid-experiment mandate and permission for necessary website launch fixes. This release changes website acquisition recognition and a checkout fallback message. It does not activate ads, change ad budgets, modify payment processing, enable CAPI, or send customer messages.

## Acquisition contract

D02 landing URLs use `experiment=D02&arm=prospecting&utm_source=meta&utm_medium=paid_social&utm_campaign=cc-web-d02`, with `utm_content=ace-control` or `utm_content=trader-challenger` and the actual numeric `campaign_id`, `adset_id`, and `ad_id`. The website also accepts `CC-202609-D02` as the long experiment label and `campaign=cc-web-d02` as the legacy campaign-query alias. Exact launch IDs are managed by the ads experiment registry, not hardcoded in the storefront.

- Only the recognized D02/prospecting combination acquires that experiment identity. Unknown combinations can still retain valid generic paid UTMs/raw IDs; they do not fabricate a known experiment.
- The existing seven-day first paid touch remains immutable until expiry. Catalogue navigation, reload, checkout and a subsequent different creative preserve the original creative, raw IDs, landing path and first-touch time. A D01 visitor returning through D02 within the window stays D01 for first-touch reporting. This is intentional acquisition history, not evidence that D02 had no assist.
- Gateway-order stash and order-finalization payloads carry the same normalized acquisition record. Website provenance stays `website_click`; no browser label becomes a native WhatsApp referral or proof of causal attribution.
- Canonical CarbonCraft WhatsApp links receive `[ad:web-d02-prospecting-ace-control]` or `[ad:web-d02-prospecting-trader-challenger]`. Missing/unrecognized creative content yields `[ad:web-d02-prospecting]`, allowing an inferred experiment-level assist without assigning an invented creative. Existing D01 markers are preserved for D01 visitors. Repeated link interactions do not duplicate markers, and raw IDs never enter the prefill.
- These prefill tags are editable text and remain inferred evidence. The backend measurement work owns reconciliation against exact Meta IDs and paid order truth. W02 direct Meta referrals are separate from this website change.

Backend coordination confirmed the existing generic `WebsiteAcquisition` schema already supports experiment, arm, raw IDs, UTMs, first-touch time and landing path. No schema migration or backend deployment was required for this website release. Creative identity uses the existing `utm_content`; no unsupported extra field was introduced.

## Payment wording and limits

Previously, closing the Razorpay window, receiving an unverified callback, or returning to an unfinished attempt all showed “Payment processing” and “We're checking your payment.” A dismissal alone establishes neither a payment nor an active status check. The shared fallback now says “Payment not confirmed,” explains not to pay again if a payment was completed, offers help checking its status, and retains “I didn't pay, go back.” WhatsApp help no longer tells the agent “I just paid” on behalf of a customer who may have dismissed the modal.

No Razorpay handler, callback ordering, verification, webhook, session marker, retry mechanism, payment event type, API route or backend logic changed. Only a verified first-payment response can trigger the existing Purchase event. The fallback is not automatic polling or a new payment-recovery system.

A real Android Instagram in-app browser → UPI app → browser return payment was not performed. Mocked browser checks verify this release's UI and event semantics, not physical-device app-switch reliability or Razorpay settlement. A supervised real-device test is still needed before claiming that flow has been verified. No conversion uplift is established by this change.

## Checks

- All 16 acquisition/payment tests passed, including the original D01 regressions, D02 creative/raw-ID persistence, expiry/first-touch behavior, bounded experiment recognition, inferred WhatsApp markers, validated stash/finalization equality and dismissal with no finalization request or Purchase.
- TypeScript and targeted ESLint passed. Production Docker build compiled Next 16.2.10 and generated 265 routes successfully using the existing public build arguments.
- Candidate and public live browser tests at 390px and 1440px covered Ace verified first payment, Trader unverified callback, and Trader modal dismissal. Both Classic service prices were checked: ₹2,999 self-transfer and ₹3,499 full service; upfront stayed ₹1,000.
- Each verified mock emitted exactly one ₹1,000 Purchase; unverified and dismissed mocks emitted zero. Dismissal issued only the gateway-order request. Reload retained the unconfirmed state, and the unpaid return action cleared the pending marker.
- Both creative-specific WhatsApp tags persisted to the payment-help link. No help link was followed or message sent. Both stash/finalization payloads retained matching raw IDs, creative, first touch and landing path. No horizontal overflow or JavaScript errors occurred.
- Browser network interception replaced payment/order APIs, blocked other writes and external analytics, and prevented WhatsApp navigation. No real gateway payment, order, analytics conversion or customer message was generated by verification.
- Public `/api/health` and the website container were healthy after publication.

Temporary evidence: `/tmp/cc-d02-website-browser/check.cjs`, `candidate-result.json`, `live-result.json`, and screenshots `live-390-dismissed.png`, `live-1440-dismissed.png` and corresponding unverified scenarios. These artifacts are diagnostic only, not runtime dependencies.

## Source, runtime and rollback

Work ran in `/opt/carboncraft-worktrees/d02-website-20260914` on `codex/d02-website-acquisition-20260914`, starting from core `bbc1e7f`. Isolated source commit `ff5f005` was applied to the operating checkout as `620e2fc`. Modified files: `new-website/lib/acquisition.ts`, `new-website/app/checkout/page.tsx`, and `new-website/tests/d01.test.cjs`. The existing owner's `config/Caddyfile` modification and another agent's backend files were preserved and excluded.

Only `website-next` was recreated with `docker compose up -d --no-deps --no-build website-next`. Live image: `sha256:d7244631807cb825e6f0ee677df079fb3ab8c3d893a9e2a81e6d60bdb1bfee68`, also tagged `carboncraft-website-next:d02-20260914`. The temporary localhost-only preview container was removed; no service or timer was added.

Previous runtime is retained as `carboncraft-website-next:before-d02-20260914` (`sha256:ff6a209c2d5f06a11ca0283d10d5846d5080e43bd091ed62ddf5c7d8610b6b26`). To roll back runtime, tag that backup as `carboncraft-website-next:latest` and recreate only `website-next` with the same no-dependency/no-build command. Revert `620e2fc` separately if reverting source. A rollback removes D02 storefront experiment/tag recognition and must be coordinated with the active experiment operator. No rollback was needed.
