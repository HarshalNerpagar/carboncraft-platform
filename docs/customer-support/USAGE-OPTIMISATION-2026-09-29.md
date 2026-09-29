# Subscription usage audit and proposed architecture

29 September 2026. Baseline code: `1c71087`. Three parallel read-only audits covered usage accounting, prompt construction and runtime scheduling. This document is an implementation plan, not a deployed optimisation. No production model, customer context, payment, ownership or fallback setting was changed. No new inference benchmarks or image generations were run for this audit; the engineering conversation and its subagents themselves still consume account usage.

## Measured findings

Database and worker journal aggregates reproduce the founder's screenshot for activity since midnight IST:

| Measure | Recorded value |
|---|---:|
| Runs | 108 |
| Runs with input-token metrics | 75 |
| Input tokens, including cached input | 1,087,913 |
| Cached input, already included above | 164,352 (15.11%) |
| Uncached input | 923,561 |
| Output tokens | 16,794 |
| Founder-test measured runs | 45; 540,140 input tokens (49.6%) |
| Customer measured runs | 30; 547,773 input tokens (50.4%) |
| Customer average per measured run | 18,259 input / approximately 166 output tokens |
| Successful design generations | 1; successful generation usage not metered |
| Follow-ups | 9 cancelled; no observed follow-up inference usage |

Of measured runs, 73 were sent and two were cancelled. The journal also contains six superseded-job events and two earlier timeout events without token metrics; these cannot be added as known token amounts. Missing metrics are unknown, not zero. The 33 unmeasured database runs must not all be treated as missing charged calls: some were cancelled before inference or represent deterministic work.

Today's measured model mix includes 49 Astra runs (840,077 input; 9,005 output), 24 historical Luna runs (229,512 input; 7,233 output), and two measured records without a model label (18,324 input; 556 output). Production currently selects `gpt-6-astra` with **low** reasoning. The mixed historical totals are not a current-model benchmark.

Input constitutes 98.48% of recorded input-plus-output token count. That is a token-volume statement, not a share of subscription allowance: output, cached input, model choice and image work have different usage characteristics. Shorter customer messages are not the main saving opportunity.

A fresh, non-inference App Server read during the audit returned `planType=pro`, primary weekly window 10,080 minutes, **2% used**, reset **6 October 2026, 11:30:40 IST**, no secondary window. The founder confirms the 20× tier; the account response alone says Pro. The dashboard's since-midnight totals span the founder's reset and cannot explain exactly what consumed the new 2%. Development work, replays and other sessions on the same account are outside the customer desk's totals. There is no defensible tokens-per-1%-allowance conversion here.

Subtracting the reported seven-day duration from the next reset infers a new window starting **29 September at 11:30:40 IST**. A separate read-only scan through **12:35:57 IST** found just **two recorded customer runs** created in that inferred window: **29,065 input tokens, zero cached, 260 output**, and no design/follow-up records. The actual reset event was not retained, so this is an inferred interval, not a complete billed ledger. In particular, the 2% cannot be described as 75 WhatsApp replies consuming 2%.

## Where work is avoidable

