# Catalogue attachment visibility and opening

4 October 2026. Founder reported that catalogue sends looked like text-only replies, including from the private panel.

## Evidence and cause

Read-only inspection found three native catalogue document messages with provider delivery and read receipts, and no failure receipt. One came from a reviewed private-panel send; two came from Mira. The public PDF returned HTTP 200 with the expected content type. A separate private catalogue draft was stale and never sent. These facts do not establish that every reported attempt succeeded.

The shared inbox message renderer handled images, video and audio, but omitted documents entirely. A PDF therefore appeared as its caption alone, and a captionless document appeared empty. The existing private panel already prepared and sent the PDF correctly in the verified private example. The founder subsequently pasted a PDF link in that conversation, consistent with the missing attachment display. This is not evidence of a Meta upload failure.

The authenticated media endpoint also treated the hosted catalogue as a provider download and returned a nameless binary stream. It now serves the existing locally stored, hash-verified approved PDF with its proper filename and `application/pdf` content type, after authentication. Missing or altered files fail explicitly. This avoids sending the provider credential to the public catalogue URL.

## Change

The inbox displays an openable document tile, filename, caption and existing delivery/read/failure indicators. It supports incoming and outgoing files, including messages already saved before this release. Missing attachments are visible as unavailable; malformed filenames cannot crash the chat. Opening uses the authenticated message endpoint, not a URL supplied by a customer. Large documents are not prefetched while reading chats. Quoted-document navigation continues to use the original message.

No customer messages are replayed. No changes to PDF contents, payment handling, ownership, model or review rules. A stale draft still needs a fresh review; this release does not silently send it.

## Verification

- 25 backend checks passed on source and the exact release image, covering PDF bytes/type/name, authentication, missing/changed files and existing media upload protections.
- Browser checks passed against source and the exact production dashboard image on desktop/mobile: attachment visibility, incoming filename, captionless/missing/malformed documents, read/failure labels, original-message navigation, authenticated open-on-click, no eager downloads or customer writes.
- Existing Mira panel suite: 103 checks, zero page errors, synthetic traffic only; includes reviewed PDF sending and unavailable-file behavior.
- TypeScript and production build passed. Scoped ESLint has zero errors and one pre-existing `history` hook-dependency warning in MessageList. React checklist review: no added fetch/effect on render, no extra dependencies, keyboard-accessible labelled links, long-name wrapping, no prefetch of the 15.5 MB PDF.

Rollback checkpoint: `86881c1`. Previous images: `carboncraft-before-catalogue-inbox-backend:20261004` and `carboncraft-before-catalogue-inbox-dashboard:20261004`. Scoped overlay on the live images; only backend API and dashboard change. No schema migration. Private manifests, screenshots and logs are under ignored `output/customer-support-pilot/catalogue-inbox-2026-10-04/`. Unrelated printer/courier work is excluded.

Production verified at 13:00 IST; source `6fc79de`. The authenticated live desktop/mobile inbox shows an existing catalogue and read receipt. Clicking requests the PDF successfully (HTTP 200); bytes match the approved SHA-256 and anonymous access is rejected. No browser page/media errors. All 22 dashboard build files and backend source match the release manifest; both containers healthy and both subscription workers active. Live validation forwarded no customer mutations. PDF viewer verification checks the document response rather than waiting for Chromium’s internal PDF viewer to emit a normal page DOM event.
