# Mira automatic handback: diagnosis and proposed architecture

4 October 2026. **Architecture only; not implemented or enabled.** The founder requested diagnosis and design before runtime changes. Founder selected **15-minute handback plus 2-minute unanswered-customer rescue**. This supersedes indefinite manual ownership as the desired operating policy, not as an already deployed capability.

## Outcome

Mira is the default handler for eligible CarbonCraft WhatsApp customer conversations. A direct human reply or explicit Take over grants temporary human control. Private coaching, reviewing Mira's work, opening the inbox and completing an internal task do not take over the customer conversation.

After human activity stops, responsibility returns to Mira. If the customer is waiting, the system must not require another incoming message to trigger recovery. Returning customers retain the conversation history, selected design, accepted terms, order state and outstanding team work.

## Measured diagnosis

Read-only repeatable database snapshot: **4 October 2026, 01:27:38 IST**. Scope: configured production CarbonCraft WhatsApp brand/channel, customer activity in the preceding 72 hours, excluding founder test number and configured excluded numbers. Counts describe this snapshot, not every historical inbox conversation.

| Observation | Count |
| --- | ---: |
| Recent conversations | 369 |
| Mira active | 167 |
| Human paused | 201 |
| Customer stopped | 1 |
| Human-paused, not closed, latest inbound with no later successfully submitted outbound, waiting at least 15 minutes | 37 |
| Those 37 within the application's current 23-hour sending deadline | 18 |
| Active conversation locks at snapshot | 0 |

The 37 are **triage candidates, not 37 lost leads or 37 messages that require a reply**. Reviewed the latest five messages, or fewer if unavailable, from all 37. Several were thank-yous, refusals, customer deferrals or another business's automated reply. Media-only messages were not interpreted in this audit. A job-related staff exchange also appeared, so “all chats” must retain deliberate exclusions for non-customer correspondence.

Concrete text evidence included a customer asking for a payment scanner and saying they were ready to send ₹2,000, with no later recorded accepted reply for about six hours; an unanswered production-location question after human handling for about 37 hours; and a returning customer's question about sending a card from Australia for about 49 hours. These demonstrate response gaps, not proven lost purchases. Calls or assistance outside the stored WhatsApp timeline cannot be ruled out.

No live messages, orders, settings or ownership records were changed. No inference was used for the audit. Relevant nine local source files were hash-matched to the running backend. Private scripts, scoped IDs, metadata and message excerpts remain under `output/customer-support-pilot/ownership-2026-10-04/`, excluded from Git. Excerpts are only partially redacted and remain confidential.

## Root causes in the deployed system

1. `customer_pilot.human_takeover()` cancels pending work and sets `owner=human`, `status=paused`, with no expiry or dedicated takeover timestamp/reason in the pilot session. Later `record_inbound()` records customer activity but returns before queuing a Mira response while ownership is human.
2. New enrollment treats a historical `last_agent_reply_at` or assignment as human ownership, even if the last actual human activity was long ago.
3. Reopening a resolved WhatsApp conversation sets it to waiting/manual attention. It does not independently restore Mira ownership.
4. Assignment, transfer, unassignment and several conversation status changes enter the same takeover function. In particular, unassigning can leave the pilot paused even while another UI flag says AI is enabled.
5. Model recovery failures, runtime unavailability, customer requests for a person, explicit staff pauses and ordinary direct replies can all produce a human-paused session. A blanket timer on that status would incorrectly treat different situations as equivalent.
6. Current Continue invalidates old work and resumes future messages. Reusing it alone would leave an already waiting inbound unanswered; the new handback needs a durable pending-turn path.
7. Sender attribution is insufficient to detect takeover: reviewed Mira replies are recorded with an approving agent and update `last_agent_reply_at` while deliberately preserving Mira ownership. Legacy automatic messages can also have sender type `agent`. Neither field alone proves a human is actively serving the chat.
8. The existing short conversation locks support human concurrency. The browser hook can keep a lock alive through a timer, and inspection found no consumer of that hook outside its definition. It is not evidence of actual foreground human work. Do not substitute an open browser, heartbeat, assigned agent or `is_active` account flag for availability.

This is primarily an ownership lifecycle and scheduling defect. Increasing the model's reasoning or adding a prompt telling it to resume cannot fix an inbound that never reaches it.

## Approved timing, proposed exact semantics

**15-minute human inactivity interval:** start on explicit takeover/direct manual send initiation; renew on successful manual replies and actual activity in the customer composer. Do not renew on incoming customer messages, background polling, delivery receipts, read receipts, private coaching, automation or merely opening a tab. Otherwise a customer repeatedly asking for help could keep extending an absent agent's ownership.

**2-minute rescue:** when a genuine customer turn remains unhandled during temporary human control, schedule a check two minutes after the first unanswered message or last genuine human work on that waiting turn, whichever is later. Additional customer messages join the same burst without pushing the deadline indefinitely. If no human is actively working, return control to Mira and evaluate the whole unanswered turn. A natural closing can complete silently through the existing semantic turn-completion mechanism.