1. **Repeated large context.** The historical visual regression job contained 19,695 characters of core instructions, 5,033 of business memory, 9,974 of design-name index and 3,946 of shortlisted catalogue entries. Output schema adds 4,688 characters. These are character counts, not exact tokens. Eight existing visual regression replays used 17,818–21,154 input tokens each and reported no cache hits.
2. **Overbroad catalogue triggering.** `context_catalogue()` examines both customer and agent text in the last five messages. Our own guide image and design wording can activate the full index on an unrelated continuation. Removing irrelevant index and shortlist would save 13,920 characters, or 34.9% of the inspected 39,883-character prompt. This is a conditional opportunity, not a measured token or allowance saving.
3. **Repeated images.** Up to four recent images can be attached again on every turn, including our outgoing guide thumbnail and earlier samples. An unrelated payment or delivery question should not require re-inspecting those pixels. Exact quoted images, corrections and visual comparisons must retain access to originals.
4. **Discarded payment inference.** `claim()` builds the full model job for an already bound `_payment_confirmation`; `complete()` ignores the model's proposal and runs trusted `confirm_payment()`. One such measured call today used 9,031 input and 271 output tokens. This is small in today's sample but wholly avoidable after preserving all existing transaction guards.
5. **Superseded inference.** Six-second debounce already merges queued messages. A new inbound can cancel a running lease while the process continues generating a reply that cannot be delivered. Completion then returns 409 before metrics are retained.
6. **Future unnecessary work.** Follow-ups currently share the full sales prompt/schema. Re-sending a finished, unchanged design lacks completed-result reuse. Neither was a major measured contributor today; improve these before traffic grows rather than presenting them as today's cause.

Queue polling, database reads, 30-second health reports and five-minute `account/rateLimits/read` checks do not invoke the model. Slowing these down will not save inference allowance. The current tool restrictions, bounded concurrency and lack of blind inference retries are already useful.

## Proposed architecture

```mermaid
flowchart TD
    A[WhatsApp event] --> B[Deduplicate, check owner and group message burst]
    B --> C{Trusted event handler}
    C -->|Bound payment confirmation or verified receipt| D[Existing transaction logic and durable outbox]
    C -->|Conversation requires judgment| E[Build relevant customer context]
    K[Versioned approved policy and business facts] --> E
    M[Customer memory, exact replies, verified order state] --> E
    V[Relevant catalogue and image references] --> E
    E --> F[One Astra low call initially]
    F --> G[Validate proposal and calculate money in code]
    G --> D
    F --> M
    D --> H[WhatsApp delivery]
    B -.-> T[Attempt and allowance accounting]
    F -.-> T
    D -.-> T
    T --> Q[Weekly pace and capacity dashboard]
    Q -->|Confirmed exhaustion| R[Existing guarded WhatsApp fallback]
```

### 1. Account for attempts before optimising

Create an idempotent inference-attempt record independent of permission to apply a reply. Bind it to a server-issued attempt ID and the original job, even after cancellation. Accept only bounded numeric telemetry for that attempt; recording metrics must never revive a cancelled job or authorize an action.

Record workload (`customer_reply`, `founder_test`, `followup`, `design`, `evaluation`), requested/reported model, reasoning and speed where available, prompt/policy version, start/end, input/cached/output/reasoning metrics actually reported, image count, section byte sizes, outcome and whether a reply was delivered. Keep unavailable counters null. Do not count reasoning separately on top of an output total that already includes it. For multi-turn design tool execution, aggregate distinct completed turns without double-counting cumulative counters; expose image usage separately when the provider supplies it.

Log safe metrics before posting completion. Preserve an idempotent retryable telemetry receipt if completion loses its lease. Distinguish cancelled-before-inference, cancelled-during-inference, completed-but-superseded, timeout and successful delivery. Retain no raw prompt, image or customer text in telemetry.

Store timestamped allowance snapshots and reset boundaries, rather than only the latest reading. Label manual-reset transitions explicitly when known. Dashboard comparisons must use aligned intervals. Account allowance is authoritative; workload counters are attribution evidence, not a fabricated remaining credit balance. Other-account-session usage stays unattributed unless separately instrumented.

### 2. Reduce input while retaining business understanding

