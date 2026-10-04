# Private preparation and operational blockers — 5 October 2026

## Evidence and scope

Founder reported a catalogue request becoming stale, a personalised black/gold preview being rejected, and an explicit `Rs.1000` service instruction failing price validation. The follow-up direction is to remove noncritical restrictions and preserve Mira's ability to reason and act. Draft-first review remains approved; receipt verification remains manual.

Read-only two-day audit found 110 private entries: 52 sent, 29 recorded, 19 stale, 4 failed, 3 ready and 3 completed. The four failures were two historical arithmetic failures (already repaired), the reported visual check and the reported literal-price parser failure. These counts are not a conversion or overall accuracy metric. Not all stale entries were caused by the same event.

Inspected the private lifecycle, heartbeat cancellation, reference transport, generator/reviewer, text/price contracts, approved media, backend operations, receipt execution, payment preparation, handback and UI controls. Private evidence and output stay under ignored `output/customer-support-pilot/private-panel-reliability-2026-10-05/`.

## Confirmed causes and changes

| Check | Why it blocked useful work | Resulting behavior |
|---|---|---|
| Currency spelling | Numeric boundaries rejected `Rs.1000` even though staff supplied the exact amount | Recognise normal Rs/INR/rupee forms; retain exact decimals and same-chat price authority |
| Whole-chat freshness before/during private inference | Any public turn could cancel private work while Mira was intentionally left active | Queued work loads current context; private work finishes despite later conversation changes; completed results remain reviewable |
| New private request and handler changes | Cancelled queued/running/ready drafts indiscriminately | Independent work survives; new instructions invalidate send review without deleting results or worker leases |
| Mockup layout | Generator required paired front/back, planner wrote front-only, reviewer rejected the required back | One structured `mockup_layout` contract used by generation and review; front/back default, front-only for explicit staff requests |
| Rejected private image | Actual output and specific review issues were discarded from the panel | Keep the image privately with correction reasons and a refinement action; materially rejected output remains unsendable |
| Expired messaging window in panel | Disabled private review/refinement as well as customer sending | Private work stays available; sending observes the existing messaging window |
| Tone blacklist | Words such as “bhai” caused complete validation failure, including quoted customer language | Tone remains model guidance, not an execution failure |
| High-resolution reference transport | A usable photo larger than the bridge budget was rejected after one compression attempt | Adapt resolution/quality within the existing bounded payload; preserve aspect ratio and actual reference provenance |

A stale ordinary draft, catalogue/video attachment or image can be kept after explicit review of the current chat. This does not send it or run another model turn. The review carries the displayed context token; if context changes again, the UI must refresh. Price sources are revalidated. Financial/backend actions cannot be refreshed through the text-draft review route; their commercial snapshots and explicit execution checks remain intact.

## Boundaries kept and actual capability gaps

- Identity, role, conversation/brand scope and reference-file integrity checks protect customer data and authorised actions.
- Confirmed-money recording still needs actual receipt attestation. Screenshots and QR issuance do not create received funds. Exact arithmetic, duplicate receipts, unchanged payable terms and duplicate-send protection remain.
- Customer opt-out, explicit takeover, uncertain delivery and the existing messaging-window rules remain effective for customer-facing effects. They do not suppress private analysis.
- Real secrets, unknown payment destinations, unsupported links and fabricated prices remain excluded from generated customer output. Cosmetic language preferences do not share these hard-failure semantics.
- Automatic staff execution currently exposes typed operations for order creation/update, received advance, advance request, pickup and details forms. Arbitrary SQL/shell access is not a missing permission to switch on.
- Multi-step requests beyond the existing combined workflows, additional/partial receipts, item-level bulk changes, international order execution and manufacturing-stage changes need durable operations with explicit outcomes. Removing their state checks would not implement those missing workflows. Bulk pricing remains human-owned per founder instruction.
- Existing private image references and previews are usable. Public generation still has a different reference path; this release does not claim universal tool availability or exact production-ready artwork.

## Validation and release

Rollback checkpoint: `fe850d8`, tag `codex/before-private-panel-reliability-20261005`. Unrelated printing, courier and website work is excluded. No schema migration or payment configuration change is required.

Regression coverage includes the exact transcribed price, numeric/ID boundaries, separate concurrent private requests, new inbound messages before/during inference, stale review tokens, revoked price authority, retained rejected previews, inaccessible cross-chat references, large valid photos, reviewed execution, receipts, resource delivery and QR-first routing. Customer providers are mocked in tests.

Three actual subscription-model no-send replays produced valid price, design and catalogue proposals. A separate visual pass over the saved image and its real references returned `none` with the corrected layout contract. This validates a concept preview, not manufacturing approval. Desktop/mobile browser checks use synthetic data and block external/customer traffic.

See SESSION-STATE.md for the final deployment verification and recovery outcome.
