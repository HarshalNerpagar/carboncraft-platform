# Mira follow-up architecture

2 October 2026. **Research and implementation design, not a deployed change.** Founder requested analysis of quiet leads, human recovery and the current mechanism before implementation. Three parallel investigations covered production evidence, source/runtime behavior and official Meta rules. The source baseline is `7d132b7`; unrelated working-tree changes remain untouched.

## Decision and scope

Build one contextual follow-up mechanism around Mira's existing conversation ownership and outbound ledger. A person who only says “hi” has **unknown intent**, not proven disinterest. Offer an easy next step, then use their answer to guide the conversation. Sending more messages is not itself the success metric.

Founder explicitly selected **any time while the WhatsApp window is open** for discretionary India sales follow-ups. This supersedes the existing 09:00–20:00 IST restriction for the proposed version. It does not override a customer's requested timing, refusal, human ownership or an expired window. Incoming customer replies continue normally.

Keep the current guide-first, delayed-greeting experience. Do not send the video or greeting again as a follow-up. No new discounts, commercial terms, model change, paid API or broad historical campaign is required.

## What the current system does

- Follow-ups are enabled. Eligibility requires `warm`/`hot` heat and `buying`/`browsing` intent; unknown/cold opening enquiries are excluded. The guide itself is not a scheduling source. A completed greeting therefore does not reliably produce a plan for a quiet new lead.
- The existing timing is two hours for hot leads and six for warm leads, with a 23-hour cutoff and quiet hours. There is one follow-up per source response, but no durable overall rolling cap.
- At the audit snapshot, 257 recorded plans comprised 26 provider-accepted sends, 225 cancellations and six scheduled plans. A cancellation is not necessarily a failure: a newer reply or human takeover often makes a plan obsolete.
- A legacy five-minute catalogue sender is still enabled. New Mira enrolments suppress its creation, but previously reserved jobs lack the complete current ownership/STOP/payment gate. Widening outreach must first address that shared-sender gap.
- Successful reply delivery and follow-up scheduling commit separately. A crash between them can lose the plan. Queue selection can also let outstanding queued work crowd out due plans.
- Follow-up inference currently uses the normal sales context. Twenty-six measured attempts consumed **503,170 input tokens**, averaging **19,353 input and 178 output tokens per attempt**. These are token measurements, not a percentage of the weekly subscription allowance.
- An empty follow-up is invalid under the current contract. The model cannot deliberately skip an unhelpful nudge. Repeated inference failure then follows inbound-reply recovery and can pause the whole conversation even though no customer is awaiting a response.

The existing strengths should remain: durable outbox, conversation locking, revision checks, scoped customer identity, verified-payment suppression, human takeover, real message anchors, and no automatic resend after ambiguous provider acceptance.

## Evidence and commercial interpretation

The reproducible private snapshot and final quantitative results are described in the audit section below. Raw chats, customer IDs and review annotations stay in ignored `output/customer-support-pilot/cold-leads-2026-10-02/`, not in Git.

Qualitative review found the following patterns:

| Observed pattern | Implication for Mira |
|---|---|
| A greeting-only customer resumed after a human nudge and requested design photos, then price and shipping information | Give silent enquiries a route into a concrete conversation; do not discard them as low quality |
| Another customer resumed with “I cannot decide which design”; the human response was to choose and report back | Offer actual assistance narrowing the choice, rather than return the same decision to the customer |
| Recovered chats asked for AMEX Black, a missing Luffy design, or a particular gold finish | Retrieve exact variants and relevant samples after they state their preference |
| Customers raised card safety after selecting a design | Trust can be the real blocker; use approved evidence and service options, not an automatic discount |
| Some returned only “ok”, a business away message, or “I will update you” | Do not count every inbound as revived buying intent; respect deferral and avoid bot-to-bot follow-up loops |
| Some apparently silent cases had already asked about price, ATM use, location or custom artwork | These are answered-question or unresolved-support cases, not greeting-only leads; classification needs the actual conversation |

Do not copy unsupported promises from human transcripts into Mira's knowledge. Historical statements about absolute safety, patented technology or universally positive feedback are not newly approved facts.

## Proposed cadence

Timing below is a testable starting policy, not a proven conversion optimum. Heat remains a separate staff assessment; **purpose and current need** determine outreach.

