# XAU/USD Trader catalogue page

The founder approved publishing the exact XAU/USD Trader design at standard Classic pricing: ₹2,999 self-transfer or ₹3,499 full-service, with a ₹1,000 advance. The page is live at [carboncraft.in/design/xau-usd-trader](https://carboncraft.in/design/xau-usd-trader).

## Product and implementation

- Added `xau-usd-trader` to `new-website/lib/data/designs.json`, under Crypto & Trader. Its design is the black card with gold-tone XAU/USD text, chart, mountain and gold-bar artwork shown in Instagram Reel `18106260362045573` / [DauD8h7vewe](https://www.instagram.com/reel/DauD8h7vewe/). It is separate from the existing Monopoly-style `day-trader` product.
- The shared statically generated product page, gallery, category list, sitemap and checkout lookup discover the new catalogue entry. No separate page framework or service was added.
- The default selection is Classic self-transfer. The existing shared pricing, service options, ₹1,000 Classic advance, refundable-until-engraving text, optional pickup and compatibility explanation remain the source of truth. This is a catalogue order, so no bring-your-own-design surcharge is added.
- The page adds a short design description and an explicit image note. Image 1 is an AI-assisted design illustration; image 2 is an authentic frame from the finished-card reveal in the original Reel. The illustration is not represented as a customer photo or evidence of a completed new order.
- The image paths are absolute first-party URLs, including the image stamped server-side into an order from its catalogue SKU. No backend, payment logic, CAPI, advertising configuration or customer record was changed.

## Assets and provenance

Final website assets:

| Asset | Purpose | Size |
| --- | --- | ---: |
| `/images/designs/xau-usd-trader/preview.webp` | Faithful front-facing design illustration, 1536×1024 | approximately 161 KB |
| `/images/designs/xau-usd-trader/workshop.webp` | Actual workshop frame, 720×1280 | approximately 42 KB |

Original inspected video: `/opt/carboncraft-ads/data/reels/videos/18106260362045573.mp4`. The workshop frame comes from the closing card reveal, using the second image of a one-per-three-seconds sample starting at 39 seconds. The final asset is a WebP encoding of that frame, without artwork reconstruction. Additional detail reference was a frame at 50 seconds.

The built-in image-generation tool created the illustration from the inspected complete-card frame and close-up. Its original output remains at `/root/.codex/generated_images/01a09cb0-c4c5-7481-852a-88076a5f9e68/exec-70ad5a84-fbef-49ba-9373-3198d46b3431.png`; the compressed website copy is tracked in the repository. The gold-ingot labels are part of the graphic artwork, not a claim that the physical bank card contains a one-kilogram gold bar.

Generation prompt:

> Create one faithful ecommerce product image for CarbonCraft's existing XAU/USD Trader metal bank-card design. EDIT TARGET is reference 1: isolate that exact single landscape card, remove the gloved hand and workshop background, straighten it into a clean directly front-facing horizontal card. Reference 2 is supporting high-detail reference for the lower-right gold-bar linework. PRESERVE the exact supplied artwork and layout: matte black face, thin gold inset rounded border, gold chip at left, text XAU/USD to its right, smaller GOLD / US DOLLAR below, flowing contour lines from the lower-left, small mountain below text, larger peaks in upper-right and at middle-right, ascending candlesticks climbing diagonally toward top-right, three outlined gold ingots lower-right. Preserve labels on main ingot FINE GOLD 999.9 and NET WT 1000g; those are printed artwork, not claims of actual gold material. Do not add a payment network logo, contactless icon, account number, cardholder name, invented artwork, packaging, other objects, captions or marketing copy. Keep exact rectangular bank-card proportions around 85.6:54 with rounded corners. Center card large (about 88% canvas width) against an off-white #f7f7f4 seamless background; very subtle natural contact shadow. Wide 3:2 canvas suited to a product detail image. Crisp engraved gold-on-black appearance, realistic restrained finish, keep original design recognizably identical. This is an illustrative catalog rendering of the reference card, not a new design.

Visual inspection confirmed the principal design, spelling, border, chip, mountains, chart and ingot layout agree with the Reel. Fine linework is illustrative; the actual workshop image is available in the gallery.

## Verification and deployment

- Core checkpoint: `c58fdf3`. Work ran in the isolated `codex/xau-usd-trader-20260914` worktree. Feature commit `39b680a` was applied to the operating checkout as `67b3772`. The pre-existing modified `config/Caddyfile` was preserved and excluded from these commits.
- Production Docker build completed from the isolated source with the existing Compose public build arguments. TypeScript, targeted ESLint, all 12 existing D01 acquisition/payment tests and four order-guide tests passed.
- Candidate browser checks at 390px and 1440px verified both Classic methods, correct catalogue SKU, ₹2,999/₹3,499 totals, ₹1,000 pay-now, no pickup by default, image decoding and gallery selection, no horizontal overflow and no JavaScript errors.
- The actual checkout requests were intercepted: raw ad identity and landing path were identical through gateway-order and order-finalization payloads. Mocked verified success emitted one ₹1,000 Purchase; mocked pending success emitted none. No real payment, order, analytics event or customer message was created by these checks.
- A separate isolated check verified `getCheckoutDesign` and `withCatalogImage` resolve the new SKU and replace any client-supplied image with the trusted catalogue image.
- New page is included in the generated sitemap. Public health and the website container were healthy immediately after publication around 03:21 IST on 14 September.
- Only `website-next` was recreated using `docker compose up -d --no-deps --no-build website-next`. Candidate/production image: `sha256:92466b9cbc7f98c6530ff30d7d4d7b7ffb6041374d5143499223ffd0d67f75ac`.

The same four browser scenarios passed against the live public page after publication, including real image downloads, service prices, first-payment truth and preserved acquisition payloads. Live sitemap and health checks also passed. The temporary preview container was removed after testing; no new persistent service or timer remains. Test script, screenshots and redacted outcome files live at `/tmp/cc-trader-browser/`; these temporary diagnostics are not website runtime dependencies.

## Attribution boundary for a future ad launch

This page preserves the existing paid-UTM/raw-Meta-ID acquisition contract. The current `lib/acquisition.ts` recognizes experiment/arm fields and WhatsApp arm labels specifically for D01. A future D02 launch must explicitly extend the experiment identifiers, backend/reporting reconciliation and guard before relying on D02 arm reporting. Creating this catalogue page does not activate an ad, raise a budget or complete that separate launch work.

## Rollback

Previous running website image is tagged `carboncraft-website-next:before-trader-20260914` (`sha256:5fd10c6b7beff46cce195ae6bae1623d8617245edaa074636e2696a9563cf2b7`). From `/opt/carboncraft`, restoring that image tag as `carboncraft-website-next:latest` and recreating only `website-next` with `--no-deps --no-build` restores the prior runtime. Revert `67b3772` separately if reverting source. Do not revert the owner's unrelated Caddy changes. No rollback was needed.

## Product-specific proof correction, 14 September around 03:27 IST

Final visual review identified two inherited product-template elements needing a narrower treatment on the new Trader page. The displayed `4.99 · 136 reviews` was computed from the brand-wide review file; all 136 records have no design identifier, and none is a verified Trader-specific review. The struck ₹5,999 came from a shared Classic MRP constant with a historical owner-declared-MRP comment. No product-specific MRP or previous selling-price evidence was established for this newly published catalogue entry.

Optional catalogue flags now suppress the review summary and struck price on `xau-usd-trader` only. The actual ₹2,999 self-transfer/₹3,499 full-service prices, ₹1,000 advance and refund/compatibility explanation remain visible. Defaults preserve existing products; no site-wide review or price policy was rewritten. Product JSON-LD continues to contain the current offer and no aggregateRating.

The correction passed a fresh production build, TypeScript and targeted lint. Candidate and live browser checks at 390px/1440px covered both Classic methods: no review count/rating/struck anchor, correct current prices and ₹1,000 reservation links, loaded product image, no overflow or JavaScript errors. The Ace reference retained its prior default presentation. The unchanged payment implementation was not re-tested in full; its earlier isolated checkout checks above remain applicable.

Core correction commit: `98aa6cc` (isolated source commit `dd3cc2b`). Only `website-next` was redeployed. Latest image: `sha256:ff6a209c2d5f06a11ca0283d10d5846d5080e43bd091ed62ddf5c7d8610b6b26`. The immediately previous Trader release is retained as `carboncraft-website-next:before-trader-proof-20260914`; the original pre-Trader rollback remains available separately. Temporary proof-preview container was removed. Final corrected screenshots and outcomes: `/tmp/cc-trader-browser/proof-live-390-self-pdp.png`, `proof-live-1440-self-pdp.png` and `proof-live-result.json`.
