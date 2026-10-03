# Original AMEX samples

3 October 2026. Founder rejected generated enhancements because the original artwork must stay intact and requested the existing labelled front-and-back photos plus two showcase videos.

## Follow-up release: Gold pair and two original showcase videos

The founder supplied three direct Drive file links, completing the original sample set. Gold's labelled front/back JPEG (162,073 bytes), the Gold showcase MP4 (5,800,287 bytes, 14 seconds) and the Platinum/Silver showcase MP4 (4,419,515 bytes, 12 seconds) were downloaded and visually inspected. The founder explicitly confirmed that the visible Silver video number is a dummy sample number. All three assets are original, unchanged bytes; no regeneration, retouching or transcoding. The new Gold pair masks most card digits. Both videos use H.264/AAC; sizes and formats fit [Meta's documented media requirements](https://www.postman.com/meta/whatsapp-business-platform/folder/13382743-ecb27be5-4d27-4763-bbee-6a8002c04bf3).

The approved library now offers all five original paired AMEX photographs: Gold, Platinum/Silver, Centurion Black, Forest and Satellite. `amex_gold_sample`, `amex_gold_video` and `amex_platinum_video` are selectable in both customer replies and the private Mira panel. Prefer the matching paired photograph for sample requests; use the relevant showcase video when requested or useful to show the finish in motion. No blanket sending of every asset, no substituted DIY/order guide, no pricing change. The old Gold front preview is retained for historical identity but no longer the preferred sample.

The video registry pins each exact filename, byte size, hash, title, caption and variant. Videos live in persistent uploads outside Git. Shared native-media transmission reads only these approved local files, checks size/hash, uploads to the selected WhatsApp channel, then sends Meta's returned media ID. Preview links are for the panel, not a fallback that asks Meta to fetch Drive. Changed/missing files fail before any customer message; uncertain sends retain existing no-replay behavior. No extra model inference is introduced.

Validation: 76 focused checks passed against the exact release image, including both videos through private preview/review/send and autonomous outbox paths, native media persistence, repeat-click protection, tamper/missing/symlink/size/URL rejection, original samples and existing collaboration behavior. Dashboard TypeScript passed; only resource-ID typing changed, so the existing generic video renderer needs no new bundle. Public file bytes match the three sources. All eight deployed file hashes match in backend, queue worker and scheduler; all three services are healthy and both host workers active. Three founder-only real test messages were accepted, then Meta delivery webhooks confirmed all three **delivered** with no failures. Test sends preserved Mira ownership.

Rollback: source `8442e88`, tag `codex/before-amex-gold-videos-20261003`; exact prior images `carboncraft-before-amex-gold-videos-{backend,queue-worker,scheduler}:20261003`. Release images `carboncraft-mira-amex-gold-videos-{backend,queue-worker,scheduler}:20261003`. Deploy used an eight-file overlay and the approved compose snapshot, excluding unrelated printer/courier work. No database migration. Preserve published files and sent-message evidence on rollback. Source provenance, deployment manifest, checks and delivery evidence: `output/customer-support-pilot/amex-gold-videos-2026-10-03/` (private, outside Git).

## Earlier release, before the three direct links

The pending-assets statements below describe the earlier release and are superseded by the follow-up above.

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
