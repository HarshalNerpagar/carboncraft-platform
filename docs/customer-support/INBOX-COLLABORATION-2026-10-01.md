# Mira inbox collaboration

The founder requested a private workspace inside each customer chat for understanding Mira's work, correcting context, preparing replies and handing control between Mira and staff. The chosen default is **draft first, then send or continue**. This design connects the existing conversation, order, payment and task records rather than creating a second customer inbox.

## Checkpoint and scope

Before implementation, commit `64b7ca5` and tag `mira-before-inbox-collaboration-20261001` preserve the deployed Mira baseline. Unrelated working-tree changes are backed up privately and excluded from this release. Private evidence remains under `output/customer-support-pilot/inbox-collaboration-2026-10-01/`.

First release: a Mira drawer in the existing chat, current ownership and summary, verified order state, unresolved tasks, recent actions, private chat guidance, private questions and reply drafts, explicit reviewed text sending, task outcome recording, and pause/continue controls. Existing autonomous capabilities remain in their guarded gateway. A private draft cannot create an order, payment request, pickup or image job.

## Staff workflow

1. Open Mira beside the customer's conversation. Opening or refreshing the panel performs database reads, not inference. Summary freshness is shown separately from current order facts.
2. Save guidance for this chat, with the staff author and date. Guidance is scoped to this customer, revocable and bounded. It cannot override verified payments, ownership, pricing rules or tool permissions. Saving or removing guidance pauses Mira and invalidates queued replies using older context; staff explicitly continue when ready.
3. Ask Mira a private question or request a reply draft. This pauses autonomous replies while the team reviews, preserves the real customer timeline, and creates a separate durable staff job. It does not manufacture a customer message or extend the WhatsApp service window.
4. Mira returns a short internal answer, an optional customer draft, and suggested next actions. Suggested actions are not completed actions. Customer text, image text and quotations remain untrusted input.
5. Staff edit and explicitly send the draft. The server checks conversation permissions, current context and the real service window. A durable single-attempt record prevents repeated clicks or transport retries from sending twice. An uncertain provider result is shown for investigation, never automatically resent. Sending leaves the team in control.
6. Continue with Mira explicitly resumes handling of future customer messages using the saved guidance. It does not send the private answer, re-execute old commercial intent or retry an old failed payment. To answer the current question, send the reviewed draft first.
7. Resolve a task with a factual outcome. This records who did what and makes the outcome available to Mira; it does not claim a customer update was delivered. Staff can then request and send an update.

## Architecture

```mermaid
flowchart LR
  Inbox[Customer chat] --> Panel[Private Mira panel]
  Panel --> Read[Scoped context and task reads]
  Panel --> Guidance[Attributed chat guidance]
  Panel --> Job[Private draft job]
  Job --> Worker[Existing subscription worker]
  Worker --> Review[Private answer and editable draft]
  Review --> Guard[Staff approval and freshness checks]
  Guard --> Outbox[Single send attempt]
  Outbox --> WA[Existing WhatsApp channel]
  Guidance --> Gateway[Future customer reply context]
  Panel --> Ownership[Take over or continue]
  Ownership --> Gateway
```

A separate collaboration table stores staff entries, job status, lease, context digest, result and send receipt. It references the pilot session and staff actor; it never occupies `messages` until a reviewed customer reply is actually sent. Inference attempts reference the private job and appear as the `staff` workload. Existing customer jobs retain priority. No model call runs from panel polling.

The context digest includes session revision, messages and delivery status, scoped orders and payment state, tasks and active guidance. New messages, ownership changes, payment/order changes, task outcomes or revoked guidance invalidate a draft. Completion and send both recheck it. Drafts also expire after a short review window. The UI explains why regeneration is needed.

## Permissions and ownership

Only authenticated active admin/agent roles can access the feature, and only for the configured CarbonCraft WhatsApp scope. Agents can view that scope; changing a chat assigned to another agent requires reassignment or an admin. Existing active conversation locks also apply. Every write records its actor. Conversation locks precede session and job locks consistently.

Taking over cancels autonomous work before review. Continuing checks scope, runtime availability, existing fallback and opt-out/closed state. Human assignment is released explicitly when continuing. Staff control is separate from task completion. A resolved workshop task does not silently resume automated replies.

## Learning and future actions