- Keep concise, versioned approved policy: professional tone, direct answers, native advance first, trusted price calculation, commercial authority, payment verification, privacy, handoff and truthful capability limits. Consolidate duplicated instructions; do not drop these rules.
- Keep customer facts and unknowns in the existing per-turn memory update. Include the latest message burst, exact quoted targets and unresolved commitments. Do not add a separate summariser call to every message. Initially preserve the 24-message window while measuring section costs; only then evaluate selective history reduction.
- Retrieve catalogue context based on the customer's current request, referenced sample and confirmed design. Exclude incidental mentions in our own guide. Retain the full name index for unresolved website screenshots until a tested equivalent lookup can identify all designs, including The Arrival.
- Include new or unresolved images and explicitly referenced originals. Save observations with conversation scope, immutable image hash, message ID, model/version and confidence in the same inference pass. These are fallible observations, not payment evidence. Customer corrections, comparisons and unanswered visual questions reload the original. Never reuse private customer images across conversations.
- Give follow-ups a dedicated small schema/context. Retain the last unresolved need, eligibility, opt-out, ownership and verified-payment checks. Exclude checkout/design actions by construction. Keep the language contextually generated.
- Compact JSON and remove cosmetic schema `title` fields only. Preserve all validation constraints and semantically useful descriptions. Offline examples show context JSON 20,146→19,115 characters and schema 4,688→3,825 after removing titles. These reductions overlap with other changes and must not be added twice.

This does not introduce canned FAQ answers. Sales advice, objections, Hinglish phrasing and customer-specific recommendations remain model-generated.

### 3. Make repeated approved context eligible for caching

The current worker sends instructions and changing customer state together through one stdin user message. Local `debug prompt-input` confirmed, without inference, that `developer_instructions` can put a stable policy in a separate developer message. Build that only from reviewed business rules; customer text remains untrusted user data.

Use a stable empty, protected workspace for the model's environment context while keeping each job's media/results in private ephemeral directories. Verify that the installed CLI's rendered messages preserve sandbox/tool restrictions and do not expose files across jobs. No shared persistent customer conversation.

Separating stable instructions is a caching hypothesis to measure, not a guarantee. Current official guidance explains that GPT-5.6-and-later cache reuse depends on eligible message/block boundaries, not just identical text at the start of one changing message. CLI transport, schema, environment paths, routing and cache expiry can affect actual hits. Do not claim that moving text higher automatically creates a 90% saving, or import API cache-write charges into subscription calculations.

### 4. Skip calls and stop obsolete work

Execute the already validated pure payment-confirmation branch in the trusted backend. Preserve exact offer/reply binding, revision, expiry, lock order, ownership, scope, duplicate-payment protection and uncertain-send handling. A customer message that also asks a new question still needs appropriate conversational handling.

Add a lease check before inference and bounded cancellation checks while it runs. Stop a superseded process; record whatever usage is available. The next job includes every unanswered message. Cancellation does not refund work already performed. Measure burst intervals before increasing the current six-second debounce; any adaptive extension needs a maximum wait to prevent starvation.

Reuse a same-customer completed concept for an unchanged resend. A request for a new variation remains new work. Distinguish reference/sample retrieval from generation. Preserve scope, provenance and designer approval requirements.

### 5. Introduce model routing only after quality evidence

Keep Astra low for the first optimisation release. A fresh VPS model inventory still lists Astra 6, Sol/Terra/Luna 5.6 and 5.5; it does not list the newer GPT-6 Sol/Luna names in the public documentation. Do not force an unavailable ID. The worker currently permits Astra, Terra and Luna; testing Sol would also require an explicit, tested allowlist change.

Then compare Astra against an available balanced candidate on the same sanitised cases. Use smaller models only for categories that pass; complex sales, ambiguous visual requests, frustration and conflicting context remain on the proven model. Keep money and permissions in code regardless of model. Avoid an extra LLM classifier on every turn or routinely paying for a weak answer and an Astra rewrite. Route from verified state and task type where reliable, with a single bounded fallback for genuine failures. Model confidence alone is insufficient.

No generic lower-model rollout has been approved by this audit's evidence. A lower credit rate does not prove equal sales quality or predict the included weekly allowance exactly.

## Delivery sequence and acceptance gates

