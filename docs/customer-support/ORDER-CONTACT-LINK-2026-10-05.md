# Reviewed order contact linking — 5 October 2026

## Confirmed cause

The reported existing website order had a verified advance, but its `customer_id` belonged to the checkout phone and it had no linked conversation. The WhatsApp thread belonged to another customer record. The private model correctly reported a missing capability: the seven available staff operations did not include changing this association, and ordinary order tools required the order to belong to the current customer already. Prior blocker removal did not implement this operation.

## Implemented workflow

`link_order` is now an eighth private staff operation. Exact same-brand references from the current request, recent customer order references and staff history supply private contact context. Public order lookup remains scoped to the verified customer. The private planner receives the executable capability and prepares the specific order automatically; staff do not need internal IDs or another dashboard.

The review shows the existing and destination contact. One admin approval both attests that ownership was checked and applies the change. The server derives the destination from the current WhatsApp conversation. It updates only this order's customer and conversation association, preserving amounts, receipts, shipping contact/address, secure card details, other orders and both customer records. It sends no message and keeps the current handler. Existing receipt verification is not repeated.

The change and approving actor are recorded atomically in the order audit and private task. Only the matching ownership-verification task is resolved. Mira's pending context is refreshed without resuming a human-owned chat. After linking, ordinary status/form/other permitted order operations can find the order normally.

Preparation and execution work outside the customer messaging window because linking itself sends nothing. Cross-brand orders, unauthorized approval, stale rendered review or changed contacts/order facts cannot move ownership. An earlier order action still sending or with uncertain delivery must finish before identity changes. Concurrent retries apply the operation once; a later request for an already-linked order does not duplicate the order audit. Ordinary order snapshots now include customer and conversation identity, invalidating previously prepared effects when an order is reassociated.

## Verification and limits

Disposable-PostgreSQL tests cover unchanged money/address, exact task resolution, other orders, concurrent approvals, no-op repeated linking, contact/order changes, role and review token, same-brand isolation, closed windows, public non-disclosure, and uncertain prior actions. A contract test keeps the advertised operation names equal to the executable proposal schema. Synthetic browser checks cover clear before/after contacts, admin-only execution, closed-window availability and no customer sends. An actual subscription-model replay of the reported private request selected `link_order` and produced no capability issue.

This implements contact reassociation, not unrestricted database access, customer-account merging or automatic receipt verification. New unrelated business workflows still need actual handlers. Keep capability descriptions precise rather than claiming universal operational access.

Deployment and recovery evidence are recorded in SESSION-STATE.md. Private case/model output and release rollback manifests remain under ignored `output/customer-support-pilot/order-link-2026-10-05/`. No schema change. Unrelated printer, courier and site changes are excluded from the release overlay.
