# Relevant samples and proactive concepts — 8 October 2026

Deployed and verified **02:33:25 IST**, implementation `689370f`. Founder approved the proposed visual sales flow: show a relevant existing sample when a customer expresses a card/design preference and prepare a useful personalised concept from a clear custom idea. This extends ordinary eligible conversations; it is not a historical broadcast or a change in commercial prices.

## Diagnosis

Actual production had sample sending, reference-aware generation and approved media follow-ups enabled. The registered library contained 332 assets, including 19 labelled real sample photos. However, a narrow English keyword gate returned no candidates for “Mujhe sher wala card chahiye” and other meaningful requests. The model received no design-name index when that gate returned an empty shortlist. Existing public instructions generally required an explicitly requested preview rather than recognising a clear custom idea as the reason to prepare one.

Batman/company-logo subjects are not present as exact approved library entries. The repair must not create fictitious stock or send arbitrary matching-colour samples. Those requests are a custom concept or a focused source-image question, depending on what the customer has provided.

## Implemented flow

- Search the current customer burst and actual quoted targets against approved names, categories, descriptions, variants and finishes. Hindi/Hinglish subject/finish aliases and conservative longer-word spelling correction replace the old activation gate. Weighted word matching avoids false lion matches inside “Millionaires”.
- Return at most 16 candidates, with short descriptions, actual finish/asset kind and retrieval provenance. Original front/back samples are preferred within the matching subject/variant. Unknown subjects do not turn into unrelated cards just because their requested colour matches. Attached/quoted images retain a bounded browse reference for identification.
- Mira selects an exact relevant image, honestly labelled alternatives, or a custom concept. Retrieval is evidence, not an automatic send trigger. Real product photos remain distinct from catalogue mockups and generated concepts.
- A clear custom theme/name or usable portrait/logo brief can commission a concept without another permission question or requiring the word “preview”. A vague idea gets one useful question or visual inspiration. Missing personal logo/photo sources are requested once. Existing exact source-message binding, approved finish masters, visual review, correction retry and durable delivery remain the executors.
- Asset delivery history and current preview state prevent needless repetitions. Existing design/payment choices, requested timing and text-only preferences guide the conversation. Routine design work is not a team-review or booking prerequisite. A customer already requesting an agreed advance proceeds through checkout rather than restarting browsing.
- Private asset lookup and optional relevant-image follow-ups share the improved retrieval. Private review/send controls remain in place. Optional silent-lead follow-ups still cannot launch generation or financial actions.

No extra retrieval model call, embeddings service, schema migration, new timer or frequency change was introduced. A representative ten-query check averaged approximately 63 ms per lookup. This is a local lookup observation, not an end-to-end reply latency guarantee.

## Prompt envelope repair

Testing found the current production private policy already exceeded the worker's 60,000-byte bound (60,971 bytes), before this feature. The candidate retained the private workflow's own reviewed payment instructions and removed duplicated, incompatible public `PAYMENT`/`PAYMENT STYLE` commands from the private base. The proactive public visual section is also excluded from that reviewed private contract. Candidate public instructions measured 54,545 bytes; private instructions measured 58,064 bytes. The bound itself was not increased.

## Validation

**257 backend checks passed** on the immutable candidate with isolated PostgreSQL and mocked customer/provider effects. Coverage includes English/Hindi/Hinglish lookup, spelling, real AMEX variant preference, false matches, missing subjects, payment versus design context, quoted images, actual reference-byte transport, generation recovery, private previews, follow-ups, private collaboration and accepted payments. Existing four Pydantic deprecation warnings remain.

**11 actual subscription-model scenarios passed** schema and behavior validation: original AMEX Gold, lion/sher samples, proactive Batman/Rohan concept, vague custom inspiration, text-only process help, source-bound blue company-logo/UV concept, quiet active-preview acknowledgement, requested payment without browsing, customer deferral, private original Gold sample and relevant lion follow-up. Six scenarios were rechecked with the production conditional name-index shape; final validation uses those results. Trials made no customer/provider effects and did not generate new raster images. The existing image executor is covered by lifecycle/reference tests and its prior real-image verification; conversion uplift is not yet measured.

Before and after cutover, read-only enum/schema, durable checkout/journey, forward pickup and durable WhatsApp inbox contracts passed against the actual immutable image. Both active-work checks found zero running/sending work. All four intended hashes match across the three healthy services; conversation, design and engineering host services are active. A final live lookup/config check confirms the actual new module and enabled sample/preview capabilities.

## Release and rollback

Checkpoint `ed3e883`, tag `codex/before-visual-sales-20261008`. Release `carboncraft-visual-sales:20261008`, image `sha256:3f39c91cf39566f89f48f4ffa3b1cecf22314a32a763094fd634e54ec2d8382c`. It is a scoped four-file overlay on the actual inbound-media image `sha256:b677227160d495c762eb357daccef3be0d315814f9a82b6f04bb77ef1b17441e`, preserving its checkout, pickup and ingress code. API, queue and scheduler were recreated under `/run/carboncraft-mira-release.lock` with current runtime environments preserved. No container-only patch, website/dashboard image or host-worker code change.

Rollback uses `carboncraft-before-visual-sales:20261008` and the saved exact compose rollback file. Preserve all customer, preview, outbox, payment and attribution history. Private build/test/model/deployment evidence is under ignored `output/customer-support-pilot/visual-sales-2026-10-08/`; actual subscription trial work is service-owned under `/var/lib/carboncraft-pilot/visual-sales-2026-10-08*`. Unrelated Caddy/site/research edits were excluded. No old conversation was reopened or messaged for this release.

Use existing asset/preview send records, customer choices and verified order/advance outcomes in the next learning review. More replies or delivered previews alone do not establish additional paying customers.