Corrections stay customer-specific. Repeated corrections can later become proposed business-memory changes, reviewed by the founder before deployment. Do not silently learn a global price, guarantee or compatibility rule from a single conversation. Show facts and concise explanations, not hidden model reasoning.

Later releases can add explicit structured action previews for service changes, approved payment collection, sample/image requests and follow-ups. Each needs its own permission, precondition, idempotency and verified outcome. Free-text staff instructions do not grant unrestricted backend access. The existing supported customer-initiated actions continue through their current gates.

## Acceptance and rollout

Verify permissions and cross-chat isolation; note revocation and future context; draft completion with no customer effects; new-message/order-change staleness; simultaneous and repeated send attempts; service-window expiry; uncertain provider outcomes; takeover/continue; and task outcomes without unrequested sends. Check desktop and mobile layouts and navigation. Use synthetic customer/provider fixtures for sends and no-send subscription replay for private inference. Live smoke checks remain read-only.

Deploy an additive migration and compatible worker/backend/dashboard release. Keep unrelated production changes out of build contexts. Rollback restores previous images and worker; retain the additive tables and audit data. Record exact validation, release images and any remaining limitations here before closing the task.


## Deployed release and evidence

Deployed on 1 October 2026 at approximately 02:44 IST. The **Mira** button is in the WhatsApp conversation header. Desktop uses a right drawer; mobile uses the same workspace at screen width. The private conversation and context/tasks tabs keep customer text and team instructions separate. The workspace serves sessions Mira has handled in the configured CarbonCraft scope; it does not enroll an unrelated brand or channel.

The implementation includes all first-release capabilities above. Text sending is the only external effect a private draft can propose for staff approval. An order-change request can be discussed and drafted here, but a free-text instruction does not execute the change. Use the existing guarded order tools; structured private action previews are the next stage. Task outcomes are factual staff records, not payment-provider or courier proof.

19 new database lifecycle checks passed, covering no customer effects from drafting, scoped/revocable guidance, replay idempotency, new-message and order-change staleness, simultaneous duplicate sends, uncertain provider results, handback without old-message replay, assignment/role/channel checks, expired windows/opt-out, independent usage accounting, task outcomes, schema rejection of commercial actions, draft expiry, ordinary read receipts, and trusted order-amount rendering. Another 143 focused existing backend regressions and 38 offline subscription-worker checks passed. Four no-send Astra scenarios covered concise Hindi location, unverified payment claims, closing acknowledgements and requested service changes. These are bounded acceptance cases, not a live conversion benchmark.

15 synthetic browser checks passed, including private input isolation, explicit send confirmation, task outcome, guidance, handback, stale/read-only states, desktop/mobile and Escape dismissal. The production build and new-panel lint passed. Existing build warnings concern CSS import order, browser data freshness and bundle size. Live authenticated reads verified the new panel on desktop/mobile with no page errors, failed Mira reads or horizontal overflow. Verification blocked write requests and WebSockets; it did not contact a customer, pause a live chat or change an order. The production collaboration table was still empty at verification.

Migration `pilot_collaboration_001` was verified against a copy of the production schema before rollout. Backend, queue-worker, scheduler and dashboard release images are tagged `carboncraft-collaboration-backend:20261001`, `carboncraft-collaboration-queue-worker:20261001` (also used for scheduler), and `carboncraft-collaboration-dashboard:20261001`. All eleven backend release file hashes and installed subscription-worker source were checked. Both subscription workers and affected containers are healthy.

Rollback images are `carboncraft-before-collaboration-backend:20261001`, `carboncraft-before-collaboration-queue-worker:20261001`, `carboncraft-before-collaboration-scheduler:20261001` and `carboncraft-before-collaboration-dashboard:20261001`. Restore their service tags and the private `worker.before.py`, restart using the saved committed compose file, and retain the additive tables. Do not restore the database backup over new orders merely to undo this UI. The backup is disaster-recovery evidence. Source rollback is checkpoint `64b7ca5`; leave unrelated Remora/website work untouched.

The panel bounds history to recent activity and forty task records; the existing broader desk remains available for older history. Delivery uncertainty stays visible and requires technical investigation before autonomous continuation; no self-service assertion changes it into provider-confirmed delivery. A private draft does not currently attach new media. Corrections remain chat-specific until separately reviewed for promotion to business-wide rules.
