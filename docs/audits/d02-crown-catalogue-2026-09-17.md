# Crown 7 catalogue readiness and D02 creative attribution

17 September 2026, approximately 01:39–01:42 IST. Founder confirmed Crown 7 at standard Classic prices and directed retaining the existing campaign structure. This website update supports the root ads task's continued D02 experiment, not a new campaign activation. Earlier P03 recognition remains harmless prepared support; it does not activate ads or replace saved attribution.

## Published catalogue design

`https://carboncraft.in/design/crown-7` is a real catalogue SKU, also discoverable from `/designs`, using the existing product/configurator/checkout path. Classic self-transfer ₹2,999, full service ₹3,499, ₹1,000 deposit come from existing shared pricing; no price or refund term was changed. The page states that this is the number 7 design; it does not promise arbitrary replacement artwork or good fortune at the standard price.

Images are authentic frames extracted from the already stored CarbonCraft video `/opt/carboncraft-ads/data/reels/videos/18166112062478601.mp4` (Instagram media 18166112062478601; exact Crown Reel). Primary `finished.webp` is frame 47.5s, after chip transfer; secondary `workshop.webp` is frame 29.8s, before chip transfer. Both were visually inspected: actual crowned 7/gold-tone card, no card number, customer name or security code. No generated product illustration, fabricated review, bestseller claim or inflated price anchor was added. The page explicitly labels these actual workshop images. Local static image files total about 73KB.

`new-website/lib/acquisition.ts` extends the existing D02 creative allowlist and help-marker replacement to `lucky-number`, preserving `ace-control` and `trader-challenger`. Marker: `[ad:web-d02-prospecting-lucky-number]`. These remain browser-reported help labels, not native WhatsApp referrals; raw ad IDs and first-touch policy are unchanged.

## Validation and live read-back

- Nineteen payment/attribution tests passed; existing D02 navigation, help marker and proxy stash/finalization scenarios now include `lucky-number`.
- TypeScript and focused acquisition ESLint passed; full production Next.js Docker build passed.
- Only `docker compose up -d --no-deps website-next` was deployed. New image `sha256:830938380c3c32ce56a48964fcc079302ae1842b947491bba36337b18cd75d3d`, container and public `/api/health` healthy. Previous image `sha256:9d3861bccaa5c18008856e03bfe8d1a41bf3109a5787a8984ee5965cac2a4a35` retained as rollback reference.
- Live mobile Chromium 390×844 completed **01:41:48 IST**. All three D02 labels entered tagged `/designs`, clicked the Crown 7 catalogue tile, loaded the actual image, showed both Classic prices and reached checkout with the Pay ₹1,000 button. Original `/designs` acquisition and raw fixture numeric IDs remained unchanged; matching D02 help markers and tagged checkout events were verified. Zero page errors.
- Analytics were intercepted and payment/order endpoints blocked. **No real order, payment, customer message or analytics contamination.** Test fixture IDs do not assert real Meta identity. No Instagram-app-to-UPI handoff claim is made.
- Private local smoke script/result: `/tmp/cc-d02-crown-browser.cjs`, `/tmp/cc-d02-crown-browser-results.json`; build log `/tmp/carboncraft-d02-crown-website-build.log`.

Unrelated `config/Caddyfile` working changes were preserved. No backend deployment, CAPI change or scheduler action.
