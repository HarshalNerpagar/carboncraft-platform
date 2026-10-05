# Public preview references and recovery — 5 October 2026

Deployed at **07:37 IST**. This repairs the customer-facing preview path; the earlier private-panel reference workflow remains available. Implementation commits `3ac77c3` and `33400ed`. Checkpoint `dc7e033`, tag `codex/before-public-preview-repair-20261005`.

## Measured cause

The reported customer supplied a second seated portrait and requested a black/gold Sultan concept using an earlier preview as the style reference. The public planner queued a real design job and identified the source images in its brief. The backend nevertheless handed only the brief and finish to the image worker. The generation archive recorded **zero reference images**. Visual review correctly rejected the result because it could not verify the requested portrait against the absent reference.

The rejected job then stopped with an internal design task. There was no bounded regeneration or customer outcome. A separate turn-completion rule treated any design request as a pending approval, so the customer's first acknowledgement triggered another “preparing” reply. These were transport, recovery and conversation-state failures, not evidence that the requested design was impossible.

## Mechanism

- Public design requests carry exact same-conversation reference message IDs and a structured front/back layout. References are validated before an acknowledgement is committed. The shared reference resolver transports the actual pixels, source identity, dimensions and hash to generation and review.
- Older queued briefs with exact message UUIDs remain compatible. Labels such as `image_1` without an identifiable source trigger bounded inference recovery instead of a fabricated portrait. A changed reference creates replacement work even when the brief is unchanged.
- The existing durable job records attempt count, reference provenance and failure history in its source run. Known generation, timeout, expired-lease and visual-review failures receive at most **one correction retry**, with the actual review findings. Public attempt archives preserve each result separately.
- Exhausted or unusable-source jobs retain an actionable internal task and queue one truthful customer update through the existing outbox. Mira remains available for other help. Delivery still respects the messaging window, conversation ownership and current scope.
- Successful output clears the active error while preserving failure history. Delivery is reconciled through the normal outbox; uncertain sends are not regenerated or replayed. Late callbacks cannot overwrite replacement work.
- A “preview is preparing” acknowledgement alone is not a pending customer approval. A simple “Okay” can finish quietly; a delivered design awaiting selection remains distinct.

The capability description now advertises reference-guided previews without promising pixel-exact reproduction. Visual checks still reject material errors, and final manufacturing approval remains separate from a generated concept.

## Verification and incident recovery

**220 backend checks passed**, covering public/private design flows, collaboration, context, follow-ups, inference recovery and turn completion. **50 worker checks passed.** After a final error-state cleanup, the 22 public preview/recovery checks passed again on the exact deployed image. Existing deprecation warnings remain. No schema migration was required.

An actual subscription-model trial selected the correct two structured reference IDs and validated against the release schema. Actual image generation used the new seated portrait, the earlier Sultan style and the approved blank. Visual review returned no issues; the output was also inspected against both source images.

The reported failed request was recovered individually after rechecking unchanged customer context, current Mira ownership, open window, exact source hashes and absence of newer or delivered work. The verified image entered the ordinary delivery queue. WhatsApp confirmed delivery at **07:38:40 IST**. Only the matching failed-preview task was resolved with delivery evidence. The separate card-renewal question, orders, payments and handler were unchanged. **Do not replay this recovery on resume.**

## Production and rollback

Backend, queue worker and scheduler use `carboncraft-public-preview-backend:20261005`, image `sha256:5fc003ced2509a535e6a33ab05a599a125b571d74702266ef272599743aef5bd`. All four scoped backend file hashes match across the three healthy services. Both Mira host services are active, and the installed design-worker hash matches the release. Ordinary customer work continued after restart. Dashboard, commercial configuration and schema were unchanged.

Rollback images are `carboncraft-before-public-preview-{backend,queue-worker,scheduler}:20261005`, based on the preceding private-panel reliability release. Restore those through the saved compose override and restore the saved host design worker. Preserve customer messages, job recovery metadata and verified delivery history. Rollback is not authorization to resend a preview.

Private audit, actual-model/image replay, test logs, release/rollback manifests, worker backup and delivery evidence are under ignored `output/customer-support-pilot/public-preview-2026-10-05/` and service-owned `/var/lib/carboncraft-pilot/public-preview-replay/`. Customer portraits, transcripts and identifiers are not committed. Unrelated printer/courier/site changes were excluded from the release.
