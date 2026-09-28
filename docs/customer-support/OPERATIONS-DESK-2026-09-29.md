# Operations desk: source audit and proposed scope

29 September 2026. Read-only source audit; no app, database, courier, customer-message, or account changes. This document proposes additions inside the existing dashboard. It does not describe a deployed feature. Read with OPERATING-SYSTEM.md, ARCHITECTURE.md and FULFILMENT-AUDIT-2026-09-29.md.

## Founder-confirmed direction

In the latest conversation the founder confirmed one workshop person today, potentially two in future, covering receipt, compatibility, design preparation, engraving, quality inspection and packing. Staff can be instructed to record each step. The founder wants visible alerts for damage, lost cards, unusual designs and urgent delivery, with a short conversation summary and a concrete action for the responsible person. Codex should continue useful customer conversation when the unresolved task does not require full human takeover.

The founder also confirmed optional doorstep pickup costs an additional ₹400; the customer puts the original card in an envelope and attaches the generated label. Return courier from CarbonCraft is included. Booking prerequisites, packing guidance beyond that instruction, printer-unavailable handling, and remedies for missed pickup still need defined operational rules; this document does not invent them.

## Existing components worth reusing

Source paths below are relative to `/opt/carboncraft`. These are source observations, not end-to-end runtime tests.

| Existing component | Evidence | Reuse and limit |
|---|---|---|
| Dashboard routes and shared layout | `dashboard/src/App.tsx:56`; `dashboard/src/components/layout/Sidebar.tsx` | Inbox and Lead Desk are available to authenticated users; Orders and Logistics are behind the admin UI route. Add a small Operations view within this app, with explicit workshop capabilities rather than granting workers admin access. Backend authorization must also enforce those capabilities. |
| Lead Desk | `dashboard/src/pages/LeadDesk.tsx:44`, `:749` | Existing priority queues, assignment and embedded Inbox can host the contextual handoff. Conversation assignment is not an operational task owner. |
| Logistics attention queues | `dashboard/src/pages/Logistics.tsx:105` | Already distinguishes failure, RTO, overdue pickup and stale transit. Reuse shipment links/actions and project these conditions into owned tasks; current view predicates alone do not provide acknowledgement, due dates and resolution evidence. |
| Order drawer and conversation links | `dashboard/src/components/orders/OrderDetails.tsx`; `OpenOrderChat.tsx`; `dashboard/src/components/inbox/OrderContext.tsx` | Add workshop progress, open tasks and exact linked conversation to the existing order view. Avoid another customer/order database. |
| Existing order statuses | `backend/app/models/order.py:32` | Includes design pending/approved, production, QA, ready to ship. No separate original-card receipt/compatibility event model was found in this bounded audit. A single order status cannot express all parallel prerequisites. |
| Existing status action | `dashboard/src/components/orders/OrderDetails.tsx:204`; `backend/app/services/order_service.py:512`; `backend/app/api/admin/orders.py:1009` | Drawer next-step mapping jumps confirmed → production → shipped. Service assigns requested status and timestamps without validating workshop prerequisites. Shipping route checks unpaid balance unless COD, but that is not a receipt/design/QA guard. Do not expose this broad status setter as a model production tool. |
| Private customer notes | `dashboard/src/pages/Inbox/components/CustomerPanel/CustomerNotes.tsx`; `backend/app/models/customer.py:99` | Persistent human notes are useful context, but a free-text textarea has no task owner, due date, lifecycle or per-order scope. Preserve human notes separately from generated summaries. |
| Conversation summaries | `backend/app/models/rolling_summary.py:22`; `conversation_summary.py:22`; `backend/app/services/memory_service.py:320` | Schemas include summary, preferences and action items. The inspected fallback summarizer produces message-count/keyword intent and no action items. Schema comments claiming periodic updates are not proof of an active summarization pipeline. Build and verify an evidence-linked updater before relying on this for handoff. |
| Existing summary retrieval | `backend/app/services/memory_service.py:91` | Fetches summaries by customer, without explicit brand/channel filter in this method. New customer-facing retrieval must apply exact authorized case scope, not reuse broad retrieval blindly. |
| Sales alerts | `backend/app/models/lead_score.py:285`; `dashboard/src/components/scoring/LeadAlerts.tsx` | Existing alert has priority/read/actioned fields and customer/conversation links. It lacks order/item/shipment binding, assignee, due time and structured resolution. Component exists; no mounting was found in the inspected dashboard references. Do not claim a complete active notification centre. |
| Order audit trail | `backend/app/models/order_audit_log.py:24`; `backend/app/services/order_audit_service.py:21` | Reuse append-only event pattern and actor identity. Existing `update_status` does not itself append `OrderAuditLog`; model comments are not proof that every state change is recorded. Commit new workshop/task event and state transition atomically. |
| Human ownership and outbox | `backend/app/services/qualification_live.py:140`; `backend/app/models/qualification.py` | Current takeover cancels pending replies and suppresses the entire qualification flow. Reuse locking/deduplication patterns. Partial escalation is new behavior; do not silently weaken existing human-takeover suppression. |
| Conversation composition lock | `dashboard/src/hooks/useConversationLock.ts` | Short typing/responding/editing leases prevent concurrent composing. A lease timeout is not permission to resume an unresolved human takeover. |
| Shipping label print queue | `backend/app/models/print_job.py:1` | Existing queued/claimed/printed/failed model is useful for label printing. A successful label print is not proof that engraving, packing or courier collection occurred. |
| Multiple order items | `backend/app/models/order_item.py:23` | Existing quantity/line items can anchor item identity, but do not record individual card production steps. Multi-card orders need per-unit work identifiers where designs/compatibility differ. |

