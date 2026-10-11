# Verified advance incorrectly displayed as Pending

11 October 2026. The founder reported that reviewing a payment screenshot still
left the order labelled Pending.

## Confirmed cause

Read-only production evidence shows a successful, verified ₹1,400 advance,
a reviewed payment proof and no remaining payment-verification flag. The order
is actually `advance_received`, with required advance ₹1,400, total ₹4,899 and
remaining balance ₹3,499. Customer card details have not been submitted.

The verification service correctly promotes a pending order to
`advance_received` while details are outstanding, or `confirmed` when details
are already submitted. The dashboard's order list and details panel knew only
six of the backend's twelve fulfillment states. Both silently used Pending for
anything else. Payment verification succeeded; the displayed label was wrong.
No new payment, repeated verification or forced confirmation is warranted.

## Repair

A shared, exhaustive status display registry and complete TypeScript order-status
union now cover every backend fulfillment state. The list, detail panel and inbox
order labels use the registry. Unrecognised future statuses are humanised with
a neutral presentation; they never silently become Pending.

The Orders page includes an Advance received filter using the existing backend
status filter. The detail panel explains that customer card details remain
outstanding for this state. Existing manual transitions retain their scope;
expanding the display contract does not create new confirmation/production
actions or mark missing details submitted.

There are no backend, ledger, receipt, order, pricing or website changes. Stored
advance amounts remain authoritative, including the signed ₹500/₹1,000 website
comparison and the reported ₹1,400 advance.

## Validation and release

Deployed **20:00:20 IST**, implementation `3d1666a`, dashboard image
`sha256:957cfadff9df776473f584af05c05619d819f950170544e7be212035f97fcbed`.
Pre/post API/auth/CORS checks pass; all 23 compiled release file hashes match and
dashboard health is good. Authenticated public-live desktop/mobile/reload checks
confirm the correct actual status without page errors. Before/after order,
payment, proof and audit snapshots are identical; no customer/financial write
was forwarded. Only the dashboard was recreated under the shared release lock.

TypeScript/production build passed. A contract regression compares the display
registry with the actual Python backend enum, checks all twelve states and
guards neutral unknown-state handling. Synthetic desktop/mobile tests cover
bank verification, list/detail labels, reload, filtering and exactly one
intercepted verification write. They assert that an outstanding-details order
does not acquire a Mark as Confirmed action.

The exact candidate image passed the same browser tests. Authenticated read-only
browser checks against the real reported order also passed on desktop, mobile
and reload, showing the verified ₹1,400 advance and correct status. Every
customer/financial write was blocked. Candidate API/auth/CORS configuration
is checked through `scripts/check-release-dashboard.py IMAGE`.

Rollback checkpoint: `91fe02c`. Previous dashboard image is tagged
`carboncraft-order-status-before:20261011`; candidate
`carboncraft-order-status:20261011`. Private database evidence, short-lived browser
session, screenshots, manifests and exact deployment/rollback configurations
remain in `output/customer-support-pilot/payment-status-2026-10-11/`, outside Git.
Concurrent Caddy work remains untouched. Cutover uses the shared release lock
and verifies every compiled release-file hash after dashboard recreation.
