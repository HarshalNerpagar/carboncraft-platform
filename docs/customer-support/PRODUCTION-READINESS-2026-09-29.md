# Production audit and subscription capacity

Read-only audit on 29 September 2026 before the wider rollout. The findings below describe the founder-pilot baseline; the production changes and final deployment outcome must be read alongside the latest session state.

## Required cutover changes

- Bind every outgoing destination to the locked conversation's customer and verified CarbonCraft India channel. The founder baseline used a single configured recipient in both admission and dispatch; widening admission alone would send other customers' replies to the founder.
- Preserve existing human ownership when enrolling a conversation, including assignment and legacy takeover/suppression. Incoming messages must not silently reclaim chats where staff are working. Existing pilot sessions continue to use explicit ownership controls.
- Keep one flow responsible for each conversation. Pilot enrollment retires pending qualification messages for that conversation, and the webhook skips the legacy router when pilot-owned. Disabling the pilot must not unexpectedly restart an old sales flow in already enrolled conversations.
- Production receipts must create/update the ordinary dashboard order exactly once and provide the existing scoped card-details link after verified advance collection. The founder baseline intentionally held fulfilment and requested the address in chat; that is not a complete production handoff.
- Staff need conspicuous ownership, pending questions, task outcomes, payment/order state, subscription health, and oldest queued-reply age. A quota pause must be visible so staff can take over.
- Follow-ups must use the actual customer window, stop after opt-out/payment/staff takeover/newer reply, and avoid old queued promises. Outside the permitted window, use an approved template and applicable contact eligibility. Do not translate a high-intent label into permission for unlimited messages.

## Controls verified in source

Conversation locks serialize inbound, takeover and dispatch. Every send rechecks current scope, owner, revision, conversation status and the conservative 23-hour service window. A provider attempt is recorded before HTTP; ambiguous delivery pauses for human review rather than automatically resending. Duplicate inbound message IDs cannot create a second run. A newer inbound cancels stale queued work; six-second grouping accommodates message bursts.

The model has no WhatsApp credentials or direct send tools. It proposes a strict schema; the backend owns pricing, trusted URLs/assets, payment confirmation, staff tasks and effects. The subscription child runs with a dedicated home, no API key, no paid fallback, no browsing or shell. Incoming photos and voice are not automatically interpreted and require staff review. Text-described generated previews remain concepts requiring designer approval.

The media path may hold the conversation lock through an upload (30-second bound) and message request (20 seconds). This prevents a takeover/send race but can delay a staff action by that bounded interval. Explicit provider rejection is conservatively treated as uncertain rather than retried; staff must resolve affected chats.

## Worker improvements prepared

Two chat inference threads replace the single worker, each with its own HTTP opener and ephemeral model workspace. Backend lease/revision checks remain authoritative. The separate image worker remains single-flight. This reduces burst waiting without allowing unlimited account requests.

All workers share a private file-locked circuit state. Exhausted account windows pause new claims until the reported reset. Usage/authentication failures impose a five-minute cooldown; a known later exhausted-window reset takes precedence. Bridge failures impose a 30-second cooldown. Already claimed work may finish. The worker itself stops claiming queued work; the production backend turns affected queued questions into staff tasks and preserves human ownership instead of waiting silently for a distant reset. There is no automatic paid-model fallback or resend of ambiguous effects.

The chat service reads official App Server account limits at startup and every five minutes. It reports sanitized health to the private backend every 30 seconds. Only plan category, usage percentages, window lengths and reset times are retained. No account identifiers, tokens, credit balances or customer text are sent through health reporting. Install `runtime_health.py` alongside both workers when deploying this change.

Verification: 29 offline worker/design/circuit tests passed. The actual new read-only quota helper also returned the live account's sanitized windows successfully. No customer message, model generation, credit purchase or reset was initiated by that helper. Deployment remains the root rollout's responsibility.

## Measured usage and capacity limits