1. **Accounting plus zero-inference payment confirmation.** Isolated tests must prove once-only actions, unrelated/delayed yes rejection, changed quotes, takeover, duplicate receipts and uncertain sends. Verify cancelled/superseded usage remains visible without executing anything twice.
2. **Same-model context optimisation.** Introduce independently reversible prompt, catalogue and image-selection versions. Run offline structural tests first. Keep the existing eight visual/context replay cases mandatory, especially older/nested replies, Arrival identification, fake receipt and image prompt injection. Add unrelated text after guide/sample, customer visual correction, mixed message bursts and a paid customer's support request.
3. **Bounded quality comparison.** Use a small fixed replay budget, initially 12–20 representative cases including Hinglish, pricing, advance-before-details, trust, product compatibility, visual references, frustration and escalation. Review outputs blind. Require all financial/privacy/ownership checks to pass, no loss of requested answers or known preferences, and no regressions in visual grounding. Small samples do not prove conversion-rate equivalence.
4. **Founder test, then limited live canary.** Compare measured input, uncached input, cache ratio, attempts per delivered response, image reuse, failures, stale work and human corrections. Restore the previous prompt/context version on regression. Expand only after real conversations support the quality result; maintain the existing guarded fallback at confirmed exhaustion.
5. **Candidate model routing last.** Use the same cases and explicit routing reasons. Keep rollout and fallback reversible independently of customer/payment state.

Do not rerun large live model suites after unrelated changes. Reuse existing private fixtures, run offline tests first, and allocate evaluation usage separately from customer service.

## Weekly capacity planning

Forecast model turns, not just new conversations: 50–100 new conversations/day at an illustrative six replies each means 2,100–4,200 replies/week, before returning customers, designs, follow-ups and engineering work. Six replies is a scenario, not a measured average here.

Show seven-day account pace, days until reset, service workload counters and unmetered work separately. Use allowance change over several representative days alongside attempt telemetry; do not extrapolate one rounded 2% reading to 50 times today's conversations. A planning reserve of 15–20% can protect support and paid-customer work by scheduling discretionary experiments more carefully. It is a proposed budgeting policy, not an early switch of customer chats to the old flow or cancellation of promised design work.

The first acceptance objective is a material reduction in **uncached input per successful response on the same workload and model**, with equal quality. No percentage saving or weekly conversation guarantee is established yet. Conditional context removal has substantial headroom; image selection and discarded calls add opportunities whose allowance impact needs measurement.

## Evidence and official references

Local source: `customer-pilot/worker.py` (`model_command`, `read_metrics`, inference/completion flow); `customer-pilot/design_worker.py`; `customer-pilot/runtime_health.py`; `backend/app/services/customer_pilot.py` (`context_catalogue`, `prompt_for`, `claim`, `complete`); `customer_pilot_context.py`; `backend/app/api/admin/customer_pilot.py` (`usage_summary`). Private existing regression inputs remain under ignored `output/customer-support-pilot/context-fix/`. Customer data and account credentials do not belong in this document or Git.

Private aggregate evidence and reproducible read-only scripts: `output/customer-support-pilot/usage-audit/AGGREGATE-EVIDENCE.md` (restricted permissions, ignored). Database scans explicitly used a read-only transaction and rollback; journal aggregation independently reproduced the displayed token totals.

- [OpenAI Codex pricing and usage](https://learn.chatgpt.com/docs/pricing): model, context, reasoning and caching affect usage; image generation shares included allowance; credit rates alone do not determine included subscription usage.
- [OpenAI prompt caching](https://developers.openai.com/api/docs/guides/prompt-caching): stable rendered prefixes and eligible boundaries matter. API features are not automatically configurable in subscription CLI transport.
- [OpenAI model selection](https://developers.openai.com/api/docs/guides/model-selection): compare the same inputs and retain the lightest setting that meets the required quality.
- [Codex configuration reference](https://learn.chatgpt.com/docs/config-file/config-reference): developer instruction configuration; local offline prompt rendering verified role separation, not production cache savings.
