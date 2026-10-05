# Mira engineering and task recovery

Founder direction, 5 October 2026: Mira should investigate and build missing capabilities without requiring the founder to open a separate Codex task each time. Existing draft-first customer actions and critical payment/identity checks remain applicable. Rollback checkpoint: `79069a0`, tag `codex/before-mira-engineering-20261005`. Deployment and verification status belong in SESSION-STATE.

## Diagnosis

The conversational worker is deliberately tool-free and receives a finite operation schema. Its eight registered staff operations can perform real work, but it cannot inspect the repository, change a schema/handler, or test a new capability. Granting permission in prose cannot create an absent operation. Previously `capability_missing` only saved a private explanation.

## Implemented mechanism

```
Authenticated administrator instruction
  -> existing capability: normal private preparation/review
  -> missing capability: durable engineering state on the same instruction
     -> source inspection -> isolated patch -> disposable tests
     -> unchanged regression suite -> independent code review
     -> routine fix: automatic release / critical change: exact patch review
     -> source/image checks -> code commit -> release -> health/hash verification
     -> fresh preparation of the original instruction
```

The API owns durable job/lease state in the existing staff-entry journal. No database migration is required. Engineering has a separate bearer credential, inaccessible to the conversational model. Only active administrators' private instructions commission code. A genuinely missing capability queues immediately; repeated private preparation failures in the same stage can also commission diagnosis. Customer messages, one provider timeout, one image-quality rejection, and uncertain sends do not independently authorize code changes. Historical failures are not bulk replayed.

The engineering supervisor reads a committed source snapshot. Its model can request bounded source reads/searches, exact replacements, new Python files, and named test files. The model itself has no shell, Docker access, production credential or network tool. Subscription inference runs as the existing unprivileged Mira user. Model-written code executes only inside a non-root container with an immutable root filesystem, no production mounts/credentials and an internal Docker network containing a disposable PostgreSQL instance. Trusted baseline tests are mounted read-only. Candidate code never executes as host Python or host shell.

The supervisor independently reruns conversation, order, contact-link and payment regressions, as well as the candidate's tests. A separate model reviews the exact diff. One correction cycle can repair failed tests or review findings. Failed work keeps its patch, diagnosis and original request. It cannot declare itself deployed.

The trusted publisher checks the exact patch identity, committed baseline, live images, deployed source, current configuration and affected working-tree paths. It preserves unrelated local work. It creates an implementation commit, records previous image identities, overlays only changed application files, drains current Mira work, deploys the API/queue/scheduler, and verifies service health and changed-file hashes. A failed rollout restores previous images. An interrupted deployment is marked for reconciliation rather than automatically deploying twice. Deployment locks, drift detection and journaling prevent silent replacement of concurrent work.

## Autonomy and boundaries

- Mira can independently diagnose, implement and test **backend Mira Python service changes and their tests**, including preparing additions to the private operational API.
- Routine changes to existing noncritical helpers may publish automatically after all checks and independent review.
- Payment/receipt/identity/permission code, shared policy/runtime changes, and new executable capabilities are prepared as an exact, tested release for administrator review in the same panel. This is a review of concrete work, not a request to explain the issue again.
- The first release does **not** autonomously modify frontend code, database schemas, dependencies, infrastructure, external account permissions, secrets or its own supervisor. When one of these is necessary, the result identifies that dependency. It must not claim universal self-development or a completed capability for those cases.
- The original instruction is automatically prepared again with current chat/order state after a deployment or verified discovery that the capability already exists. No customer message, payment, receipt confirmation or identity change is replayed. Normal action review still applies.
- Private engineering never changes the conversation handler. Staff can cancel queued/building work; once deployment starts, the publisher must finish verification or rollback first.

This separation gives Mira a real coding loop while keeping business effects under the existing audited operational mechanism. A model's claim that a patch is routine cannot lower the publisher's critical-code classification.

## Limits, observability and operation

One engineering job runs globally at a time. Initial limit: three newly started jobs per rolling day; queued work remains visible when the budget is used. Each attempt has bounded inference steps, one correction cycle and a 40-minute budget. Build leases can recover once after interruption. A request that fails again after engineering cannot recursively commission itself forever. Conversation and image workers remain separate.

Installed supervisor: `carboncraft-mira-engineering.service`. Private configuration: `/etc/carboncraft/mira-engineering.json`; state/artifacts: `/var/lib/carboncraft-engineering/<entry-id>/`. Code lives under `customer-pilot/engineering_*.py`; backend state under `customer_pilot_engineering.py`; the panel displays concise progress and expandable changed files/test evidence. Subscription usage is recorded per engineering job in private `usage.jsonl`; it is not yet merged into the existing customer-run usage dashboard.

Disable new claims with the `engineering_enabled` pilot setting. Stop the supervisor to pause engineering. Do not stop it mid-deployment without checking its release journal. Recover interrupted releases by comparing the recorded old/new images and deployed hashes, then update the original job; do not replay its business action. Source rollback preserves all customer/receipt/audit records.

Private implementation and test evidence: `output/customer-support-pilot/engineering-2026-10-05/`. No production customer messages are part of the engineering test suite.
