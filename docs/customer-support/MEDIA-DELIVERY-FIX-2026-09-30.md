# Catalogue image delivery correction, 30 September 2026

## Observed failure

Catalogue previews were submitted as `image.link` pointing to website WebP files.
Meta accepted the message request but later reported “Media upload error” through
the delivery webhook. All 23 failed image messages in the preceding two days used
remote WebP files. In the reported conversation, the reviewed JPEG sample and
YouTube JPEG thumbnail succeeded; catalogue designs CC-N384, CC-N378 and CC-N408
failed. The existing stored/logged receipt retains the generic failure reason,
not the full original provider error detail.

The website's browser-compatible format was being reused without conversion for
WhatsApp's JPEG/PNG image transport. This is a transport defect, independent of
Mira's reasoning or model selection.

## Deployed correction

`customer_pilot_media.materialize` now resolves remote catalogue images against
the two checked-in approved catalogues. It also covers link payloads queued before
this fix. Downloads cannot follow redirects, receive provider credentials, or
fetch arbitrary model/customer URLs. Source download has byte and time limits.

Pillow decodes actual JPEG/PNG/WebP bytes, rejects animations and excessive pixel
counts, flattens transparency on white, strips metadata and emits RGB JPEG at up
to 2400px and quality 92 (lower quality only if needed to meet the 5 MB bound).
Converted images are atomically cached for 24 hours under a URL-derived filename.
Each send uploads that file with `image/jpeg` to the conversation channel's Meta
media endpoint and sends the returned media ID. The inbox stores the local image
reference, so browser previews and quoted-image understanding continue to work.
No model call or token consumption is needed for this conversion.

Reviewed sample photos and generated PNG previews retain their existing native
upload path. The already supported order-guide JPEG and video flow are unchanged.
Old failed messages were not marked delivered or automatically resent.

## Validation and deployment

- 20 new transport tests passed, including actual WebP bytes, transparency,
  unsupported/animated files, blocked arbitrary URLs and redirects, response/size
  failures, native upload payloads, cache reuse, and sample/generated compatibility.
- 54 tests passed across transport, image selection and reply policies.
- Meta's live upload endpoint accepted converted CC-N384 (203142 bytes), CC-N378
  (343638 bytes), and CC-N408 (232503 bytes). These checks uploaded files only;
  they did not send customer messages or prove recipient delivery.
- Built the tested media module on the current deployed backend image and updated
  backend, queue-worker and scheduler. All three reported healthy; conversation
  and design host workers were active. Runtime media source hash matched checkout.
- Unrelated working-tree DTDC changes were excluded from the deployment image.
- Scoped runtime image: `carboncraft-media-fix:20260930`. Pre-change backend,
  queue and scheduler image tags are retained as `carboncraft-media-backup`,
  `carboncraft-media-queue-backup`, and `carboncraft-media-scheduler-backup`, each
  with tag `20260930`. No migration or model/configuration change was required.

Private verification/build files are under ignored
`output/customer-support-pilot/media-fix/`.
