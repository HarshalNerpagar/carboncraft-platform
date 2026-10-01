# Private approved videos and exact MetalExpress quotes

1 October 2026. Founder reported a private request to send the self-transfer video resulting in a caption alone, and an incorrect standard-card price for MX Forest.

## Findings and changes

The private response contract and send endpoint supported text and generated images, but not approved resources. Mira correctly said no video was sent, while the UI could send its caption and label that entry sent. The approved self-transfer MP4 itself is available: HTTP 200, 15,444,437 bytes, H264/AAC, approximately 95 seconds. The affected customer subsequently received a manually sent video; this release does not resend it.

PrivateReply now accepts one optional approved resource ID: `self_transfer` or `order_guide`. A video request prepares the actual DIY video plus editable caption for staff review. The order guide prepares its existing thumbnail and YouTube link. The panel displays the video/image and requires the preview to load before enabling review/send. Approval sends one native WhatsApp media message with its caption, records its real media type/URL, and credits the staff member. No private URL, arbitrary file or model-supplied attachment is executable. Text-only drafts, generated concepts, role/scope checks, human control, stale-context checks, messaging windows and single-attempt delivery semantics remain supported. Ambiguous provider responses do not trigger a text fallback or automatic retry.

Mira's quote schema had no MX variant and therefore reused CarbonCraft's standard-card price. A nullable `mx_variant` now selects a verified ready-made SKU. The backend calculates its price, advance and balance, and stores the exact variant in the quote ledger, order design and payment item. Orders use the existing `american_express` card type, retaining their originating WhatsApp conversation brand. No brand reassignment or website modification. Historical quotes that omit the new field still compare correctly; a new variant cannot silently equal an old generic quote. Custom MX artwork and NFC combinations remain outside these verified SKU prices.

## Verified current prices

Founder requested checking the exact website prices. Read-only browser checks exercised both service selectors for all five live [MetalExpress products](https://metalexpress.in/) and agreed with `metalexpress/website/src/lib/products.ts`.

| Design | Self-transfer | Full service |
| --- | ---: | ---: |
| AMEX Gold | ₹2,999 | ₹3,499 |
| AMEX Platinum / MX Silver | ₹2,999 | ₹3,499 |
| Black Centurion | ₹3,499 | ₹3,999 |
| Black Centurion Forest | ₹3,499 | ₹3,999 |
| AMEX Satellite | ₹3,499 | ₹3,999 |

Standard advance ₹1,000. Optional full-service pickup is separately ₹400. Premium full service is exactly ₹3,999, interpreting the founder's spoken “4,000” against the website as requested. Existing discretionary discount authority applies to the correct SKU; narrower active chat guidance still applies. No new bulk, stacking or public discount policy. Customer-facing replies use trusted MX price/link placeholders; do not recite the whole table for a single-product question.

## Verification and release

- 90 focused policy, private collaboration, resource, checkout and ownership checks passed in disposable PostgreSQL, with synthetic WhatsApp responses.
- 18 generated-image and native-payment regression checks passed.
- 32 mocked browser assertions passed on desktop/mobile, including actual MP4 metadata/rendering, preview failure disabling send, private review and single send.
- Production dashboard build and focused lint passed. Existing bundle/CSS warnings are unchanged.
- Small no-send model replays cover private video selection, summary without attachment, private Forest price and customer Forest/Satellite quotes.

Rollback checkpoint: `4af8c91`, tag `codex/before-mira-resources-mx-20261001`. No database migration or model change. Deployment overlays only six approved backend files and the dashboard on each current service image, excluding unrelated bridge, courier, printer, website and research work. Exact per-service rollback images and private evidence remain under ignored `output/customer-support-pilot/resources-mx-2026-10-01/`.

Production release completed: backend, queue worker, scheduler and dashboard are healthy, both subscription workers active, and deployed source/build hashes match. Authenticated read-only browser verification loaded the affected private history and rendered the public approved video in the deployed panel on desktop/mobile with no page errors, failed Mira requests or horizontal overflow. The new resource entry used for that visual check existed only in the browser response fixture, never in production storage. All state-changing browser requests were blocked; no customer message, new order or payment request was forced during verification.
