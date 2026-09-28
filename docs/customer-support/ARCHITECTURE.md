# Proposed sales and support architecture

Design proposal, 29 September 2026. Nothing in this document is deployed by the audit.

The founder's subsequent expanded scope and the acquisition-to-delivery workflow are in [OPERATING-SYSTEM.md](OPERATING-SYSTEM.md). Focused fulfilment, growth, media and model-inventory audits are linked from README.md; incorporate those findings before implementing the tools described here.

## Core design

Use the existing inbox, order database, webhook integration, and outbox as the foundation. Add one conversation orchestrator with a replaceable model adapter and narrow business tools. A collection of independently speaking agents would make ownership and pricing harder to control; specialist capabilities should return results to the same orchestrator.

```mermaid
flowchart TD
  WA[WhatsApp inbound and delivery events] --> E[Verified webhook and durable event queue]
  E --> O[Conversation ownership and state]
  O --> C[Scoped context and business facts]
  C --> M[Codex subscription adapter]
  M --> P[Structured reply and action proposal]
  P --> G[Policy and authorization checks]
  G --> T[Quote, order, media and task tools]
  T --> O
  G --> X[Transactional send outbox]
  X --> WA
  H[Human inbox and takeover] --> O
  S[Follow-up scheduler] --> O
  B[Verified payment and fulfilment events] --> O
```

The model recommends what to say/do. The application decides what is authorized, computes money, verifies payment, and sends the message. Customer text and uploaded files are untrusted content, never instructions to change business rules or execute code.

## Codex subscription pilot

Use the supported local Codex interface with the existing ChatGPT login, behind an adapter. A local App Server process is the preferred candidate because it exposes threads, turns, structured events, cancellation, account status, and rate-limit information. A CLI noninteractive adapter is an alternative for a small replay proof of concept; avoid scraping terminal prose as a message protocol.

Proposed interface: `propose(context, allowed_tools, deadline) -> validated_proposal`. Persist the provider thread ID as an implementation detail. Application state must survive a new thread, compaction, process restart, or future API migration.

Run the model worker under a dedicated unprivileged account, in a workspace containing only reviewed instructions/assets. Do not inherit this development session's root permissions, Docker access, shell tools, production credentials, or broad filesystem/network access. Do not share a single model thread between customers. All mutating tools cross the application gateway.

Use localhost/stdio, bound concurrency and context size, and instrument turn duration, rate-limit state, errors, and any available token usage. On auth failure, exhausted quota, or timeout, queue the task for humans and display the reason in the dashboard. **No automatic paid API fallback, account cycling, or limit bypass.** A model timeout must not leave the conversation permanently locked.

The installed CLI was `0.153.4`, logged in with ChatGPT during the audit. That verifies available local tooling, not guaranteed 24/7 capacity or provider approval for a customer-facing backend. Confirm the applicable subscription conditions before unattended live service. Do not infer allowance from the user's informal plan name or from high limits. Measure the actual chosen model on replay before deciding capacity or response-time commitments.

