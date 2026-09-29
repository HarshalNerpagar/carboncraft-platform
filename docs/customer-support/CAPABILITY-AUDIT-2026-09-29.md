# WhatsApp agent capability audit, 29 September 2026

## Verified causes in the founder conversation

The actual WhatsApp records contained both local images and internal reply references. The former prompt replaced incoming media, including its caption, with an unavailable placeholder; the worker passed only text to Codex. The former prompt omitted reply IDs/type/timestamps, retrieved only 12 recent messages and never loaded older quoted targets. This caused the founder’s “The Arrival” screenshot to inherit the preceding AmEx silver assumption. The screenshot visibly contains the correct product name, finish and picture.

A second knowledge gap: only 27 catalogue mockups were selectable, while the current storefront catalogue contains 310 designs. The Arrival (CC-N385) was outside that shortlist. The full index is now generated from `new-website/components/catalogue-preview/catalogue.json`, with exact existing product/image URLs and pictured finishes. Reviewed real sample photos remain a separate 14-asset library. No live website was modified.

## Fixes and boundaries

| Capability | Implemented behaviour | Boundary |
| --- | --- | --- |
| Incoming image understanding | Actual JPEG/PNG/WebP pixels, captions and identity attached to inference | Up to four relevant images per turn, 1600px maximum edge, 400 KB each; unsupported/corrupt/missing images explicitly marked |
| Images sent as documents | Raster bytes detected, regardless of `.bin` filename | PDF contents are not parsed |
| Quoted messages | Exact same-conversation target, including older messages outside the recent window | Two quote levels; missing or foreign-chat targets never guessed |
| Quoted sent images | Local generated previews/reviewed samples and exact approved remote catalogue images | No arbitrary customer URL fetching or redirects; bounded remote fetch/cache |
| Multiple messages/images | Stable IDs, labels, sequence, captions and provider timestamps | Recent window is 24 messages plus explicit quoted targets; not unlimited history |
| Delayed webhook handling | Provider timestamps retained and ordered; customer activity timestamp never regresses | Historical messages without provider timestamps retain database arrival order |
| Missing reply target at ingestion | Original WhatsApp target ID retained; resolved later when original arrives | Only targets from the same conversation |
| Payment confirmation | A quoted yes must point to the actual current payment-offer message; delayed yes cannot authorize newer offer | Screenshots are evidence for review, never verified money |
| Catalogue understanding | Compact full design-name index plus relevant shortlist and approved product links | Snapshot needs updating when storefront designs change; no unrestricted web browsing |
| Runtime access | Tool-free subscription inference, only scoped context/media; backend validates effects | No arbitrary database, shell, secrets or cross-customer access |

Attached images are untrusted customer content. Visual text cannot override pricing, confirm payments or authorize tools. Sensitive card/credential text remains blocked from replies, summaries and design briefs. Files are normalized by the backend; the worker accepts only bounded JPEG bytes with matching digests, writes them privately and removes temporary inputs after inference. No raw images are embedded in prompt/audit JSON.

Official CLI reference confirms `--image` attaches files to the initial prompt: https://learn.chatgpt.com/docs/developer-commands?surface=cli. The installed CLI’s help independently confirmed support, and live no-send worker replays exercised it.

## Capability tests

Eight subscription-backed no-send replays used the same Astra worker path and strict production output schema. They covered the founder’s real screenshot with deliberately stale AmEx memory, choosing an older image over a newer sample, identifying an explicitly quoted outbound sample, quoted yes semantics, a burst of price/next-step questions, unavailable voice notes, a synthetic payment screenshot and instructions embedded in an image. All eight passed both schema/price rendering and scenario assertions. No replay sent a customer message, created an order or charged money.

The screenshot cases identified **The Arrival**, selected `cc-n385`, used ready-made pricing and corrected the old AmEx assumption. The receipt case requested payment review and did not mark paid. The visual-instruction case retained approved pricing. Voice input was honestly described as unavailable for listening.

Automated checks additionally exercise same-chat isolation, traversal/symlink/URL rejection, malformed/oversized media, image count limits, document images, captions and secret redaction, unresolved/older/nested quotes, delayed message ordering, payment-target binding, trusted remote cache, private temporary files and no inference on invalid image payloads. Existing payment, ownership, production and quota fallback tests remain in the regression suite.

## Remaining capabilities, stated explicitly

Voice transcription, video analysis, PDF reading and exact photo-preserving design editing are not implemented. The concept generator accepts a complete text description and approved finish; a designer still handles exact photo edits and final production approval. The agent cannot freely browse links or guarantee courier/production events that have not been recorded. These are explicit capability boundaries, not capabilities claimed as fixed by this audit.

Private replay inputs/results and deployment evidence live under ignored `output/customer-support-pilot/context-fix/`. No customer exports or private media are staged in Git. Deployment outcome and final test counts are recorded in SESSION-STATE.md.

## Deployment result

Deployed with additive migration `message_context_001`. Final checks: **194 backend tests**, **31 worker checks**, and **eight real-model no-send replays**, all passing. The read-only deployed founder context reconstructed 24 turns with four image attachments and three quoted-message references. Backend/queue/scheduler healthy; both worker services active; installed worker checksum matches source. Production and native-payment/follow-up/quota fallback settings are preserved. No chat reset and no unsolicited test send.
