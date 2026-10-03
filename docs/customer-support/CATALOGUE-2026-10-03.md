# Complete design catalogue and production update

3 October 2026. Founder authorized production deployment, a complete catalogue, manual team pricing for bulk orders, and ₹400 per separate pickup. Several cards/orders collected together from one address incur one ₹400 fee. Separate addresses or dates mean separate pickups. Existing separate order ledgers still need team coordination before adding another fee; cross-order grouping is not an implemented capability.

## Published catalogue

- [Customer PDF](https://api-dashboard.carboncraft.in/uploads/carboncraft-design-catalogue-2026-10.pdf): **310 approved designs, 13 collections, 85 pages, 15,518,461 bytes**. Clickable collection index, bookmarks and individual design-page links. Names/card details are examples. Prices are intentionally separate so the PDF does not become an outdated quote.
- [Meta import CSV](https://api-dashboard.carboncraft.in/uploads/carboncraft-design-catalogue-2026-10-meta-feed.csv): 310 products with stable design IDs, website links and approved JPEG previews. ₹2,999 is the complete standard self-transfer product price including the kit, not a deposit or bulk quote. Full service is separately described. Availability is made-to-order (`available for order`). This file is prepared, **not imported or published to Meta**.
- Source: `new-website/components/catalogue-preview/catalogue.json`, its approved mockups under `new-website/public/catalogue-preview-assets`, and matching IDs from `customer_pilot_catalogue_full.json`. No private sample/customer images enter this catalogue. The separate AMEX collection retains its existing MetalExpress links, samples and verified variant prices.

The current connected Meta app has no linked product catalogue. Its owned-catalogue API returned HTTP 403 / code 200, “This application has not been approved to use this API.” Granted permissions omit catalogue management. The founder explicitly allowed an owned catalogue instead, so this is not a blocker to the PDF release. Native Meta catalogue browsing requires approved catalogue access, an imported catalogue and WhatsApp linking, followed by an actual account-level verification. Do not claim the PDF is a native Meta shop.

## Runtime behavior

`design_catalogue` is a fixed approved resource in customer and private reply schemas. Customers asking for the complete catalogue can receive an actual native WhatsApp document; specific style recommendations still use short image lists and individual links. Selecting this attachment requires no additional model call and does not insert the PDF or its full image library into the model context.

The gateway reads the exact local PDF, checks its approved SHA-256 and bounded size, uploads it to the current channel as `application/pdf`, then sends its provider media ID, filename and caption. It stores the outbound as a document with its public preview URL. No model-controlled file path or arbitrary document URL is accepted. Private sends preserve existing review, scope, ownership and duplicate/uncertain-send behavior. An upload failure before `/messages` stays privately reviewable without substituting text.

The private panel shows the cover, PDF size, open link and an explicit PDF send control. A lightweight HEAD request checks the real PDF; the panel does not load 85 pages into the inbox. Missing documents disable sending. Bulk quotes create a team task without automatically transferring the conversation away from Mira. Current pickup and bulk facts also enter relevant scheduled learning reviews, preventing historical per-card assumptions from becoming new lessons.

## Verification and release

- 109 backend checks passed on the exact final image: native image/document transport, approved resources, normal lifecycle, private collaboration and learning-analysis facts. The initial duplicate-completion test expected success where the established API correctly returns 409; the corrected test verifies rejection and absence of duplicate sends.
- Four synthetic no-send Astra trials passed: private catalogue attachment, customer catalogue request, 23-card manual quote task with Mira ownership retained, and three cards collected together for one ₹400 pickup fee. Tests did not contact customers or create live orders.
- PDF validation found every design code, 408 working PDF annotations (310 design links, 13 collection jumps and 85 page-footer links), and 13 bookmarks. Cover and sample pages visually inspected; all source designs included once. Public PDF/feed/JPEG and sampled website destinations return HTTP 200.
- The actual configured WhatsApp channel accepted the 15.5 MB PDF at `/media` and returned a media ID. **No `/messages` request was made by this validation**, so recipient delivery is not claimed.
- Frontend lint, type/build and mocked desktop/mobile panel tests passed, including unavailable-PDF handling and reviewed sending. Authenticated live browser checks loaded the actual PDF/cover in a browser-only draft fixture: no overflow, page errors or failed Mira reads; all customer mutations blocked. Three analytics POSTs were blocked by the harness.
- Eight scoped backend files were overlaid on each exact live backend/queue/scheduler base. All 24 source hashes, 22 dashboard build files and 313 published artefacts match. Four application containers healthy, both subscription workers active, API/dashboard HTTP 200. Production mode, existing follow-ups and recurring reviews remain enabled. No schema/model change, broadcast, automatic catalogue import or unrelated printer/courier deployment.

Rollback source: `3e5429d`, tag `codex/before-catalogue-production-20261003`. Exact previous images: `carboncraft-before-catalogue-{backend,queue-worker,scheduler,dashboard}:20261003`. Drain in-flight work before restoring the saved images with the clean compose manifest. Retain the public catalogue files for already-delivered document links and preserve all outbound/payment audit data. New catalogue drafts need the new schema to send; do not replay them with the older worker/API contract.

Release manifests, API diagnostics, model trials, screenshots and native upload identity remain under ignored `output/customer-support-pilot/catalogue-2026-10-03/`. No credentials or customer evidence are committed.

## Updating the collection

`scripts/build_mira_catalogue.py` rebuilds from the approved website collection using build-time ReportLab, Pillow and PyMuPDF. Select a new versioned edition/filename for a changed publication; do not overwrite a published PDF silently. Run the builder with `--output` pointing to a private build directory, review its pages and pricing feed, publish the PDF/cover/JPEG/feed files atomically into the existing uploads volume, and update `customer_pilot_catalogue_document.json` with the newly checked manifest. Update the prompt's design count, rerun resource checks and deploy the matching manifest before Mira uses a new file. The backend startup does not depend on PDF-building libraries.