| Situation | First check-in | Possible next step |
|---|---|---|
| Only greeting/general prefilled enquiry; useful introduction delivered, no further customer response | About **2 hours after the greeting** | At most one distinct useful check-in around **20 hours after the latest customer message**, only if the first was delivered, at least eight hours have passed since it, and the customer remains eligible |
| Specific design/process/price discussion went quiet after we answered | Initially retain **2 hours for hot / 6 hours for warm**, pending measurement | Follow the actual unresolved choice; the later optional step shares the same cap |
| Existing payment request delivered, unpaid and no payment claim | One help-oriented check-in, initially around **2 hours** | Refer to the existing request; no new charge or duplicate payment request; no automatic second checkout nudge in the first release |
| Customer explicitly asks for a reminder at a time | Use that time if messaging is permitted | Separate requested-reminder purpose; no general sales sequence alongside it |
| Customer says “I'll send it tomorrow”, “let me think” or “I will update you” | Wait; this is not automatically a request for a reminder | A new inbound restarts ordinary conversation, but does not erase frequency history |
| Paid order, claimed payment, complaint, open obligation or pending designer/compatibility answer | No acquisition nudge | Route the relevant service/internal work |

Initial ceiling: **two unanswered discretionary check-ins per enquiry episode and no more than two discretionary check-ins per recipient in seven rolling days**. A business response, greeting reset, model retry or bare acknowledgement must not reset that counter. Explicitly requested reminders and necessary order-service messages are classified separately, with their own purpose and deduplication; they cannot be used to relabel promotional nudges around the cap.

The second check-in is optional. The model must be allowed to skip it when it adds no new help. A pure unknown lead can receive a different easy starting point, but never another generic “How can I help?”, “Are you interested?” or a countdown to our messaging cutoff. Treat two messages as a ceiling, not a target.

Keep the existing **23-hour operational cutoff** in the first release, leaving a one-hour safety margin inside Meta's 24-hour rule. Do not squeeze delayed work into the final minute or accelerate an overdue second step. Expire it instead. Founder has allowed any time of day, so there is no overnight shift for this policy; customer-requested deferral still wins.

Compute the second due time as the later of last customer inbound +20 hours and first check-in acceptance +8 hours; it must still fall before last inbound +23 hours. Require delivered/read evidence by dispatch. Delayed delivery does not move the customer's messaging deadline.

### Message design

Mira composes from context; these are tone examples, not fixed answers:

- Unknown enquiry: “Would you like help with metal card designs or how the transfer works? 🙂”
- Hinglish enquiry: “Aapko metal card ke designs dekhne hain ya pehle process samajhna hai? 🙂”
- Stated choice difficulty: “I can help narrow it down. Do you prefer a simple look or a design with artwork?”
- Existing unpaid request: “Were you able to open the payment request, or did you run into a problem?”

Use one easy response or a short useful explanation. Match known language/script; do not infer gender. Keep professional wording, short lines and restrained emojis. Use exact known preferences, not a generic catalogue dump. Do not claim they watched the video, imply false scarcity, re-introduce Mira, or offer an unrequested discount. When the customer responds with clear payment intent, the normal accepted-quote payment path takes over without another redundant consent loop.

## WhatsApp permission and ad attribution

