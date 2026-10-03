# Original AMEX samples

3 October 2026. Founder rejected generated enhancements because the original artwork must stay intact and requested the existing labelled front-and-back photos plus two showcase videos.

## Verified source and implemented behavior

The provided Google Drive folder was downloaded and visually inspected: 11 JPEG files, one exact duplicate, ten unique images. Four are labelled front-and-back pairs: AMEX Centurion Black, Forest, Platinum/Silver and Satellite. The other images are individual views. Both the connector listing and public folder page lacked the Gold pair and the two video files shown in the later screenshot. Direct links were requested; those three assets remain pending. No Gold back or video was invented or substituted.

All four original pair JPEGs are now in the reviewed library, unchanged. The source, packaged asset and publicly served preview hashes match. Structured face/variant metadata and conditional sample instructions prefer the correct paired real photograph over an existing front-only mockup. Customer wording remains AMEX or American Express. The existing Gold front preview remains available as a front preview. Prices and business rules are unchanged.

The private Mira panel can prepare each original photo as a real resource, show its correct title/preview and send it using the existing reviewed action. Customer replies can select the same sample through catalogue IDs or resource IDs. The resource preview link is display-only: outbound transmission uploads the pinned local original with SHA-256 validation, uses Meta's returned media ID and stores the correct local image reference. Staff send retains existing scoped authorization, messaging window, ownership, stale-context, durable attempt and idempotency behavior. No image generation is used for these samples.

## Verification and release

- 62 focused backend checks passed, plus a newly added autonomous original-photo lifecycle check (63 total). Covered all four private photo resources, preview metadata, native upload, persistence and duplicate-send protection, alongside existing guide/PDF and collaboration behavior.
- Dashboard TypeScript build passed. The only frontend change expands the resource-ID type; its runtime rendering is unchanged, so no dashboard bundle replacement was needed.
- Backend, queue worker and scheduler received an isolated eleven-file overlay on their current images. All deployed source hashes match, all three containers are healthy, and both subscription workers are active. No database migration, unrelated courier/printer changes or website redesign.
- Four real test photos were sent only to the founder's authorized personal WhatsApp through the existing reviewed-send service, with durable per-resource request keys. Meta delivery webhooks confirmed all four delivered without failure. Mira ownership was preserved. No other customer was messaged as a release test.

Rollback source: `a454757`, tag `codex/before-amex-originals-20261003`. Prior image tags: `carboncraft-before-amex-originals-{backend,queue-worker,scheduler}:20261003`. Release tags: `carboncraft-mira-amex-originals-{backend,queue-worker,scheduler}:20261003`. Preserve sent media and delivery evidence on rollback. Private release manifests, tests and founder-send audit are under `output/customer-support-pilot/amex-originals-2026-10-03/`.

The rejected generated candidates remain private working artifacts, outside Git and the serving library. The Gold pair and two showcase videos cannot be published until their actual source files are located and inspected.
