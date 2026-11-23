# Mira payment invitation continuity — 3 November 2026

Founder-authorized correction to repeated QR permission questions. This is an invitation issue, not evidence of duplicate QR delivery. No customer identity or transcript is retained here.

## Diagnosis and behavior

Three reported owner-brain turns changed self-transfer to full service, then added pickup. Every turn proposed an invitation; none had bound payment consent or an actual QR send. The sales policy encouraged another close after each settled choice. The previous completion guard only stopped repeated invitations for an identical quote, so service/pickup changes bypassed it.

Both brains now receive `payment_invitation_context`, derived from actual sent run/outbound/message evidence and the existing `_payment_offer` marker. It persists beyond the visible history and follows existing session/context-reset scope. Failed or unsent invitations do not count unless delivery/read evidence supersedes failure.

Answer the current question. Changing service, pickup or price requires current quote disclosure, not another QR/proceed question. A complete answer may end without a question. The completion gateway refuses a second unbound formal invitation even on changed terms and gives targeted recovery feedback. Valid payment decisions are still validated first: explicit requests after revised disclosed terms work; a bare acknowledgement of a price is not consent. Consent, pricing, paid-order, duplicate-request and resend protections are unchanged. No schema migration, provider/model/rollout change, or historical-chat resumption is part of this fix.

The new customer checkout rule is excluded from the private/staff policy. Owner policy version: `owner-brain-20261103a`. This is not a promise that arbitrary unmarked model prose can never repeat; semantic guidance is backed by the structured invitation guard, not an English keyword filter.

## Verification

- Targeted PostgreSQL regression run: 312 passed, including 14 new invitation cases.
- Final full suite: 3,404 passed, 0 failed, 30 optional-fixture skips across 155 files, 516 seconds. Disposable databases and mocked sending/payment providers only.
- Eight synthetic no-send model generations completed: six follow-up replies without renewed invitations; two explicit QR requests selected the current quote's payment decision without another permission question. One paired case contained contradictory previous service terms and corrected them without another close. These samples do not establish production conversion lift.
- Intentional policy fingerprint and refusal-text checkpoints were refreshed, with schema/situational fingerprints preserved. The guide-specific raw policy checkpoint is 60,000 bytes (actual 59,913, previously 58,452); real worker caps and full-prompt/argv compaction budgets are unchanged.
- External Opus design review was unavailable because that provider was rate-limited; no independent review is claimed.

## Release procedure

Use the standard immutable per-service overlay on each current image, shared release lock, full Python-file hash comparison, health check and automatic rollback. The temporary invocation copy under `/root/mira-qr-invitation-20261103/candidate/` suppresses automatic Git tagging/pushing, runs all four read-only validators against every service candidate, and refuses stale cutover if an image changed during preparation. The tracked release script is unchanged.

Backups and test/replay/release logs: `/root/mira-qr-invitation-20261103/`. Synthetic model outputs: `/var/lib/carboncraft-pilot/qr-invitation-20261103/`. No test messages or payable requests were sent to production customers. No Git commit, branch, tag or push was made; source/test changes remain intentionally uncommitted.

## Verified release outcome

**LIVE at 2026-11-03 14:39:22 IST**, release exit code 0. Manifest: `/opt/carboncraft/output/releases/20261103-143555-mira-qr-invitation.json`. Backend, scheduler and queue-worker are healthy; API health returns 200. All 306 canonical Python source files match in every service container; two pre-existing extra files per base image are preserved. All four read-only validators passed for each candidate image. Candidate service/test hashes were unchanged after testing.

Runtime image digests after release:

- Backend: `sha256:51c2d2134b8cec8ffc47258da77acdbfa778fb2a75d636ac4c5dbf08b0c5a201`.
- Scheduler: `sha256:1d72872f0c04823250dc263a81be39976acbcdd6620330d392de6ccbe52d06be`.
- Queue-worker: `sha256:da45c9d4f0e8eee0ecba4d4e57147c7a62f667f0cfdce9150881764e4949e84f`.

Early read-only, count-only observation: 57 sent runs, 13 cancelled, 5 queued, 2 running, 5 other statuses; 0 `existing_offer_requires_decision` audit events. These counts do not establish production conversation quality or conversion improvement. Backend logs included two `starlette.requests.ClientDisconnect` exceptions with related exception-group entries in unchanged WhatsApp webhook request-body handling; no invitation/Mira frames were observed. Scheduler/queue-worker had no observed error/traceback lines in that check. No pre-release baseline is claimed; unrelated inbound handling was not modified.

Rollback from `/opt/carboncraft`:

```sh
scripts/release-backend.sh --rollback output/releases/20261103-143555-mira-qr-invitation.json
```

The manifest retains all three original immutable image digests. Runtime rollback does not restore checked-out source: reconcile only the relevant files before a later release while preserving concurrent work. The historical owner-brain 24-hour alarm is separate and was not run as part of this fix.