At the audit snapshot, the live database contained ten Astra replies with token metrics: **148,675 input tokens**, including **7,552 cached input**, and **2,287 output tokens**. Mean per reply was approximately **14,868 input + 229 output**. Inference median was **8.806 seconds**, 95th percentile **15.762 seconds**. These are founder test replies with a small sample, not established production performance. Cached input is part of input, not an additional quantity to add.

The actual India channel received **422 customer messages across 83 conversations in the previous 24 hours**. That includes existing workflows and the founder; it is neither 83 new leads nor 422 necessary model calls. Burst grouping should reduce calls, while follow-ups and custom previews add work.

Illustrative planning assumption only: 50–100 conversations with 5–10 generated replies each implies **250–1,000 text replies/day**, roughly **3.7–14.9 million input** and **57,000–229,000 output tokens/day** at the observed average. Actual histories, images, reasoning and caching will change this. These numbers do not translate directly into a subscription quota or promise daily capacity.

Read-only `account/rateLimits/read` returned plan category **pro**, a **10,080-minute weekly window at 76% used**, and reset **3 October 2026, 17:08:27 UTC / 22:38:27 IST**. No second window was returned. The account endpoint does not distinguish Pro 5x from Pro 20x; the founder subsequently confirmed the Pro 20x tier. Therefore 24% of that measured weekly allowance remained at the snapshot, shared with other account usage; it was not a fresh daily budget.

The official pricing page describes approximate Astra local-message ranges per five hours: Pro 5x 25–225 and Pro 20x 100–900, with variable consumption and possible weekly limits. It also explains that image generation consumes allowance faster. These are not fixed guarantees for this deployment. Use the account's actual reported windows and observed traffic to size service, rather than assigning a fictitious token quota. [Official usage guidance](https://learn.chatgpt.com/docs/pricing). The read-only introspection contract is documented in [Codex App Server](https://learn.chatgpt.com/docs/app-server).

## Remaining operational limits

Production software capacity and subscription allowance are separate. Two workers help simultaneous conversations but do not increase included usage. Any exhausted-quota queue needs human coverage. Voice/photo interpretation, automatic courier booking, guaranteed workshop progress, compensation authority, and outbound template campaigns must not be implied by the chat rollout unless their own integrations and approvals exist.

## Founder-requested automatic quota fallback

The founder confirmed Pro 20x and requested automatic return to the existing WhatsApp flow when subscription usage is exhausted. `quota_fallback_enabled=true` enables this production-only path. Authentication failures do not trigger it.

Safe AI-owned sales sessions change to owner `legacy`, status `fallback`. The latest genuinely unanswered customer message is fed into the existing flow using its original message ID and timestamp. Durable event deduplication prevents repeat fallback replies. No synthetic customer messages are created, and the service window is not extended. New inbound continues through the existing flow while quota is unavailable.

Staff ownership, STOP, existing payment/order state, pending design commitments and uncertain message attempts prevent a blind restart of the sales journey. An unanswered critical case becomes a staff task. Quiet paid/design conversations are preserved without generating repeated alerts. The old flow is permitted to dispatch on the cutover channel only when the pilot session explicitly declares legacy fallback ownership; old queued greetings cannot race active AI replies. Historical founder-test exclusions do not block an explicitly scoped fallback, but actual human ownership and opt-out still do.

Automatic AI recovery requires a fresh ready heartbeat and happens only on the next genuine inbound. Legacy pending messages are retired under the same conversation lock before AI ownership resumes. Passing a predicted quota-reset timestamp alone does not establish recovery: the shared worker circuit requires a fresh account read with an actual available usage window. Staff takeover remains available throughout.

Validation: 12 dedicated PostgreSQL fallback checks passed with fake providers, including a full existing-flow reducer/dispatch, exactly-once replay, new inbound routing, fresh/stale/expired recovery signals, authentication failure, pending/verified/existing-order vetoes, STOP/human ownership, uncertain sends, and suppression of old-flow messages without declared fallback ownership. The 29 worker checks also passed after confirmed-recovery hardening. No deployment or customer send was performed by these checks.