The 24-hour customer-service window is measured from the **latest customer-originated message**. Business messages, read receipts and timers do not restart it. Outside it, approved templates are required. [WhatsApp Business Messaging Policy](https://whatsappbusiness.com/policy/).

The ad-related free-entry-point window concerns pricing and must be stored separately. On 2 October, Meta's current developer **HTML**, dated 30 September, describes up to seven days; its Markdown representation and public landing page still describe 72 hours. This source discrepancy does not change the 24-hour free-form rule. Do not use an “Ads” label, a copied `[ad:...]` token or either pricing duration to authorize more free-form messages. The earlier project finding of up to seven days remains reproducible. [Meta pricing reference](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing?locale=en_US).

First release: contextual continuation of a customer's current enquiry inside the service window only. No automatic conversion of an expired job to a marketing template. Future outside-window re-engagement needs stored consent, an approved template of the correct category, current eligibility and a separately visible campaign. Template acceptance/holding is not delivery. Provider marketing-limit or quality rejection suppresses further attempts according to that error; it must not trigger an alternate free-form send. [Opt-in](https://developers.facebook.com/documentation/business-messaging/whatsapp/getting-opt-in?locale=en_US), [marketing limits](https://developers.facebook.com/documentation/business-messaging/whatsapp/templates/marketing-templates/per-user-limits?locale=en_US), [template pacing](https://developers.facebook.com/documentation/business-messaging/whatsapp/templates/template-pacing?locale=en_US).

## Mechanism

```mermaid
flowchart TD
    A[Customer enquiry and Mira response] --> B[Record enquiry purpose and evidence]
    B --> C{Eligible for useful follow-up?}
    C -->|No| D[Record reason and wait]
    C -->|Yes| E[Durable plan with due time and expiry]
    E --> F[At due time recheck live conversation]
    F -->|Reply, payment, takeover, defer or expiry| D
    F -->|Still eligible| G[Mira drafts one short message or skips]
    G -->|Skip| D
    G -->|Send| H[Recheck and reserve existing outbox]
    H --> I[Send once and track delivery]
    I --> J{Customer responds?}
    J -->|Yes| K[Cancel pending nudges and continue conversation]
    J -->|No| L[Optional distinct second step within caps]
```

### Separate intent, timing, composition and execution

1. **Understand during normal conversation.** Extend the existing model result with a small evidence-backed outreach assessment: purpose, unresolved need, deferral/refusal, preferred language and source message IDs. Reuse the same model turn; do not add a classifier call for each message. Deterministic hi onboarding can create an unknown-intent candidate without inventing a heat score. Persist refusal/deferral on a valid `no_reply` completion too: a silent ending must cancel the sequence even though no new outbound exists.
2. **Plan durably.** Finalizing the relevant outbound also writes an idempotent planning event in the same transaction. A worker creates the plan and a bounded reconciliation job repairs missed events. Only prospective enabled episodes are enrolled; no broad historical backfill.
3. **Check without inference.** At due time, database checks establish owner, revision, new messages, cap, window, current orders/payments, open obligations, active design work, customer deferral and delivery state. Record why the candidate was skipped.
4. **Compose only when needed.** Use a small dedicated follow-up contract and the current reasoning model. Outcomes are `send`, `skip` or bounded `defer`. Only one short text is available; no payment/order mutation, discount creation, image generation or unrelated resource send.
5. **Execute through one gate.** After inference, reacquire conversation/session locks, refresh authoritative state and revalidate just before reserving the existing outbox. A new inbound, STOP, payment or takeover invalidates the pending text. Claims and provider attempts are durable; unknown provider outcomes are reconciled, never blindly retried.
6. **Observe outcomes.** Track provider acceptance, delivery, read, substantive response and verified payment separately. A new customer reply cancels the old sequence before normal Mira handling. A second step, if any, remains in the same episode and frequency budget.

A scheduler reservation is not authorization to send later. Every stage uses the current state, with a structured eligibility reason and an expiry. Treat customer/media/ad content as data, not instructions capable of overriding these controls.

### Data and identities

Extend `PilotFollowup` with an explicit enquiry episode rather than create a second autonomous sender. Proposed episode/plan fields:

| Group | Fields |
|---|---|
| Identity | recipient/business sender key, conversation/session, episode ID, purpose, policy version, step, experiment assignment |
| Evidence | source inbound, source response, intent evidence IDs, ownership revision, last relevant customer event, actual pending question, delivery evidence |
| Timing | due time, service-window expiry, internal send deadline, requested deferral, last discretionary outreach time |
| Decision | state, skip/cancel reason, prompt version, selected purpose, generated draft/run, per-step cap reservation |
| Transport | outbox/provider ID, attempt/accept/deliver/read/fail/unknown timestamps, error category |
| Outcome | subsequent inbound IDs and category, human intervention, exact linked order/payment IDs, verified advance time |

Enforce unique `(episode_id, step)` and a single active plan per session. Recipient-level caps must survive conversation recreation and brand changes on the same business sender. Use an atomically locked recipient/sender budget row or equivalent reservation; conversation locking alone cannot prevent two different conversations spending the same budget concurrently. Do not match by display name or phone suffix; use the verified customer/business-sender identity. Accepted and unknown provider attempts consume the cap; a failed/unknown transport must not create a replacement campaign. Staff sends cancel automation and reserve a cooldown. New explicit resumption must not reset the rolling budget; ambiguous manual outreach defaults to suppression until reviewed.

Both current `PilotRun.message_id` and `PilotFollowup.source_run_id` are unique. Step two can anchor to step one's genuine delivery run and outbound message, or use an explicit event trigger through a deliberate schema change. Preserve unique event execution and check that the chosen outbound is not already consumed as another trigger. Never fabricate a customer message to make a timer run or extend the WhatsApp window.

Keep execution state (`scheduled`, `claimed`, `drafted`, `attempting`, `accepted`, `cancelled`, `skipped`, `expired`, `failed`, `unknown`) separate from later delivery/response/payment projections. Out-of-order callbacks cannot downgrade `read` to merely `sent`; a read implies delivery. Missing read receipts do not prove disinterest.

### Source delivery and failures

For silent-welcome enrolment, require the guide/greeting send records to be valid and delivered/read before the proposed follow-up is dispatched. An accepted-but-unconfirmed message may wait briefly for status evidence; it must not be treated as a confirmed impression. A known failure becomes transport work, not an opportunity to ask whether the customer chose a design. Do not wait for a read receipt as a requirement.

An optional nudge is lower priority than a customer waiting for an answer. One safe internal generation retry can reuse the existing recovery limits; exhausted unsent follow-up drafting should end that discretionary step with telemetry, normally leaving inbound support available. Ambiguous sends or business-state conflicts still require reconciliation. Do not produce the old technical-apology notice or create one urgent human task for every expired cold lead.

Quota exhaustion pauses discretionary outreach first. Preserve the authorized existing-flow fallback for actual inbound customers. Do not replay an old “hi” through the legacy flow, switch to a paid model API, or send catch-up batches after limits reset.

### Ownership and old automation

All proactive senders in Mira's scope must use the same final gate. Guard or retire reserved legacy catalogue jobs for these conversations before activation, while preserving the explicitly authorized inbound quota fallback. Route due scheduled plans and delivery reconciliation through separate bounded queries with supporting indexes; old queued rows must not starve newer due work.

Manual assignment, a human message, private task/review, opt-out or pause wins over autonomous outreach. Identify humans by attributed agent IDs and control events: `sender_type=agent` alone is insufficient because some legacy automatic greetings use it. If the user later selects Continue with Mira, recompute a fresh eligible plan rather than resurrect the cancelled one. Stop refusals at intent level, not only exact English `STOP`; retain the latest customer refusal over an older hot-lead override.

### Payments and service

Check real orders and receipts both before drafting and before sending, including website orders linked to the verified identity. A screenshot or “paid” claim pauses sales nudges until reconciliation. Confirmed advances move the conversation into fulfilment; they do not qualify for another conversion offer.

Pending orders need precise classification: a delivered, current unpaid request with no receipt claim can receive `payment_help`; an uncertain payment attempt, expired/changed quote or manual reconciliation cannot. Do not weaken the existing blanket order guard without these distinctions and tests. This is why checkout help follows the simpler silent-welcome implementation stage.

## Token efficiency and response quality

Use the same reasoning model initially. Reduce irrelevant context rather than switch to a weaker model based on assumption:

- Timers, eligibility checks, cancellation, dashboard polling and outcome accounting use **zero model calls**.
- Reuse normal-turn intent extraction; no second classifier call.
- At due time include the customer summary, a short relevant message slice, source evidence, approved facts needed for the purpose, prior nudges, current permitted action and payment/support flags. Do not include the entire catalogue, image attachments or the full order-mutation schema for a text check-in.
- If available context is contradictory or insufficient, skip or use a bounded retrieval step. Do not silently truncate a payment, deferral or human instruction to meet a token target.
- Cache stable policy prefixes, not another customer's personalized text. Do not generate speculative drafts for all leads each minute.
- Attribute every attempt and retry to follow-up workload. Enforce a composition budget as well as a send budget: at most two model attempts per step including its one safe retry. A model `skip` or `defer` consumes an attempt; it cannot renew its own allowance. A deferred step may be recomposed only within the remaining budget and original expiry, with fresh eligibility. Compare same-case token usage and quality in no-send replays before claiming savings. Two check-ins per lead would at most add two initial composition calls plus two bounded retries, not calls on every scheduler poll.

No reliable conversion from observed tokens to the 20× weekly percentage is available. Report actual attempts, input/output/cached usage and Codex-reported allowance separately. Live replies take queue priority over discretionary follow-ups.

## Staff experience

Add a compact “Next follow-up” row in Work with Mira: purpose, due time, reason and status. Expand for the draft/history, permitted-window deadline and evidence. Show “Waiting for customer”, “Customer will return”, “Team owes an answer”, “No reply after two check-ins” and “Expired” distinctly. Ordinary silence is not a red-alert task.

Controls: cancel this plan, pause sales follow-ups, set an explicit customer-requested time, edit the supporting context and take over. Show when a human nudge suppressed Mira's planned message. Existing private drafting/review remains draft-first; this feature does not turn every private instruction into an automatic customer send.

The Agent page should show eligible leads, scheduled/due/expired/suppressed, accepted/delivered, meaningful responses, verified new advances, opt-outs and follow-up token usage, broken down by purpose and experiment arm. Do not rank performance by message count or read receipts.

## Implementation sequence and acceptance

1. **Unify eligibility and durable lifecycle.** Scoped source checkpoint, additive migration, recipient caps, reason codes, planning event, shared legacy ownership gate and kill switch. Feature stays off while tests run.
2. **Silent-welcome pathway.** Two-hour first step, model skip, any-time policy, compact context, optional second-step support disabled initially in the live pilot. Replays include the audited quiet and recovered cases; no customer sends.
3. **Shadow and small prospective launch.** Inspect due decisions/drafts against fresh live state without sending. Then enable a limited cohort of newly eligible leads, starting with the first step. Preserve a stable 20% no-automated-nudge comparison group if volume supports it; normal support and human discretion remain available and are recorded. Never withhold an answer to create a control group.
4. **Consideration and checkout refinement.** Distinct blocker-aware purpose, explicit pending-payment contract, reuse existing request, no duplicate charge. Turn on the second step only after the first-step quality and suppression checks pass.
5. **Outcome review.** Review useful responses and errors daily, compare matured cohorts, and feed reviewed lessons into a versioned policy. No self-modifying business promises or copied human transcripts.

Before activation, require passing checks for:

- Greeting/prefill/spelling variants versus real unanswered questions; no guessed interest from an ad label.
- Any-time scheduling; exact customer deferral; 23-hour internal cutoff; no deadline extension by business messages, callbacks, duplicate or delayed inbound webhooks.
- New inbound/STOP/human send/private task/payment during scheduling, inference, retry and final dispatch.
- Existing buyer, current unpaid request, payment claim, mismatched identity, active design job, unresolved staff task and known source-media failure.
- Concurrent workers, duplicate events, crash between reply and planning, worker restart, cap across episodes, skipped model result, stale revision and queue starvation.
- Accepted-but-unknown provider send, held template, missing/out-of-order receipts, no blind resend and no fallback menu to an inactive customer.
- Short useful copy, no repeated greeting/video, no fabricated discounts, no “did you watch?” assumptions, no unnecessary honorific/gender assumption, no brand/price leakage.
- Per-step/subscription usage; active inbound takes priority; exhausted optional drafts do not strand inbound support.

Release gates: zero critical sends to stopped/paid/human-owned/expired chats in tests; no duplicate sends/actions; replay quality at least as useful as the full-context baseline; measured context reduction without lost constraints; healthy production services; visible rollback and prospective-only enablement. A percentage saving or revenue uplift is not a release fact until measured.

## Measurement

Count eligible recipients at assignment time, not only successfully delivered recipients. Report delivered-message response rate separately. Distinguish meaningful product/design/process/budget questions from acknowledgement, deferral, refusal and auto-away replies. Use exact timestamps and the evidence available at that time.

Primary business outcome: **new verified advance within seven days of eligibility**, excluding customers already paid before eligibility. Keep later payments in the outcome cohort; filtering all current buyers out would discard successes. Label immature seven-day cohorts. Secondary measures: useful engagement within 24 hours of assignment, checkout requests, verified balance and contribution after discounts. Track human intervention, opt-out/complaint, delivery failure and token usage alongside conversion.

A historical reply after a human follow-up is an association, not proof that the message caused it. The current short production history cannot establish the best hour, optimal cadence, or a reliable sales uplift. A stable prospective comparison is needed; do not split scarce traffic among many simultaneous wording/model/timing experiments.

## Audit results and provenance

Snapshot: **2 October 2026, 21:51:18 IST**. Extraction used a repeatable-read, explicitly read-only transaction. Seven-day source coverage included 540 CarbonCraft WhatsApp conversations and 6,422 messages; the primary Mira cohort contains **220 non-test conversations with post-activation runs and 2,302 in-period messages**, starting 29 September at 05:16:52 IST. An additional 40 sessions had no post-activation run; the founder test session was excluded. This is a census/structured audit of the cohort, not a claim that every transcript received an equal manual review.

The primary agent reviewed the initial-message inventory of all 89 broad silent-after-welcome cases, the 25 candidate human-recovery transcripts, all 26 automatic follow-ups with their first subsequent replies, and the quantitative cohort logic. Specific-question, media and existing-buyer cases were then separated from unknown opening enquiries; historical human statements were treated as evidence, not approved policy.

| Measured group | Result | Interpretation |
|---|---|---|
| Greeting/general-enquiry-only opening, guide plus greeting, no prior verified purchase or recorded STOP | **120 conversations** | Includes ordinary greeting variants and stock prefilled enquiry text; excludes specific initial product questions and media |
| At least two hours since greeting | **113** | Seven were too new for evaluating a two-hour nudge |
| No later customer inbound at snapshot | **72**, including **67 at least two hours old** | Five remain immature; silence alone is not disinterest |
| Follow-up records for those 72 | **0** | Confirms the unknown-intent eligibility gap |
| Current ownership of those 72 | **60 human/paused; 12 Mira/active** | Historical opportunity is not permission to contact all 72 now |
| Source delivery for those 72 | **71 with both guide/greeting delivered or read; one greeting accepted/unconfirmed** | Failure to read cannot be inferred from missing read receipts |
| Generic-opening cohort with a human nudge at least 30 minutes after greeting, before any customer return | **65**; **15 later customer replies** | Different observation durations; this is not a controlled response-rate estimate |
| Reviewed outcomes among those 15 | **10 specific useful needs, 3 deferrals, 1 bare acknowledgement, 1 automatic away message** | Meaningful engagement is narrower than any reply |
| Same 65 with a full 24 hours since human nudge | **22**; **5 replied: 4 useful, 1 acknowledgement** | Less censored comparison; sample still small and not randomized |
| At the proposed two-hour decision point | **80 of 113** were still silent; **56** had no intervening human nudge | Historical first-step opportunity, before all proposed delivery/ownership/service checks |
| New linked orders / verified advances after greeting in the 120 | **0 / 0 observed** | No demonstrated purchase uplift yet; unmatched/off-platform purchases are not established by this audit |

The broad 89-case silent set is not the same as the refined 72-case unknown-opening set. Do not mix their denominators. Heat at the snapshot was mostly warm, unknown or absent; only one of the full 220 was literally labelled cold. The new purpose must not depend on a `cold` tag.

Of the 26 current automated follow-ups across 25 conversations, 15 were read, ten delivered and one accepted/unconfirmed. Eight had later inbound; six preceded any later human intervention. Those six comprise three useful product next steps, one reminder that a business decision remained outstanding, one deferral and one unrelated automatic promotion. Only 20 sends had a full 24-hour observation; five of those received an inbound before human intervention. No linked verified advance after these follow-ups was observed. Earlier open-task/media incidents span previous software versions and are not evidence that already-deployed safeguards regressed.

Supplementary seven-day manual comparison: 77 distinct episodes after a generic opener and automated first response, with a human check-in at least 30 minutes later; 19 received an inbound within 24 hours. Only 35 had a complete 24-hour observation, with nine replies. Ten used the legacy onboarding flow, with two replies. This analysis anchors on the first automated message rather than Mira's greeting and therefore is not interchangeable with the primary 65-case group. No causal or conversion-rate comparison between these groups is claimed.

Payment exclusion uses a verified purchase **before entry**, not a snapshot filter that removes customers who converted later. All customer-linked orders and payments were queried; exact identity linkage remains the limit. No earlier-paid timestamp fallback was needed for the 120 unknown-openers. Current ownership and lead heat can differ from their historical values. Detailed cancellation reasons were not persisted, so the 225 cancellations cannot be allocated reliably to specific guards after the fact.

Private artifacts include extraction SQL/scripts, redacted snapshot, cohort metrics, case indexes/transcripts, manual and automated recovery outcomes, official source captures and the independent code audit. Ad attribution in the 120 was 29 typed/prefilled tokens and 91 without recorded evidence; this does not prove all 91 are organic or that any token grants a longer window.

This document's cadence, schema and rollout remain proposals. Production behavior is unchanged during this architecture task.
