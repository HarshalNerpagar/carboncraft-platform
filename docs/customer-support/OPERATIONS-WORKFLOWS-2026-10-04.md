# Mira operational workflows

Founder authorised implementation on 4 October 2026. Rollback checkpoint: `7525c84`.

## Diagnosis

The private panel had four executable business commands. A staff-confirmed receipt without an existing order could not proceed because order creation was absent from that contract. Adding another conversational model would not supply that missing command. Staff-edited sent drafts were also absent from private history. Partial notification failures had no safe recovery action.

## Mechanism

Use one server-owned capability registry and typed proposals. The current private model prepares a proposal using same-conversation staff instructions, sent approvals and live order records. A review displays commercial terms, actual received amount, before/after values and notification steps. One approval invokes the service, preserving the current chat handler.

```mermaid
flowchart LR
    A[Staff instruction + chat + live records] --> B[Mira proposes a supported operation]
    B --> C[Review exact terms and effects]
    B --> D[Record missing information or capability]
    C --> E[Atomic order + receipt + audit]
    E --> F[Durable notification steps]
    F --> G[Completed or explicit recovery]
    G -->|Retry only known unsent steps| F
```

This release adds order creation, combined order creation plus verified manual advance, and pre-production order-term updates. Existing payment requests, receipts, pickup and details-form commands remain available. Creation checks current customer/brand orders and can reuse a specified matching unpaid order. Prices in these staff operations are explicit reviewed commercial decisions, not new public pricing rules. Bulk negotiations remain with the team.

Order, receipt, audit and pending notification intents share one database transaction. Bank reference deduplication and conversation/order locks prevent repeated credit and duplicate execution. Notifications run only after commit. A safe retry sends only definitively unattempted/rejected steps, retaining completed steps. Ambiguous provider outcomes require delivery reconciliation and cannot be blindly resent. Recovery never repeats ledger writes.

Missing information and missing capabilities are separate recorded outcomes, visible privately. Unsupported work is a capability request for engineering, not permission for a customer-facing process to rewrite or deploy its own production code. Capabilities are added by registering a typed handler and regression tests. No additional model is needed on routine turns.

## Boundaries and verification

Receipt verification remains an explicit admin attestation of actual bank receipt plus reference. Customer screenshots alone are not verified payments. Review must use actual received paise; no silent rounding. New-order and commercial-term decisions require an admin review. Existing customer/brand scope, verified ledgers, later-stage fulfilment and human-only chat holds remain authoritative. Preparing or executing a staff task never silently resumes a human-held chat.

Internal order operations can save records outside the customer messaging window. Their notifications stay blocked until messaging is permitted and a team member explicitly retries. This removes a messaging prerequisite from unrelated backend work. Existing media generation, videos, samples and catalogue delivery keep their dedicated execution paths.

The first order-term handler supports CarbonCraft India orders before production; orders with item-level pricing or unresolved provider attempts require reconciliation. This release does not add arbitrary SQL, automatic refunds, live courier booking, self-granted credentials or self-deployment. A future engineering worker can consume the recorded capability requests, implement a handler in isolation, test it and ship it through the release process. No such worker is claimed to run in this release.

Target verification: no-send proposal generation, atomic create/receipt, existing-order reuse, concurrent approval, cross-customer isolation, changed terms, duplicate reference, insufficient receipt, exact decimals, human ownership, partial notification recovery, unknown delivery, and panel review against the exact production build.

Verification completed: 117 real-PostgreSQL checks in a disposable database with synthetic providers; 116 desktop/mobile browser checks with all customer mutations mocked; successful TypeScript/production build. A read-only replay of the reported incident through the actual subscription model returned `create_paid_order`, selected the sent staff-approved terms, preserved the screenshot discrepancy as a review note and passed the backend preview against live read-only records. It created no order and sent no customer message. The final private policy was shortened to offset the new operations contract; routine turns still use one model call.

Only API and dashboard need rollout. The host inference worker consumes the new schema from the API without a new worker release. No database migration. Exact image references, source hashes, rollback compose, replay evidence and screenshots stay under ignored `output/customer-support-pilot/operations-2026-10-04/`.
