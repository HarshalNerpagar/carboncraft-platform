# Mira operational recovery — 6 October 2026

## Findings

The reported payment task was a valid acceptance of a staff-sent payment question after Mira's original structured quote. The model selected the complete customer burst and unchanged quote correctly. The gateway incorrectly required acceptance to target the original price message. It returned a specific internal reason, but the private executor replaced it with a generic business-information label. Repeating the request could not change that deterministic outcome.

The private panel's “Continue this request” only populated a composer; it did not submit a new preparation. Multiple attempts appeared as separate unresolved business issues.

A read-only 24-hour audit found 455 successful sends, 59 intentional silent completions, two final metadata-schema failures, one payment-decision failure and one quota fallback. Recorded retry histories also contained six metadata-schema failures, two consent/offer failures and three model timeouts. The metadata validator rejected a six-digit delivery PIN as a bank credential in non-executable notes, abandoning otherwise useful responses.

A separate engineering task failed before creating its repository snapshot: the systemd service's protected home hid root's Git trust configuration for the deploy-owned repository. Reproducing the command inside that service's mount namespace confirmed Git's ownership rejection. The exception handler then tried to JSON-serialize subprocess bytes and raised TypeError, so the task expired twice without an actionable report.

Two engineering requests exposed a genuine capability mismatch: public Mira could attach approved catalogue samples, while private Mira only had fixed guide/AMEX resources and new image generation. Sending an existing sample or reusing an already-generated private preview should not commission code.

## Mechanism

- Mira interprets customer intent, including natural acceptance and intervening staff messages. The payment decision references both the disclosed commercial quote and the actual payment question. The gateway verifies identities, chronology, unchanged amounts, the complete customer burst and current order/payment state. A model-selected question must be in the reviewed same-chat seller messages and precede the acceptance.
- Recoverable payment binding and private schema/rendering/attachment preparation failures receive one automatic fresh-context repair on the same private entry. The correction receives structured reason/field information. No sending or order effects occur during this retry. A customer refusal or a genuinely missing commercial fact remains a business decision, not a software exception to ignore.
- Internal summaries, lead annotations and task notes minimise credential-like data instead of aborting the full action. Explicitly labelled six-digit delivery/shipping/postal PINs are recognised as postal information; bare/card PINs, CVVs and OTPs remain excluded from replies.
- The private panel retrieves from the shared approved sample/design registry. Existing private previews stay scoped to the same chat and retain exact bytes and visible review warnings. Approval sends the actual attachment through the existing durable transport, with duplicate/uncertain-delivery protection.
- Retry preparation submits immediately, displays the queued result and preserves unsent text. Add information opens and focuses the composer. Only the newest identical instruction appears in attention cards; historical attempts remain in the timeline. Existing review before customer effects is retained.
- Engineering Git trust is scoped to the configured repository, independent of home configuration. Failure journals record safe categories and exit codes, never raw subprocess output. Terminal outcomes are saved and transport reporting retries are bounded. Interrupted snapshots use fresh workspaces. Engineering releases run both host-owned release contracts against the immutable image before switching services.

This is a separation of model judgment from transactional integrity, not unrestricted database or shell access. Amount calculation, verified receipts, recipient scope and duplicate-send checks remain authoritative. Provider outages, quota exhaustion and genuinely unsupported requests can still fail; no claim of universal failure elimination is made.

## Validation and release

Checkpoint before edits: `f73b4ca`. The initial payment/policy suite passed 155 tests; attachment/collaboration regression passed 76; the final scoped image passed 103 policy, private recovery, attachment, payment and design tests after the last changes. The isolated suites use synthetic customers/providers. Sixteen engineering supervisor/release tests passed. A real repository snapshot inside the running engineering service's mount namespace copied 548 files without claiming or executing any job.

Four model-only conversation replays correctly distinguished acceptance of the staff QR question, customer-side acceptance, a yes to a design question, and later refusal. The acceptance cases referenced the actual staff question and all three customer messages; the latter cases did not prepare payment. No replay connected to the customer transport.

Five mocked desktop/mobile browser scenarios and 18 dashboard configuration checks passed. Production frontend build and targeted lint passed. Required immutable-image schema and durable checkout contracts passed read-only. Production cutover completed at 14:04 IST. Authenticated desktop/mobile checks confirm both recovered requests are ready, the original sample loads, obsolete duplicate attention cards are absent, and orders/handlers are unchanged. No customer mutations were forwarded. Exact images, hashes, recovery and rollback are recorded in SESSION-STATE.

Private transcripts, replay inputs/results, hashes, release snapshots and runtime evidence are under `output/customer-support-pilot/qr-consent-recovery-2026-10-06/`, outside Git. The reported customer subsequently paid through the team; recovery must use current order state and must not issue a duplicate advance request.
