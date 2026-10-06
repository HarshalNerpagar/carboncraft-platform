# Explicit Mira handback after fallback — 6 October 2026

## Diagnosis

The reported chat entered the deterministic fallback during an earlier subscription usage limit. The customer then selected the fallback's human-help option. On the next inbound, `restore_on_inbound` changed the pilot session to human/paused but retained `subscription_usage_fallback` and an old automatic handback policy. The frontend interpreted the combination as blocked and disabled Continue, except for one unrelated historical schema-error recovery case. Its label showed the stale policy reason “automatic”. A reviewed private draft sent successfully but deliberately retained its handler.

The runtime had a fresh ready heartbeat during investigation. The limitation was the handback state and UI contract, not missing model capacity at that time. A customer-requested human handoff should not be automatically overridden, but it must remain possible for an authorised teammate to explicitly delegate back to Mira.

## Correction

- `continuation_blocker` supplies the same current-state decision to overview and the locked Continue executor. The frontend consumes `continue_available` and displays `continue_blocked_reason` when unavailable. Older-server compatibility remains.
- Explicit Continue can leave historical fallback/human handoffs after a fresh runtime heartbeat, without another dashboard or extra confirmation. Current opt-outs, closed chats, unavailable runtime, unreviewed effects and uncertain public/private/manual/fallback sends retain specific explanations.
- Fallback-to-human transitions record the actual human request/ownership reason. An operational pause displays its error rather than an older automatic-policy label.
- Execution reselects the newest customer message, replacing obsolete pending pointers. A sent private answer or source-bound delivered fallback FAQ prevents duplicate replies. Introductory media/menu/handoff notices do not falsely mark a substantive question answered.
- A quota-interrupted inference can be freshly prepared when its stored run proves that no commercial or send effects occurred. Pending legacy messages are cancelled under the shared conversation lock before Mira takes ownership. Unknown delivery is never replayed.

No global automatic takeover or historical bulk replay is added. Private drafting and sending retain ownership; Continue remains the explicit delegation action.

## Verification and release

Checkpoint `62465ec`. Regression coverage includes original human/legacy states, answered versus unanswered messages, stale pending pointers, actual mid-run quota records, source-bound fallback FAQ versus welcome media, stale heartbeat, current quota/authentication, opt-out, closed conversations, uncertain sends, incomplete payments, a changed send result between overview and execution, and disabled auto-handback feature flag.

The final image passed the 25 new continuation cases; 99 existing handback/fallback/collaboration/link cases passed on the same image. The initial new test fixture needed an explicit parent-row flush, and two assertions were narrowed to the blocked human case; these were test-fixture corrections. Mocked desktop/mobile handback checks, TypeScript, targeted lint and the production build passed. Immutable-image schema and durable checkout contracts pass read-only.

Exact deployment, live verification and reported-chat recovery are recorded in SESSION-STATE. Private evidence is in `output/customer-support-pilot/continue-recovery-2026-10-06/`. The release overlays only three backend modules and the dashboard on the current verified image, preserving checkout/journey and prior Mira recovery. Use the saved immutable rollback override; preserve chat and audit history.
