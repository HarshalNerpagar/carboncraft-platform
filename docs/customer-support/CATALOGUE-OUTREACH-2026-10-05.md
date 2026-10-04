# Catalogue discovery and approved follow-up capabilities

## Approved direction

On 5 October the founder approved catalogue sharing as a normal discovery step, relevant artwork in follow-ups, remembering prior sends, continuing to quote/payment once a design is chosen, and resolving related operational capability gaps. This extends ongoing eligible conversations; it is not a blanket historical broadcast, automatic reopening of human holds or a new pricing policy. The existing 1/4/20-hour cadence and recipient caps are unchanged.

## Diagnosed gaps

The ordinary customer and private panel resource contracts could send approved files, but the separate follow-up schema allowed only text. Its prompt prohibited every attachment and the completion gateway rejected all resources/designs. Changing only the wording would not grant a working capability.

Follow-up context also omitted actual media delivery and quoted message targets. Normal resource memory saw Mira/private sends but missed direct human uploads, used a per-session cutoff, and could label provider-failed files as already received. Multiple-message delivery was counted from the first delivered message. The scheduler required a text source, so a catalogue-with-caption message could not drive the next step. Media preparation errors before any send were classified as uncertain customer sends and could pause Mira.

## Implementation

- Optional follow-ups can select one approved catalogue or self-transfer video, or up to three relevant approved sample/design IDs. The server supplies all bytes, links and filenames. No model-provided URLs or file access are added.
- Silent new prospects normally receive the catalogue at the first eligible check-in. Specific style requests receive a relevant shortlist. Existing design selections/payment requests stay on their current path. Payment-assistance follow-ups have no discovery attachments.
- A PDF/video uses the conversational reply as its caption in a single WhatsApp message. Shortlists send approved images first and the one-question reply last. An upload failure cannot leave a preceding text claiming the attachment arrived.
- Shared asset history includes approved manual files, private sends, uncertain private attempts and public sends across conversations for the same customer/channel. Incoming customer attachments and files from other customers do not count as previous business sends. A private unsent draft does not count. Catalogue versions use the approved file identity/hash; a previous edition does not suppress a new edition.
- Delivered/read, accepted, uncertain, pending and failed states remain distinct. Accepted/uncertain/pending files are not automatically repeated. A known failed file may be offered again. Delivery/read is not evidence the customer browsed the PDF or watched a video.
- Context includes same-chat quoted targets, message delivery states, the source offer's nonfinancial selection fields, at most twelve relevant design candidates and a bounded media-history summary. The PDF and complete image library are not embedded in each prompt. No additional model inference is needed to select an attachment.
- Completion and dispatch recheck current approved availability, duplicate history, sending window, customer activity, ownership and the existing recipient budget. The entire attachment group counts as one discretionary follow-up. Only delivery of every required message counts as delivered; late receipts cannot revive a stale conversation episode.
- A known pre-send optional media failure is marked failed without taking over the chat. A genuinely uncertain provider send remains unreplayed. Failed attachments never become proof that the customer received samples.

## Operational access audit

Mira already has execution paths for standard quotes and accepted advance requests, owned-order lookup and permitted service changes, design generation, approved media and catalogue sends, and internal tasks. The private panel supports reviewed payment requests, order/receipt workflows, pickup add-ons and secure form sends. This release removes the separate optional-follow-up media gap and repairs context/delivery/scheduling parity; it does not replace those working executors with arbitrary database or shell access.

Outstanding integrations remain explicit: the system has no telephone dialler; an automatic callback cannot be claimed. Direct account QR receipt is still reconciled through existing verified evidence, not inferred from a screenshot alone. The public text-brief image worker still lacks the private panel's exact source-image transport. Bulk prices remain team-owned unless staff supplies an approved quote. Those are separate capabilities or business decisions, not reasons to block ordinary design discovery.

## Validation and rollout

Automated tests cover actual claim/completion/outbox flow on disposable PostgreSQL with synthetic WhatsApp transport: catalogue-caption delivery, relevant image shortlist, native transfer video, manual/private/other-chat deduplication, old editions, failed and inbound files, quoted context, partial delivery, next-step scheduling after a document-only send, stale customer/ownership state, feature disablement, upload failure and unknown transport outcomes. Model trials use the actual subscription worker without completing runs or contacting customers. Exact release verification and counts are recorded in SESSION-STATE.

The exact final backend image passed **285 regression tests** and **seven actual subscription-model no-send trials**: catalogue for a silent hello, no unrelated artwork for an unavailable samurai theme, two matching lion samples, no repeat catalogue, payment assistance without discovery media, continuation of a chosen design, and respecting a requested delay. The initial model trials caught a strict JSON-schema rejection for defaulted attachment fields before any inference; the final schema explicitly requires null/empty attachment fields while accepting older queued text-only results. Regression checks also caught and repaired own-run media incorrectly suppressing its final text and explicit founder fresh-chat resets retaining old asset context.

Enable `followups_v2_assets` for prospective optional attachment selection. Ordinary customer resource guidance uses the shared history regardless of this flag. Disabling the flag prevents prepared optional media from dispatching, without changing existing sends, orders, receipt evidence or the cadence. No database migration or frontend change is required. Read-only source/health checks follow deployment. Existing follow-up records retain selected resource/design IDs and message/provider evidence for conversion analysis; reply count alone is not a paid conversion.
