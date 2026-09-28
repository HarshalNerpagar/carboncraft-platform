# Expanded business operating system

29 September 2026. Proposed architecture incorporating the founder's expanded brief. Read with ARCHITECTURE.md and the focused fulfilment, growth, and media audits. No live service was changed during discovery.

## End-to-end ownership

Keep a single customer-facing conversation owner, supported by deterministic workflow services. Separate responsibilities behind that interface:

| Area | System responsibility | Required external evidence |
|---|---|---|
| Acquisition | Preserve organic/paid/unknown source and referral/campaign evidence | Growth's attribution records; no guess from a greeting |
| Sales | Understand need, answer, show matching designs, issue accepted quote | Approved commercial/product rules and asset catalogue |
| Payment | Checkout, reconciliation, balance state | Verified provider/manual evidence under explicit authority |
| Pickup | Address validation, serviceability, booking, tracking and exceptions | Order-bound payment entitlement and actual courier responses |
| Design | Brief, labelled previews, versioned customer approval | Approved skill/assets plus production feasibility review |
| Workshop | Queue and track receipt, compatibility, engraving, QA, packing | Staff-confirmed physical events with identity/time |
| Dispatch | Correct parcel, serviceability, label, pickup and tracking | Packed parcel, dimensions/weight, payment/production gates |
| Aftercare | Delivery exceptions, re-transfer, complaint/refund tasks | Actual order state and approved remedy policy |
| Learning | Review failures, compare candidates, propose changes | Sanitized cases, reviewer labels, measured outcomes |

One conversation may span several orders, each with multiple card items and shipment legs. Keep an order/basket identifier on actions; resolve ambiguity before changing anything. A returning customer's new enquiry must not accidentally change an older paid order.

## Fulfilment workflows

The founder's target journey should be represented as durable states, with source events and reversible error states. The list below is proposed, not a description of current automation.

**Self-transfer:** accepted quote → verified required payment → complete fulfilment details → compatibility/design requirements satisfied → production queue → engraving recorded → QA recorded → packed → dispatch eligibility confirmed → outbound booking/AWB → pickup scheduled → courier collected → delivered → aftercare.

**Full service:** accepted quote → verified required payment → complete address → choose customer-arranged inbound courier or paid pickup → inbound shipment tracked → workshop physically records receipt → compatibility checked → design approved → production → QA/packing → remaining payment rule satisfied → outbound shipment → delivered.

Some events can occur in parallel, such as collecting design preferences while awaiting the card. Encode prerequisites for each action instead of relying on a single linear status string. A customer's design approval is not proof of chip compatibility; a carrier's delivered scan is not proof that workshop staff located the correct card.

Represent inbound and outbound shipments separately. For every booking store order ID, shipment leg, address revision, parcel revision, provider order/shipment IDs, AWB, requested service, cost, status, and idempotency/reconciliation key. Address changes after booking require an explicit amendment/cancel/rebook decision, not an unnoticed overwrite.

Proposed pickup trigger: pickup selected + verified applicable payment + complete validated pickup address/contact + serviceable postcode + agreed availability/parcel requirements. Founder must confirm the commercial prerequisites. Revalidate before calling the courier. Store the result and send accurate instructions. If the provider created an order but no AWB/pickup, show exactly that state; never announce “pickup booked.”

Courier operations may incur real costs. Enforce service/budget limits in the backend. Provider timeouts, duplicate forms, partial booking success, failed collection, address corrections, lost parcels, return-to-origin, and courier cancellation need explicit reconciliation tasks. Model retries must not create new shipments blindly.

## Dashboard workspace

Add the founder's requested assistant panel inside the existing dashboard, scoped to the selected conversation/order. It should answer operational questions and propose relevant actions such as complete pickup details, book eligible pickup, show pending design approval, or inspect a tracking exception.

Display a concise case view: customer's objective; current owner; accepted quote; verified/pending payments; inbound and outbound shipments; approved artwork revision; workshop progress; outstanding promise; and next required action. Each action should show its target order, cost where applicable, prerequisites, and actual result. “Requested,” “created,” “scheduled,” “collected,” and “delivered” must not collapse into one green success indicator.

The founder's dashboard assistant and the customer-facing agent have different permissions. A customer's WhatsApp message cannot authorize a dashboard-wide report, an ad-budget change, a refund, or access to another customer. Build them on the same scoped business services with separate identities and policies.

## Memory without mixing customers

Maintain four layers with different ownership and retention:

1. **Business policy:** founder-approved prices, fulfilment rules, product claims, permissions and current skills; versioned with provenance.
2. **Customer case:** scoped preferences, messages, orders, consent, quotes, tasks and summaries; current facts retrieved from the DB.
3. **Operational events:** immutable evidence of payment, shipment, design approval, staff action and model/tool decisions.
4. **Learning set:** de-identified reviewed examples and regression cases; exclude raw payment-card data and private customer details.

Every future engineering session starts at README.md → MEMORY.md → current decisions and focused audit. Every customer runtime starts from authenticated identity and a narrowly scoped case fetch. Do not load this repository's entire engineering memory, raw audit corpus, growth credentials, or other customer transcripts into a customer-facing thread.

Summaries need source pointers, last processed event, and version; rebuild on mismatch. Important facts must survive the loss of a model thread. Scope checks, negative cross-customer tests, least-privilege tools, and audited retrieval are the controls; a prompt saying “never leak” is insufficient.

## Evolution and human exceptions

Each unresolved case becomes a visible task with owner, due time and reason. Repeated exception reasons suggest the next automation to build. Distinguish a missing capability from a staff-confirmed physical event and from a decision genuinely reserved to the founder.

Use reviewed release cycles: detect failure → preserve minimal evidence → fix the integration/policy → run regression cases → shadow → enable the capability for a bounded cohort → measure. Roll back per capability without losing inbound messages or suppressing legitimate human support.

Prioritize reliable quote/payment/pickup handoffs before expanding to Instagram or broad autonomous campaigns. Reuse the growth operator's evidence rules for acquisition reporting. Share verified events and aggregate objections with growth; do not give the support agent ad-spend authority implicitly.

## Founder answers and newly requested scope

The initial questions have been answered in COMMERCIAL-RULES.md: optional inbound pickup ₹400, free return courier, customer envelope/label preparation, one workshop staff member (possibly two later), willingness to record milestones, ₹500 card-price discount cap with pickup separate, and exceptions handled as dashboard tasks while the agent continues safe conversation. Exact event timing/fee exceptions remain defined only where evidence exists.

Add durable checkout recovery and an Operations desk inside the existing dashboard, using the focused audit documents. Address-form abandonment can be a paid-order support case because current website checkout is pay-first. Prefer existing official WhatsApp payment requests/links over manual QR collection; fix accounting/retry issues in PAYMENT-FLOW-2026-09-29.md before autonomous use. Other unresolved claims and launch choices remain in DECISIONS.md.
