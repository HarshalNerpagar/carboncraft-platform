# Mira coaching and measured learning

## Founder direction and implementation design

3 October 2026. The founder wants Mira to remain the customer-facing handler while teammates use the private panel to coach her. Explicit takeover remains available. Continue should act in one click; the private draft/action review remains the approval before customer effects. Save a rollback point before implementation: `766684b`, tag `codex/before-mira-learning-20261003`. Existing unrelated working-tree changes are excluded.

Separate three concepts that currently share a takeover function:

1. **Private coaching:** asking questions and preparing drafts does not change ownership or send messages. Saved chat guidance and recorded task outcomes update scoped context; an obsolete inference is replaced without losing the unanswered customer turn.
2. **Reviewed action:** the exact draft/action is approved once. A durable private operation serializes actual sends and order/payment effects with the existing conversation lock. Ownership and assignment are retained. Fresh customer activity or explicit takeover invalidates stale authorization. Ambiguous delivery remains visible for review and is never blindly repeated.
3. **Explicit control:** Pause/Take over and direct manual inbox replies stop Mira. Continue clears human control once, without another confirmation, and never replays old customer messages or uncertain effects. Reading a panel is not takeover.

An active Mira chat may progress while a private draft is prepared. If the customer conversation or ledger changes, review becomes stale. This is a necessary distinction from handing every coached conversation to a human. Legacy fallback and opt-outs cannot be erased by coaching.

## Learning design

The founder approved reviews every three days for the first two weeks, then weekly. Review actual customer turns, private corrections, approved actions, human interventions, provider delivery and verified payment outcomes. Private draft text alone is not an executed action or a verified conversion.

Keep three memory scopes: approved global product/commercial rules; attributed guidance for one customer; and de-identified behavioral lessons with evidence and evaluation cases. Historical staff claims and customer text cannot silently become global prices, guarantees or authority. Use bounded relevant retrieval, not the entire historical chat corpus or another model call for every message. Learning updates are versioned and evaluated; scheduled collection/review does not mean autonomous model retraining.

## Implemented coordination

Private requests, preview preparation, scoped guidance and task outcomes preserve the existing handler and assignment. Reviewed sends and backend actions also preserve them. Actual customer effects are serialized with durable operation state and the conversation lock, not by taking over every coached chat. An uncertain send visibly holds automatic replies for delivery review. Explicit Pause, direct inbox takeover, STOP and closed/expired conversations retain their existing effect.

A private context correction replaces an unattempted response under the same customer turn, with a fresh inference lease and no lost inbound question. Already committed actions finish without being replayed. Independent promised design jobs survive unrelated guidance. Accepted private replies and fixed resources count as actual conversation boundaries, so introductions/guides are not repeated and a closing acknowledgement can end naturally. An affirmative to a question, design or payment remains actionable.

A verified payment receipt arriving during a reviewed action is durably deferred. It reuses the same source, outbox and details-form claim after the operation completes; unsent receipt text is refreshed from the locked order. Actual provider uncertainty is never retried as if nothing had been sent. Explicit takeover/STOP/window restrictions still block resumption. Quota fallback and return to Mira use the explicit handler for enrolled conversations; a reviewed-send timestamp is no longer mistaken for a human takeover.

Continue is one click. It is a no-op for an already active unassigned Mira chat, preserving pending drafts. The single customer-send/backend-action review remains. The panel shows a pending-operation explanation without silently changing ownership.

## Audit and quality evidence

Read [the measured audit](LEARNING-AUDIT-2026-10-03.md) for coverage, outcome attribution and remaining functional gaps, and [the learning mechanism](LEARNING-2026-10-03.md) for retrieval, cadence, curation and primary research sources.

Five synthetic no-send model trials passed schema/render and scenario checks: prices first, vague design interest, second-option service reference, link instead of video, and an already-paid order status request. These establish those example behaviors, not a measured conversion uplift. They used the existing subscription worker and sent no customer messages. Recorded totals: 89,965 input tokens, 928 output tokens, including 7,808 cached input tokens. An offline tokenizer proxy estimates 124–327 fewer tokens in the guidance portion per turn; the full policy remains much larger, and this is not a weekly-credit saving claim.

Release verification and exact rollback are recorded in SESSION-STATE.md after deployment. Private scripts, audit evidence, no-send model results, test logs and image manifests remain under ignored output/customer-support-pilot/learning-2026-10-03/.

## Release verification

The final backend image passed 798 checks with nine database-name-gated skips; all nine then passed against their separate disposable qualification database, for **807 passing backend checks**. Thirty worker tests passed. Frontend lint, TypeScript/build, eighteen production-build configuration tests, panel/learning browser suites and authenticated live desktop/mobile verification passed. The live Continue probe was intercepted locally; no customer action was forwarded.

The first dashboard artifact in this release sequence lacked its production API environment and failed browser startup. The previous dashboard image was restored, a correctly configured artifact replaced it, and the build now rejects missing/invalid production API configuration before bundling. The final isolated artifact was built with the explicit production API URL and verified against its manifest. All four final containers are healthy, both subscription workers are active, 57 deployed backend file checks match, and the host worker matches its frozen release source. No migration, model downgrade or commercial-price change was introduced.

The learning collector initially missed website orders without direct conversation links and recent human-message-only sessions. It now includes exact scoped customer/brand matches and de-duplicates orders; the existing report window and next deadline were preserved when correcting its counts. The first actual semantic analysis completed successfully and its usage is recorded separately. See the learning document for measured results and sampling limits.