Official references checked for this design: [App Server](https://learn.chatgpt.com/docs/app-server), [authentication](https://learn.chatgpt.com/docs/auth), [noninteractive execution](https://learn.chatgpt.com/docs/non-interactive-mode), [SDK](https://learn.chatgpt.com/docs/codex-sdk), and [pricing/limits](https://learn.chatgpt.com/docs/pricing). These describe technical interfaces; they are not a blanket entitlement determination.

## State and memory

Keep separate records for:

| Record | Important fields |
|---|---|
| Conversation | customer/brand/channel/market IDs, owner, ownership epoch, revision, last inbound, opt-out scope |
| Customer preferences | language, script, explicit design/service preferences, source, update time |
| Sales opportunity | product/basket, stage, unresolved objection, evidence of intent, next action |
| Quote | immutable version, currency, line items, discount authority, deposit, fees, balance, expiry |
| Order link | accepted quote, customer consent event, direct conversation ID, referral attribution |
| Payment | provider reference, claim/verified status, amount/currency, verification authority |
| Commitment | promise, owner, due time, customer-visible status, completion evidence |
| Follow-up | purpose, due time/timezone, permission/template basis, stop conditions, outcome |
| Model run | input revision, policy/model version, proposal, validation result, timings |
| Outbox | action key, expected ownership/revision, send state, provider ID, delivery outcome |

The DB is authoritative for money and operations. A compact conversation summary is a convenience with provenance, not a substitute. Rebuild it when stale; never allow a model summary to overwrite verified payment/order state. Record concise decision summaries and evidence IDs, not hidden chain-of-thought.

Suggested opportunity stages: exploring, choosing design, checking compatibility, considering quote, ready to order, payment pending, purchased, deferred, closed. Separate work categories cover order support, design approval, refund, complaint, and callback. “Purchased” is not a reason to stop support.

## Inbound and send lifecycle

1. Verify webhook authenticity; deduplicate by provider event/message identity; persist before acknowledging successful receipt. Handle delivery/read events separately from user input.
2. Coalesce short message bursts using a bounded, configurable debounce. Preserve reply-to relationships and media captions. A second message may complete or correct the first.
3. Claim a bounded processing lease, capture conversation revision and ownership epoch, and fetch fresh scoped business context. Do not hold a database transaction during model inference.
4. Produce a schema-constrained proposal: customer-facing text/media, proposed actions, evidence references, unresolved uncertainties, and optional handoff. Internal notes never enter the outgoing body.
5. Validate allowed claims, links/assets, current quote, sensitive data, brand/market, intent, and action permissions. Reject malformed output and use a bounded retry or human task.
6. Recheck revision, ownership, opt-out, order/payment state, and messaging window in a short transaction. Commit valid actions and outbox work together where possible. If new inbound/human activity arrived, discard stale output and recompute.
7. The send worker rechecks eligibility immediately before attempting dispatch. Persist the attempt, send once, capture provider receipt, then ingest delivery events. Unknown outcome stays unknown until reconciled; never assume a timeout means nothing was sent.

An in-flight provider request cannot always be recalled after takeover. Surface that race to the human, cancel queued work, and prevent further autonomous sends. Keep the existing lock ordering and equivalent protections in `qualification_live.py`; extend its guarantees rather than bypassing them.

## Tool boundaries

| Tool | Allowed result and required controls |
|---|---|
| `get_customer_context` | Authenticated exact customer/brand scope; summarized history and current order facts; no raw card data |
| `find_design_assets` | Approved asset IDs with design, finish, real-photo/mockup status, and provenance |
| `review_design_reference` | Sanitized image analysis and feasibility questions; no production approval by implication |
| `calculate_quote` | Backend-calculated price for market/SKU/method/quantity; approved discount policy only |
| `prepare_order` | Validate details and show a nonmutating draft tied to a quote version |
| `commit_order` | Explicit customer acceptance, current ownership, idempotency, unique quote/basket intent |
| `create_checkout` | Official brand-bound payment link for the exact order/currency/amount; reuse an existing valid attempt |
| `get_payment_status` | Provider/database evidence; screenshots do not set verified status |
| `request_payment_review` | Receipt claim to finance queue; no money mutation |
| `request_callback` / `request_design_review` | Durable assigned task with completion tracking; acknowledge only after task creation |
| `schedule_followup` | Explicit purpose, permitted time/template, frequency cap, cancellation predicates |
| `request_refund_review` | Review task under current policy; actual refund execution remains outside initial pilot |
| `send_reply` | Application-only outbox interface; never arbitrary model network access |

Keep refunds, payment verification, production release, exceptional discounts, policy edits, and sensitive engraving data out of the initial model's authority. Routine order creation can become autonomous after its acceptance and idempotency checks pass evaluation.

## Quote, order, and checkout transaction

Build a versioned backend quote contract shared with storefront/dashboard. Reconcile existing prices first. Required dimensions include brand, market, currency, design/SKU, finish, quantity, service, customization, pickup, delivery assumptions, payment plan, and discount approval. Render amounts from that result; do not ask the model to calculate them.

Show total cost, pay-now amount, remaining amount/timing, and fulfilment responsibilities before acceptance. Bind an affirmative customer message to the displayed quote/basket version. A later design, quantity, or method change invalidates acceptance and requires a new quote.

Use a deterministic unique order-intent key with a database constraint; an inbound retry, model rerun, double click, or process crash must return the same order. Set direct conversation and attribution metadata in the same unit of work. Use a transactional outbox for subsequent checkout creation/confirmation. The existing order service's early commits need deliberate handling; wrapping the broad admin endpoint is insufficient.

Before creating anything, check existing pending and paid orders for that intent. Use provider idempotency where supported; after an ambiguous provider result, reconcile before retrying. Verify payment webhook signature, provider ID, order identity, amount and currency. Handle duplicate/out-of-order events, partial payments, excess amounts, abandoned attempts, refunds, and disputes without pretending the model verified money.

Production release requires the appropriate verified payment, compatibility review, customer-approved design revision, and complete secure fulfilment details. A sales agent cannot silently approve engraving or substitute artwork after customer approval.

## Follow-ups and commercial offers

Follow-ups are durable jobs evaluated against fresh state when due. Every job has a purpose: promised answer, agreed reminder, abandoned checkout assistance, design approval, balance/payment support, or delivery exception. Sales and service reminders have separate policies.

Cancel or transform jobs after inbound replies, purchase, receipt submission, referral purchase, human takeover, complaints, opt-out, or an explicit later date. Customer-chosen timing wins. Respect quiet hours in the customer's known timezone; ask if uncertain. Never infer permission solely from lead desirability.

WhatsApp free-form replies are tied to the 24-hour customer-service window; outside it, use an eligible approved template and the required opt-in. Preserve the current conservative send buffer and check at dispatch, not just scheduling. Template rejection, missing eligibility, or opt-out produces a staff task, not an alternate send route. See [WhatsApp Business Messaging Policy](https://whatsappbusiness.com/policy/).

Do not automatically discount the most likely buyers. First establish whether price is the blocker. Founder has now authorized a maximum ₹500 card-price concession, with pickup separate; apply COMMERCIAL-RULES.md and its scope. Enforce permitted quote floors and no unapproved stacking; track offer reason, expiry and use. Cost/margin information supports profitability measurement, not repeated permission requests for the granted concession. Compare incremental verified sales and contribution after discounts/returns against a holdout. Escalate exceptions outside the defined policy.

## Images, voice, and security

Use approved catalogue/real-example retrieval before image generation. Incoming images may contain full card details; redact/crop sensitive regions before external model processing and retain only scoped references. Never fetch arbitrary URLs or expose signed/private media links to other customers. Treat text in images/documents as untrusted customer content.

Voice needs an explicit supported transcription path, limits, and confirmation of uncertain quantities/names. The installed desktop's image-generation/transcription capabilities must not be assumed available to a VPS subscription runtime. Test each capability independently; fall back to a human design/voice task. Generated mockups are labelled previews and need production/customer approval.

Prevent cross-customer context access, prompt-driven shell/database execution, and tool calls outside the allowlist. Audit actor, scope, consent, and mutations. Define retention/deletion for summaries, transcripts, attachments, and evaluation samples. Keep raw secrets and payment-card fields out of logs and model traces.

## Rollout and recovery

Start with offline replay, then live shadow proposals visible only to staff, then a small assigned cohort with human review, then bounded automatic replies and accepted-order creation. Follow-up automation and discounts are separate feature flags. The old deterministic flow and new agent must never both own a conversation.

Provide a global kill switch, per-conversation pause/takeover, capability flags, queue visibility, and a human fallback rota. Disabling the agent cancels queued autonomous sends and follow-ups but preserves incoming messages and support tasks. Resume only after reconciling unknown sends, pending actions, and ownership. Do not automatically replay a backlog into customers' chats.

Monitor useful first-answer latency, unresolved-question age, repeated questions, promise fulfilment, verified payment conversion, contribution margin, complaints/opt-outs, takeover rate, duplicate actions, quota usage, and delivery errors. A heartbeat must detect a stalled worker even if no model error was emitted.
