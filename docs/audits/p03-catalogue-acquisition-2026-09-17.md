# P03 catalogue acquisition readiness and deployment

17 September 2026, 01:26–01:32 IST. Founder-authorized catalogue advertising test; coordinated deployment with the ads task. Only website experiment recognition changed. No new price, payment behavior, CAPI, backend, customer send, or unrelated design change.

## Change

`new-website/lib/acquisition.ts` recognizes P03 / `cc-web-p03`, arm `prospecting`, and bounded creative help labels `ace-control`, `trader-reference`, `lucky-number`. Actual numeric campaign/ad-set/ad IDs continue through the existing validated acquisition object; none is invented or hardcoded in this frontend patch. Unknown creative labels get the experiment-level help marker only. The existing seven-day first-paid-touch policy remains: later P03 clicks do not overwrite an eligible earlier D01/D02 attribution. Help text is browser-reported/inferred and does not become a native WhatsApp ad referral.

Catalogue `/designs` already was an approved acquisition landing path. Product navigation and checkout consume the existing browser acquisition storage, including gateway stash and finalization normalization. Backend `WebsiteAcquisition` accepts bounded experiment strings and the WhatsApp prefill parser accepts bounded slugs, so no backend deployment was necessary.

## Validation

- `npm run test:d01`: 19 passing payment/attribution tests, including three added tests for P03 catalogue cross-navigation, earlier-first-touch preservation/expiry, known help markers, and identical acquisition surviving proxy gateway stash/finalization when another design is selected.
- `npm run typecheck`: passed.
- `npx eslint lib/acquisition.ts`: passed.
- `docker compose build website-next`: full production Next.js build passed with existing public build arguments. Build output `/tmp/carboncraft-p03-website-build.log`.
- Initial live browser fixture selected the first catalogue design, Ace, which violated the test's requirement to exercise a different design. Fixed the smoke selector to exclude Ace/Trader and reran; no application fix was required.
- Live Chromium mobile (390×844) against `https://carboncraft.in`, completed **01:31:38 IST**: all three P03 creative labels entered `/designs`, clicked `/design/taurus-zodiac`, navigated to checkout and retained identical raw fixture IDs, P03 labels and `/designs` original landing. Correct `[ad:web-p03-prospecting-<creative>]` help marker and tagged `checkout_started` verified for each. No page errors; Pay ₹1,000 button present.
- Browser analytics were intercepted, third-party analytics blocked, and payment/order endpoints blocked. **Zero payment/order requests and no real order or payment**. This is not a real Instagram app→UPI handoff test. Fixture IDs are deliberately synthetic numeric values; actual launch IDs are verified separately in the ads execution record.
- Smoke script `/tmp/cc-p03-browser.cjs`; safe aggregate result `/tmp/cc-p03-browser-results.json`.

## Deployment

Built image `carboncraft-website-next:latest` / `sha256:9d3861bccaa5c18008856e03bfe8d1a41bf3109a5787a8984ee5965cac2a4a35`.

Executed only `docker compose up -d --no-deps website-next` in `/opt/carboncraft`. Service/container read-back: new image, running, healthy; public `/api/health` returned healthy at 01:31:17 IST. Backend and other services were not restarted. Existing unrelated `config/Caddyfile` edits were preserved.

Previous running image: `sha256:d7244631807cb825e6f0ee677df079fb3ab8c3d893a9e2a81e6d60bdb1bfee68`. If rollback is needed, coordinate a website-only image rollback and pause the new acquisition test until P03 readiness is restored; do not silently keep spending while stripping the experiment label. No rollback was necessary.