The two-minute value is the **rescue admission deadline**, not a guaranteed delivered reply by exactly 120 seconds. Scheduler, inference and provider latency are measured separately. For a customer returning after the 15-minute interval, the inbound handler admits Mira immediately through the ordinary short burst debounce; it does not wait another two or fifteen minutes.

If no customer turn needs attention when the interval expires, update handling state only. Do not send a greeting, filler or unsolicited follow-up just because control changed. Existing follow-up policy remains separate.

Active manual composition briefly postpones the rescue. The dashboard needs a bounded, authenticated foreground-activity signal from actual interaction, carrying only time/conversation identity, never keystrokes or draft contents. Stop signals when hidden, unfocused or idle. Use a short expiry (proposed 30 seconds) and a new signal only after recent genuine work; a timer must not renew it forever. Longer research/calls use explicit Keep with human / timed hold with visible reason rather than pretending the agent is typing.

## One control model

Separate **handling policy**, **current sender**, **team responsibility** and **operational blocks**:

| Handling policy | Customer-facing behaviour |
| --- | --- |
| Automatic | Mira handles eligible inbound; existing quota fallback may be the actual sender when available |
| Temporary human | Human handles now; 15-minute inactivity handback and 2-minute waiting-turn rescue apply |
| Human only | Deliberate hold, explicit request for a person or non-customer correspondence; no silent expiry unless a time was selected |

Customer opt-out, globally disabled automation, unresolved provider send outcome and unavailable runtime are separately recorded conditions. A timer cannot erase them. An open quote, design, callback or operations task is not itself a whole-chat hold: Mira can answer known questions while the specific decision stays with the team. If the customer expressly wants a person, retain that request and alert the team rather than imply that a human has joined.

Preserve the accountable teammate separately from the active sender. Proposed UI: **“Mira handling · Team owner: Sayali”**. Existing assignment-based permission checks still protect staff editing; assignment alone must no longer suppress an eligible Mira reply or quota fallback. Releasing an assignment is not a human takeover. A direct manual send always claims temporary control before its provider effect.

Persist control mode, reason, actor, actual human activity time, expiry, first pending customer message, next check time and a control version with the existing conversation/session. Add a transition audit record containing old/new state, reason and source message/actor. Do not infer expiry from `updated_at`; inbound messages and unrelated operations update that timestamp. Use the existing conversation → session → job lock order and increment the existing revision where pending work becomes obsolete.

All entry points call one ownership service: inbound admission, direct manual text/media/template sends, assignment/transfer/unassignment, resolve/reopen, private Pause/Continue, inference failure handling, quota fallback, follow-up checks, worker claiming and final dispatch. The inbox indicator reads the same effective state. Avoid a new timer that fixes the webhook but leaves fallback or sending code applying historical assignment rules.

## Durable mechanism

```mermaid
flowchart TD
    A[New customer message or due waiting-turn check] --> B[Lock conversation and refresh control state]
    B --> C{Human-only hold or operational block?}
    C -->|Yes| D[Keep reason visible and route team attention]
    C -->|No| E{Temporary human control?}
    E -->|No| H[Admit current unanswered turn to Mira]
    E -->|Yes| F{Idle interval or waiting rescue due?}
    F -->|No| G[Persist next check]
    F -->|Yes| I{Human actively composing or sending?}
    I -->|Yes| G
    I -->|No| J[Record handback and invalidate obsolete unsent work]
    J --> H
    H --> K[Load same-chat history and fresh business facts]
    K --> L[Normal Mira reply, action or deliberate silence]
    L --> M[Recheck control and version immediately before dispatch]
```

**Inbound transaction:** persist and deduplicate the real inbound, keep provider event time, identify the current unanswered burst, compute control, and record a durable due job or Mira run in the same transaction. Preserve the previous inbound time before updating it. Late or duplicate webhooks must not resurrect old turns or overwrite current ownership.

**Timer worker:** poll indexed due records every 15–30 seconds, with bounded batches and existing work priority. It also handles a customer who replied before expiry and then stopped. Restart recovery uses the durable due time, not an in-memory sleep or an open dashboard. Each check locks and rereads the conversation before deciding; notification events are emitted after commit.

**Exactly one current turn:** maintain one active pending-turn obligation per conversation/control version. The handback must account for every unanswered message since the last genuine response/recorded completion. If an existing run for that source message was cancelled by takeover, reuse it only after proving there were no attempted effects, or use a distinct durable handback obligation referencing it; the current unique `PilotRun.message_id` must not be bypassed by inventing an inbound. Never blindly replay cancelled payment, order, media or receipt effects.

