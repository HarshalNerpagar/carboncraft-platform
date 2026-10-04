# Reference-aware Mira design and usable private drafts

## Diagnosed causes

The private planner saw conversation images but passed only a short description and finish to the image worker. The worker attached one blank, always requested a front/back concept, prohibited bank logos even when the request required decorative reference branding, and did not load the full design skill. The reported conversion therefore lost the reference and produced a gold mockup instead of black-on-white artwork.

The separate pricing incident was a capability-contract gap. Staff supplied a specific customised AMEX price, but private drafts could only render fixed catalogue/ledger placeholders. Prior private AI answers repeated this limitation; history omitted design entries and original price-source identity. The final draft was empty despite an explicit request for a reply.

## Implemented mechanism

1. Private planning receives recent staff requests, prior drafts, preview availability and reference-message IDs. Earlier AI answers are fallible evidence, not instructions about current capabilities.
2. The model selects `mockup` or `engraving_artwork`, a finish, up to three actual message/preview references and a complete brief up to 4,000 characters. Conversion requires a source. New text-only concepts remain supported. New reference fields default safely for old queued jobs.
3. The backend restricts selections to references available in that private turn and the same conversation/session. It pins source identity and image hashes; changed or missing assets fail explicitly instead of silently substituting artwork. Local files retain pixels up to 4096 per axis, strip metadata and use lossless PNG where the bounded payload permits; large inputs use quality-95 JPEG, with no claim of byte-identical transfer.
4. The dedicated worker receives actual image bytes plus the selected CarbonCraft skill documents and original approved blank for mockups. Engraving gets the source, no mandatory blank/back/chip rendering. Generation uses medium reasoning, ordinary chat remains unchanged. No paid API fallback or unrestricted filesystem/backend access is added.
5. A separate read-only visual review sees source and output. Fundamental format/design errors are rejected. Useful private proofs with cleanup findings remain visible for staff review with findings in the panel. Customer-autonomous generation does not send a preview with review findings. No regeneration loop spends repeatedly. The check is fallible and never certifies physical manufacturing.
6. Private text drafts can bind up to four price slots to exact staff-authored amounts and source entry IDs in the same chat. Model answers and customer claims cannot supply these amounts. This prepares reviewed text only; it does not change global rules, order totals, payment amounts, or certify money received. Existing commercial/order/payment gates remain in force.
7. Existing explicit Review & send remains the delivery boundary. Private instruction alone does not claim a send. Ownership, new messages, stale content, messaging windows and durable duplicate/uncertain-send handling remain enforced.

## Scope and limitations

The reference selector, expanded brief and engraving deliverable are implemented in the private panel. The customer-autonomous design contract remains text-concept based, now using the shared skill-aware generator and visual review; it does not acquire arbitrary reference selection or production authority. Extending that public contract is a separate measured change.

Custom staff-priced replies are not a new custom-payment calculator. A nonstandard payment/order still needs an implemented reviewed business action. Staff must review whether a quoted price source is the latest applicable instruction; exact numeric/source validation cannot establish all commercial meaning. Private history is bounded to twelve entries, so old special terms should be retained as active chat guidance rather than assumed to be permanent policy.

The generated reference conversion retains the principal design but can reconstruct details. A visual check caught an extra outer outline in the test proof; this is surfaced for cleanup, not hidden or described as production-ready. Source originals, generated files, prompts, skill hashes, source hashes and visual checks are retained privately.

## Validation and release

Rollback checkpoint: `4dbbf1d`. Unrelated print/website work is excluded; its pre-existing tracked diff is saved privately. No database migration or dashboard bundle change is required. Existing panel renders the generated image, editable caption, actual draft and visual findings.

Disposable-database tests cover high-resolution reference transport, foreign/missing/changed references, source-backed prices, no generation/send side effects during drafting, duplicate sends, revoked access, stale chat context, expired leases, warnings and rejected output. Real no-send model replays of the reported conversation produced the correct customer price draft and selected the actual reference with engraving mode. A real image generation used that source; a separate vision review inspected the output. Test artifacts and usage are under `output/customer-support-pilot/design-workflow-2026-10-04/` and dedicated worker verification storage, never Git.

Production rollout status and exact rollback images are recorded in SESSION-STATE after verification. No old request or customer send is replayed by the rollout.
