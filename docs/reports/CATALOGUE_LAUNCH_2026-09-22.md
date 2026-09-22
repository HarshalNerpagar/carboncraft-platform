# Catalogue launch — 22 September 2026

The approved 310-design catalogue is now the primary `/designs` page. The 219 original designs remain available at `/legacy-designs`; their `/design/<slug>` URLs and checkout still work. Existing preview URLs redirect to the corresponding public catalogue, category or product. The global header/footer and existing product-page template are shared.

## Product and fulfilment behavior

Each new design is sold in the single finish pictured. Front, back and combined images are available on the product page. The checkout shows that finish, and the API stamps the canonical design ID, name, finish and artwork URL into both the gateway cart stash and final order. The exact finish is also recorded in fulfilment notes. Prices, pickup, COD and deposit amounts for the new designs are derived server-side; browser-supplied artwork and pricing cannot override those fields.

The backend mapping now distinguishes a matte-black body with gold engraving from a gold body. Brushed silver uses the existing CRM `website_design` bucket because there is no silver enum; the complete material/engraving description is in the order notes and its image is attached. No database migration.

Recommend adding further finish renders in batches based on sales. Do not advertise an unpictured finish as though its image already exists.

## Validation

- Production Next build, TypeScript and targeted ESLint passed.
- 24 isolated frontend payment/acquisition/tracking unit tests passed.
- 18 isolated backend payment-truth tests passed: captured amount/currency/order matching, invalid signatures, duplicate callback/webhook races, provisional orders and recovery failures.
- 2 backend finish tests passed, covering all four body finishes against misleading design names and legacy mappings.
- Browser layout and navigation tests passed at 320, 360, 390, 430, 768, 1024 and 1440 px. Repeated against the public domain after launch. Shared chrome, 14-design rails, text-only See more, single collapsed search, favourites, filters, all-collections reset, history and horizontal category position verified.
- Isolated full checkout through the REAL Next API proxies, using a local mock gateway/backend: all four finishes, Classic self/full-service, TapNpay, COD, pickup, delivery details and confirmation. Dismissal, unverified callback and reload remain pending; an outage permits retry; invalid designs/sessionless detail URLs cannot confirm a payment. Forged image/name/finish/price values are replaced server-side. Rate-limit and invalid-amount guards tested.
- Load pass: **1,168 requests, 20 concurrent, zero failed requests**, 6.01 s total, p50 83.2 ms, p95 215.9 ms, maximum 350.5 ms. Local isolated production image; these are origin timings, not mobile internet performance. Included all 310 new products, 219 old products, 620 full/thumbnail assets, all categories and main/static routes.
- All new products are present in the sitemap. Invalid product/category paths return 404. Legacy category links redirect to the archive when their category is not part of the new collection.
- Production backend fetched a new-design WebP successfully (200, correct content type), confirming fulfilment can access the artwork.
- Public domain: verified all four finish examples from product page into checkout, legacy catalogue/category access, and preview redirects. No live Pay button was pressed.

## Analytics

Existing configuration retained: GA4 `G-LLXMY0GFRC`, Meta Pixel `957103396186636`.

GA4 now explicitly measures pathname changes and buffers events before its SDK is ready. Its automatic initial page event is disabled to avoid duplicates. Existing custom funnel names are preserved; standard `view_item`, `begin_checkout` and `purchase` events are also emitted. Verified purchase uses INR, the actual deposit collected, a stable transaction ID and separate local deduplication from Meta. Search/filter URL changes do not create extra page views.

Meta `PageView`, `ViewContent`, `InitiateCheckout` and `Purchase` were checked in the checkout browser tests. Purchase is gated on server payment verification and carries the backend's stable event ID. Reload does not create another acquisition purchase.

Google's real SDK generated one collection request for the initial catalogue and one for a client-side category navigation. Both configured IDs were verified again on the public domain. The post-launch audit found a hosting-injected Google tag producing an additional initial page view. The app now recognises that same tag, avoids loading/configuring it twice, lets it own the initial document view, and measures later App Router transitions itself. Public-domain SDK requests confirmed exactly two page views for the initial page and category change, including batched collection requests. **All analytics collection and first-party test beacons were intercepted** to keep test activity out of reporting. Dashboard receipt/attribution was not independently verified; this validation establishes browser integration and payload correctness, not a claim of GA Realtime or Meta Events Manager confirmation. This release does not add or claim a new Meta Conversions API integration.

Payment tests used mocks; no money was charged and no test customer notifications were sent. Production credentials were checked for presence/live mode without printing them. Backend payment tests had network disabled.

Implementation references: [Google SPA measurement](https://developers.google.com/analytics/devguides/collection/ga4/single-page-applications) describes counting each virtual screen; [Razorpay webhook guidance](https://github.com/razorpay/markdown-docs/blob/master/webhooks.md) describes supplementing webhooks with API verification for immediate customer confirmation.

## Deployment and rollback

The backend/queue update is a minimal layer over each previously deployed image, preserving installed dependencies. Build recipe: `scripts/catalogue-launch/Dockerfile.backend`; the same source change is also in `backend/app/api/website/orders.py` for future normal builds.

A healthy temporary website release served requests during the normal `website-next` container replacement. Caddy now points back to the standard `website-next:3000` service. New catalogue assets use that service; the isolated old review build stays available only for its old chunk namespace.

Saved rollback images:

- `carboncraft-website-next:before-catalogue-launch-20260922`
- `carboncraft-backend:before-catalogue-launch-20260922`
- `carboncraft-queue_worker:before-catalogue-launch-20260922`

Caddy backup and screenshots: `/opt/carboncraft/backups/catalogue-launch-20260922/`.

To roll back the website, retag its saved image as `carboncraft-website-next:latest`, run `docker compose up -d --no-deps --no-build website-next`, restore `Caddyfile.before` from the backup directory, validate and reload Caddy. This restores the original `/designs` and the separate preview. If needed, similarly retag the saved backend and queue images as `carboncraft-backend:latest` / `carboncraft-queue-worker:latest`, and recreate only those services. Do not rebuild during rollback.

Test entry points are under `new-website/tests/catalogue-launch/`, with the shared browser regression at `new-website/tests/catalogue-preview/browser.cjs`. Payment/load scripts refuse non-local targets. Post-launch browser checks only browse publicly and never create gateway orders.

## Desktop review

The launch checkpoint is `ab3121d`. Desktop/laptop rails now show four cards instead of five, approximately 25% wider. Mobile retains its existing card size. Live widths checked at 390, 1024, 1280, 1440 and 1920 pixels without overflow.

## Homepage catalogue refresh

Replaced all five legacy hero slides and all eight featured collection tiles with designs from the approved live catalogue. Millionaires Society opens the hero, followed by The Arrival, Panther Principal, Saanvi Sovereign Signature and Grand Tour. The collection includes status, signature, travel, crypto, devotion, zodiac and motorsport designs. Names, image paths, product links and the 310-design count resolve from the catalogue source; only the selected records are passed to the hero client component.

Front/back source mockups are displayed with the same front-only crop as the catalogue. The opening hero image loads eagerly; the existing swipe, dot controls, reduced-motion handling, layout, pricing and analytics remain in place.

Validation: TypeScript, targeted ESLint and production build passed. Browser checks against both the staged build and https://carboncraft.in passed at 390px and 1440px: five hero slides, eight current product links, decoded images, current count, no horizontal overflow and no browser runtime errors. Screenshots were reviewed and saved in the launch backup directory. Deployed through the healthy temporary release, then restored Caddy to the healthy normal website-next service.