**Dispatch:** reuse the current durable outbox, business idempotency and final ownership/revision checks. A human taking over while Mira thinks invalidates unattempted work. A send already accepted by the provider cannot be undone; record it truthfully and let subsequent manual work see it. Unknown provider outcomes require reconciliation before retry, not a fresh send under a different job ID. Manual send in progress also needs a durable reservation, so a slow human upload cannot race an automatic rescue.

**Conversation continuity:** load the latest human messages, private guidance, reply references/media, relevant older commitments and current order/payment/fulfilment state. The last Mira summary may predate the human exchange. Retain task-specific restrictions and accepted prices without treating every historical human claim as new global policy. Supply a compact trusted handback marker. Skip onboarding video, repeated introduction and the 180-second first-greeting delay for resumed/previously served chats.

**Failures and fallback:** clean inference-only failures can become eligible again after actual runtime recovery under bounded retry rules. Authentication issues and uncertain sends must be distinguished from a teammate being idle. The quota fallback continues under its existing commercial eligibility restrictions; it cannot take paid-order support merely because Mira ran out of capacity. Blocked cases create one visible team obligation, with overdue reminders and reasons, rather than an invisible permanent pause or customer-facing “reply got stuck” text.

## Staff experience

- Inbox/header show Mira handling, Human handling with remaining time, or Human only with reason. The accountable teammate remains visible separately.
- A waiting rescue shows “Mira will pick this up if no one replies” with the deadline; once claimed, show Mira preparing a reply to avoid competing sends.
- Take over is immediate and temporary by default. Continue is immediate and keeps its current one-click behaviour.
- Keep with human is an intentional exception with a visible reason or selected duration. Expiry applies only to timed holds; customer-requested human-only handling is not silently discarded.
- The private panel continues to coach Mira without changing the handler. Approved customer sends/actions retain their existing review, with stale work explained in ordinary language.
- Team alerts remain open for actual work, independently of who is answering. Do not resolve a bulk quote, payment review or production task just because Mira resumed.
- Add a “Waiting with team” view ordered by oldest unanswered turn, distinguishing pending support, human-only holds, missing runtime and delivery review. Acknowledgements are not falsely scored as missed responses after semantic completion.

## Efficiency and measurement

Ownership decisions and due checks are database rules, not model calls. No extra LLM observer/classifier on every message, no replay of all historic chats, and no inference on idle conversations without pending work. Reuse bounded conversation retrieval, current business lookups and the existing ordinary reply generation. Group bursts into one turn and cancel obsolete inference before it incurs more work when possible.

Measure time to first useful reply for returning customers, rescued turns, quiet completions, human interruptions while drafting, hold reasons, provider failures, duplicate sends and incremental model usage. Conversion requires a verified payment and proper attribution; resumed ownership alone is not a conversion. Target prompt replies, but report median and tail latency rather than promise universal one-minute delivery.

## Implementation and rollout sequence

1. Preserve a fresh source checkpoint and exact current production images before implementation. Current inspected source is `ee2e260`; unrelated printer/courier/compose work remains excluded.
2. Add explicit control metadata, pending-turn obligations and transition evidence. Centralize ownership decisions, including historical enrollment and reopen behaviour. Wire real manual activity and durable manual-send reservation.
3. Add the due worker, immediate returning-inbound path and current-turn recovery with existing outbox constraints. Update the dashboard indicator and explicit hold control.
4. Replay representative synthetic cases and evaluate prospective decisions in read-only shadow mode. Compare proposed handbacks with genuine human activity and reasons; no shadow customer sends or inference necessary for timing decisions.
5. Enable future eligible inbound/due turns in the intended channel and observe response/concurrency measures. Migrate legacy human pauses by evidence and reason; do not bulk clear all human/stopped states. Unknown old holds go to a bounded staff review queue. Old waiting messages outside the sending deadline are not a broadcast target; a fresh genuine inbound can re-enter the normal path.
6. Roll back the automatic-handback feature flag first if contention or unexpected resumes appear. Retain audit evidence, messages, orders, receipts and pending obligations. Disable handback and drain work before restoring earlier application images that do not understand the new control fields; do not revert the database over real activity.

Acceptance covers: returns after 15 minutes or two days; a waiting message sent before expiry; multiple customer bursts; “yes” to payment vs closing thanks; real human typing vs stale/background tab; takeover during inference/media upload; successful/failed/unknown manual sends; simultaneous workers and server restart; duplicated/delayed webhook; reopening; historical assignment; private reviewed sends mistaken for direct human replies; bulk/callback tasks without whole-chat hold; explicit person-only requests; opt-out; runtime recovery/quota fallback; existing order/payment; new message arriving during reviewed action; and expiry near the sending-window boundary.

## Decisions and limits

Founder approved the **15-minute + 2-minute** timing choice in this task. The detailed implementation above is a proposal for the requested architecture, including the activity signal, explicit hold UI and migration behaviour. No production control change, retrospective lead recovery or outbound message is part of this audit. The next phase is implementing and validating this lifecycle, not changing the model or weakening payment correctness.
