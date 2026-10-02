# Durable Mira follow-ups, 3 October 2026

## Authorization and scope

The founder approved implementation after the evidence-based [architecture](FOLLOWUP-ARCHITECTURE-2026-10-02.md), including one follow-up for the exact 72 audited silent-opening leads regardless of human/Mira ownership. This is a one-time, recorded ownership exception. Future human-owned chats remain excluded. Any-time sending inside the valid WhatsApp service window is approved; a customer's deferral, STOP, new reply, payment, unresolved team obligation or window expiry still suppresses outreach.

The exact private cohort and fresh readiness audit are under ignored `output/customer-support-pilot/followups-release-2026-10-03/`. Cohort membership must never be reconstructed from a new broad cold-lead query. Each grant is bound to its session, genuine source greeting, current revision, owner, last inbound and staff/private activity snapshot. Revocation or subsequent activity invalidates it. Sending does not resume Mira or transfer human ownership.

## Implemented mechanism

- Finalizing an eligible reply creates its durable plan in the same database transaction. A bounded reconciler repairs interrupted planning and synchronizes transport receipts.
- Unknown opening leads qualify after the guide and greeting even without a warm/hot score. The initial check-in is due two hours after the greeting. Consideration follow-ups retain two-hour hot / six-hour warm timing.
- Source guide/reply delivery must be confirmed. A failed or unconfirmed source is not assumed to have been seen.
- The deployed first release enables one step. The optional second step is off. Its implemented gate requires confirmed first-step delivery, different useful content, an eight-hour minimum gap, the same episode and the original internal 23-hour cutoff.
- At most two discretionary Mira follow-ups per recipient/sender over seven days. A transaction-scoped recipient lock, durable reservations, attempt timestamps and uniqueness constraints prevent concurrent conversations or retries from bypassing the cap. Legacy sends and uncertain attempts count.
- Scope, actual customer window, revision, ownership, order/payment state, STOP/deferral, pending design and team obligations are checked at planning, admission, completion and immediately before transport. Inbound work is prioritized over optional follow-ups.
- Newer customer messages cancel pending outreach. Customer-will-return and decline decisions persist; only a fresh explicit buying assessment can clear an older discretionary decline. STOP is not cleared by a model assessment.
- Compact composition uses recent messages, the summary, lead purpose and bounded active staff guidance. It retains the deployed model. Its schema allows only send/skip/defer and a short text reply; it cannot generate prices, links, orders, payment requests or attachments.
- One inference-only retry is permitted before any effect. Exhausted optional generation becomes a recorded failure without pausing ordinary chat replies, replaying the legacy flow or sending a technical apology. Potentially sent messages remain uncertain and are never retried automatically.
- Eligible unattempted legacy scheduled plans retain their ID and due time while gaining v2 guards and recipient limits. Stale, attempted, staff-cancelled or competing plans cannot be revived; old queued work is retired without replay. The old delayed catalogue job checks current conversation ownership and activity before every card and cannot run alongside a Mira session.

## Inbox visibility

Agent Pilot and Work with Mira share a compact follow-up card: purpose, due time, status, reason, one-time exception and confirmed transport evidence. Accepted, delivered and read are separate. Terminal reasons remain visible. The latest 12 records per conversation are bounded server-side; older records stay in the database. Existing admin cancellation permissions apply without changing ownership or continuing Mira.

## WhatsApp window and backlog findings

Readiness at 00:55:36 IST: 32 of the exact 72 were within the internal 23-hour deadline, two between 23 and 24 hours, 37 beyond 24 hours, and one had newly replied. These are snapshot counts, not promised send counts. Recheck at actual dispatch.

The account had four approved marketing templates, but they repeat the order-guide greeting or contain outdated wording/claims. No appropriate plain re-engagement template or documented recipient consent for outside-window marketing was found. Expired leads are held; neither the founder's instruction nor ad pricing extends the free-form service window. No utility template is repurposed for acquisition.

## Validation and release

Rollback source: `798f47f`, tagged `codex/before-mira-followups-20261003`. Additive migration: `pilot_followups_v2_001`, parent `journey_checkout_001`. Existing application images remain compatible with the additional columns; rollback leaves audit data intact.

Deployed source `3a581ab`, with legacy-plan preservation in `de900f0`. All 72 were processed: 30 accepted sends, 41 past the internal cutoff and one already replied. At 01:45 IST, 21 sends had confirmed delivery, including three read, with zero reported failures. The ownership exception is completed and disabled; prospective follow-ups remain enabled. Fifteen valid pending consideration plans were migrated at their original 09:00 IST due time, with IDs and ownership preserved and no immediate sends. The preservation release passed 87 focused regressions against both source and the exact image. Detailed checks and transport outcomes are recorded in SESSION-STATE.md. Private test outputs, exact service-image rollback IDs, scoped source hashes, cohort enrollment outcomes and transport receipts stay in the ignored release folder. The copied parent migration supplies graph metadata already applied in production; unrelated checkout or printer source changes are excluded.

Four no-send Astra examples chose two useful English/Hinglish check-ins, a customer-requested deferral and a skip for an unresolved refund question. Their reported input averaged about 9,102 tokens, compared with the historical 19,353-token follow-up average. These synthetic examples demonstrate a smaller contract, not measured production conversion or guaranteed subscription savings.

Rollout configuration keys: `followups_v2_enabled`, `followups_v2_since`, `followups_v2_second_step` (false), and `followups_v2_one_time` (exact session list, grant ID, approval timestamp and revocation switch). Disable the one-time grant after completion; prospective scheduling remains enabled. Disabling v2 also vetoes v2 delivery and does not grant legacy jobs permission to replay.
