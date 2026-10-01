# Reviewed pickup add-on and private timeout correction

1 October 2026. A staff pickup request failed after 45,067 ms (`model_timeout`); no order mutation or message occurred. The private executor also lacked a pickup command, so increasing the timeout alone would not have completed this request.

Deployed `add_pickup`: staff proposes the scoped existing order; explicit review adds the fixed ₹400 fee to the unpaid balance and subtotal, preserves receipts, writes an order audit, creates the existing pickup intake, and notifies the customer. Complete saved addresses go to phone verification; missing addresses receive the order-bound secure form. The standalone public Shiprocket form is not order-bound and does not schedule collection. No courier is booked by this action.

Guardrails: eligible domestic full-service, verified required advance, consistent pricing/items, pre-production, no existing pickup or active conflicting payment request; stale reviews and repeated approvals cannot add the fee twice. Ambiguous notification outcomes retain the saved change and require review. The pending native attempt superseded by a verified manual receipt remains auditable. Human control is retained. Private inference now has a bounded 90-second timeout inside its existing 150-second lease; customer replies retain 45 seconds, with no model change or automatic replay.

The founder's requested live correction completed: total ₹4,899, paid ₹1,000, remaining ₹3,899. The submitted address was reused, phone verification queued and customer notification accepted. Check delivery evidence separately from provider acceptance. No redundant address form was sent.

Validation: 45 focused PostgreSQL checks, 37 offline worker checks, 43 existing browser assertions, two no-send Astra trials (pickup proposal and read-only summary), dashboard build and focused lint. Exact service image and worker backups/evidence under ignored `output/customer-support-pilot/pickup-panel-2026-10-01/`. Rollback checkpoint `3bb4f52`, tag `codex/before-mira-pickup-panel-20261001`. No migration. Code rollback does not undo an audited commercial change or customer message.