## Proposed dashboard surface

Add `/operations` to the existing app, showing only queues/actions allowed for the signed-in worker. Reuse the dashboard layout and order/inbox drawers.

- **Needs attention:** unresolved exceptions ordered by impact and due time; filters for assigned to me, unassigned, waiting, overdue and category. Reading an alert does not resolve it.
- **Workshop:** cards expected, received, compatibility review, design review, ready for engraving, QA and packing. Each item shows the next eligible action, not a generic “advance status” button.
- **My work:** a short daily list for the current one-person team, supporting individual reassignment when the second worker joins. One person can hold several role capabilities without creating fictional staff identities.
- **Case drawer:** short customer brief, exact order/item, verified payment state, inbound/outbound shipment state, latest approved design revision, open promises, evidence links and required action. Open the existing Inbox/Orders/Logistics views for full detail.

The founder sees exception totals, oldest unowned issue and overdue promises. Avoid using chat volume or a green “read” badge as evidence that work is complete. The source of truth is the durable task/event store; WebSocket updates and dashboard notifications are delivery mechanisms with polling/reload recovery.

## Minimum durable contracts — proposed

### Operational task

`id`, `brand_id`, `customer_id`, optional `conversation_id`, `order_id`, `work_item_id`, `shipment_id` and `shipment_leg`; `kind`, `title`, `impact_priority`, `state`; `owner_role`, nullable `assigned_agent_id`; `created_at`, `due_at`, `acknowledged_at`, `resolved_at`; `source_event_ids`, `source_message_ids`; `blocked_capabilities`; `resolution_code`, `resolution_note`, `resolution_evidence`; `dedupe_key`, `version`.

Suggested states: `open → acknowledged → in_progress → waiting_customer|waiting_courier|waiting_internal → resolved`, plus `cancelled` with reason. Reopening creates an event and preserves prior resolution. Waiting needs a next review time; it is not indefinite removal from the queue. A task must have a responsible role even before a named worker claims it; unassigned overdue tasks escalate to the founder.

Deduplicate on the underlying issue and scope, for example order + inbound shipment + pickup failure episode. Repeated customer messages add evidence to the same open issue; a genuinely new episode can create another. Optimistic versions/row locking prevent two staff members completing conflicting actions. Never use an alert's `is_read` flag as the task state.

### Operational event

Append-only `event_id`, scoped entity IDs, `event_type`, `actor_type` (`staff`, `customer`, `provider`, `system`), `actor_id`, `occurred_at`, `recorded_at`, source evidence, prior/current revision, `correlation_id`, and `idempotency_key`. A staff correction appends a correcting event with reason; it does not erase the original observation. Redact sensitive card information from summaries, logs and general event payloads.

### Case summary

`case_id` and exact scope; concise objective; current chosen product/service; customer language and script preference; unresolved question; accepted quote reference; authoritative payment/order/shipment references; latest customer promise and due time; required human action; `source_refs`, `last_processed_event_id`, `summary_version`, `generated_at`.

Separate **confirmed facts**, **customer-reported claims**, and **pending decisions**. Fetch payment and physical status fresh; a generated paragraph never overrides them. New contradictory messages mark a summary stale or rebuild it. Staff can correct a fact with source attribution without replacing the whole conversation history. Do not store model hidden reasoning; store short decision explanations and evidence only.

### Task-to-conversation contract

`conversation_owner`, `owner_version`, `support_mode`, `blocked_topics/actions`, associated `task_ids`, and explicit `resume_rule`.

- `agent_continues`: the issue is an internal work request; agent can answer unrelated verified questions and relay actual progress.
- `restricted`: agent can acknowledge and collect needed facts but cannot promise the blocked outcome or execute blocked actions.
- `human_takeover`: the human owns outgoing conversation; queued agent replies are invalidated. Resumption requires explicit handback under the current ownership version.

Task assignment and conversation ownership are separate. A worker checking a parcel must not accidentally take over WhatsApp; a human taking over WhatsApp must stop model sends. Internal comments and instructions never go to customers automatically. A worker's resolved task may propose a customer update, which still passes freshness, ownership, channel-window and send checks.

## Physical confirmations and transition guards

| Worker action | Evidence / guard | What customer can be told |
|---|---|---|
| Original card received | Staff matches order/work item, records receipt time, quantity and condition; carrier delivered scan alone is insufficient | Workshop receipt is confirmed; discrepancy creates a task |
| Compatibility checked | Authorized staff records outcome and any limitation for the correct original card; unclear outcome blocks irreversible work | Specific confirmed outcome, without unsupported universal banking guarantees |
| Design ready | Artwork revision and feasibility result attached; “prepared” and customer “approved” remain separate | Preview ready for approval, or review is pending |
| Design approved | Explicit customer approval references the exact revision and card/item; later changes invalidate prior approval for the changed scope | Confirmed design choice, without claiming it is already engraved |
| Engraving complete | Correct unit, compatible workflow, required payment rule, current approved artwork and no blocking incident | Actual production step completed |
| QA complete | Staff records pass/fail and checklist version; failure opens rework and blocks dispatch | Ready for packing only on pass |
| Packed | Staff confirms correct count, contents, address revision, parcel dimensions/weight and label match | Packed; does not imply courier collected |
| Dispatched / collected | Actual carrier collection event or documented staff handover; AWB assignment alone insufficient | Parcel handed over, with current tracking |

Use existing order statuses as a derived customer-facing summary where possible; keep detailed prerequisites and per-item events separately. Partial progress on a two-card order must not mark every card complete. Full-service work waits for original-card prerequisites; DIY must not be blocked waiting for an original card that will never be sent. Rework, replacement, cancellation and changed artwork reopen the appropriate gates.

## Alert priorities and responsibility — proposed defaults

These are queue semantics, not approved numerical service-level promises. Coverage, response deadlines and named owners remain to be agreed.

| Priority | Examples | Owner and allowed continuation |
|---|---|---|
| Critical | Reported lost original card, confirmed damage, wrong customer's card/parcel, sensitive-data exposure | Founder plus relevant workshop/logistics worker; freeze affected production/shipping/remedy actions. Agent may acknowledge, collect necessary facts and report verified progress; no invented compensation or resolution promise. |
| High | Urgent deadline needing acceptance, failed compatibility, QA failure, payment discrepancy, repeated failed pickup, overdue explicit customer promise | Relevant operational owner; founder where commercial commitment is required. Continue unrelated service questions; block the contested promise/action. |
| Review | Unusual design feasibility, approval mismatch, incomplete pickup details, customer wants a design alteration | Design/workshop/logistics owner as appropriate. Continue collecting a precise brief or missing details; do not promise manufacturability or an unapproved deadline. |
| Routine | Normal receipt, approved production task, packing and verified progress update | Workshop/logistics queue; no founder interruption unless overdue or newly blocked. |

Priority is based on potential harm and missed commitments, not customer wealth, card tier or lead score. A reported loss is a claim needing urgent investigation, not automatically a confirmed carrier loss. The exact incident-specific restrictions must be derived from policy and state, not left to model discretion.

Escalate on a new critical issue, owner rejection/unavailability, a material change, or missed due time. Coalesce repeats; do not produce an alert for every message or every status poll. Quiet routine updates stay in the work queue. External notifications, if later configured, must have named recipients and clear operating coverage; this audit enables none.

Resolve only after the required observation/decision is recorded, downstream holds are addressed, and the customer-facing next step is explicit. Distinguish `work_resolved` from `customer_update_pending/accepted/delivered/failed` so a resolved workshop task cannot hide an undelivered update. Refund approval/execution remains a separately authorized financial action.

## Examples of partial escalation

- Customer asks whether an unusual backside design can be engraved. Create an item-scoped feasibility task with the exact reference and question. Codex can explain the known process and collect finish preference; it cannot say the design is approved before workshop confirmation.
- Customer requests delivery by a particular day. Capture requested date and location, obtain production/courier evidence, and request an explicit commitment decision. Codex may clarify options; it must not silently convert the customer's deadline into a business promise.
- Carrier says delivered but workshop has not recorded the original card. Open a receipt reconciliation task; show “carrier delivered, workshop receipt being checked.” Do not trigger production or repeatedly sell another card.
- Worker confirms a revised design is feasible. Close feasibility task with evidence, ask customer approval for that revision, then unblock production only after approval and other prerequisites. Task resolution alone is not design approval.

## Implementation boundary and acceptance checks

The next implementation slice should be small: durable task/event model, a minimal Operations list, item-scoped workshop buttons and a case-summary panel in existing views. Reuse payment/shipments/inbox data. Add narrow role permissions and guarded transitions before allowing the model to propose or execute actions. Staff recording physical facts can be useful before autonomous customer replies launch.

Before rollout, verify duplicate events/double-clicks, conflicting staff updates, multi-card partial completion, wrong-brand/wrong-order access, stale summaries, late courier events, new artwork after approval, cancelled/refunded orders, unresolved payment claims, staff corrections, ownership takeover during queued sends, reopening incidents, and failure to deliver the customer update. Test that a topic-scoped exception does not silence unrelated safe service and that full human takeover still stops all agent sends.

No unit costs, compensation schedule, automatic refunds, accepted urgent-delivery guarantees, or named on-call staff were inferred from the founder's dashboard request. Those remain policy decisions. Recording a workshop button, generating a summary and sending a customer update are three distinct actions with separate evidence and permissions.
