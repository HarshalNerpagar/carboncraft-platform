# First-paid acquisition evidence for D02 and W02

14 September 2026, approximately 03:45–03:52 IST. Founder-authorized preparation for new website and small WhatsApp experiments. This change supplies shared, read-only CRM evidence to the growth collector and pause guard; it does not send messages, alter payments, write acquisition fields or enable CAPI.

## Contract

Pure standard-library module: `backend/app/services/growth_measurement.py`. The host growth processes import it by absolute path with `importlib.util.spec_from_file_location`, avoiding backend startup and credentials. No new endpoint, migration, scheduler or backend restart is required.

- `build_growth_measurement_sql(since_iso, until_iso)` returns a single PostgreSQL SELECT/CTE statement. Both timestamps require explicit timezones.
- `booking_evidence_sql(start_datetime, until_datetime)` provides the same query for datetime callers.
- `build_workload_sql(now_iso)` returns a single aggregate workload SELECT.
- Execute every query inside `BEGIN READ ONLY`, with a bounded statement timeout and rollback, using the existing growth SQL helper.

Booking result:

```json
{
  "orders": [{
    "order_number": "internal reference",
    "first_paid_at": "timezone-aware timestamp",
    "verified_upfront_inr": 1000,
    "payment_evidence": "provider_captured or staff_verified",
    "acquisition": {"experiment": "D02", "arm": "prospecting", "ad_id": "raw ID"},
    "touches": [{"at": "timestamp", "channel": "whatsapp", "source_type": "ad", "ad_id": "raw ID", "slug": "prefill label"}]
  }],
  "diagnostics": {"refund_review": 0, "unverified_success": 0}
}
```

Additional existing dashboard fields remain: created_at, checkout_source, order_value_inr, recorded_advance_inr, recorded_balance_inr, order_status, payment_status, service_type, card_type and first_payment_type. No customer/contact/card fields are exported. The acquisition object includes only known campaign/experiment/ad/content/provenance/touch-time keys. Registry matching remains the growth layer's responsibility; this SQL does not label a raw website claim as a verified Meta referral.

## Receipt qualification

One earliest qualifying initial receipt per order; balances never count. Earlier qualifying receipts are considered before the report start, so a later receipt cannot acquire the same order again.

Both evidence classes require matching payment/order brand, CarbonCraft order, INR, success status, positive amount matching the configured advance or full amount, a verification timestamp no later than the observation and a consistent verified amount where present.

`provider_captured` additionally requires captured INR provider evidence, matching gateway order/payment IDs and paise amount. `staff_verified` requires no gateway payment/order ID or gateway response, verified_amount equal to the payment amount, an existing verifier identity, cleared payment-verification queue flag and corresponding recorded advance. These classes are distinct. The founder accepts supervisor-verified manual first advances as a commercial outcome; no gateway capture is claimed for them.

Orders with refund evidence are excluded and counted for review. Other success claims that fail the qualifying predicates are counted separately. Diagnostic values should be visible and investigated before relying on a zero-booking judgment. Do not silently replace a failed query with zero.

Touches remain same-brand/same-customer records within seven days preceding the first payment. Raw Meta IDs are preserved; a prefill without a source ID remains a prefill. Future, cross-brand and other-customer referrals cannot join. The registry attributor must keep direct website identity, deterministic WhatsApp referral, inferred prefill and unknown origins distinct. D01's historical strict baseline remains separately available.

## Website compatibility

The existing backend `WebsiteAcquisition` model already accepts bounded generic experiment, arm, campaign/ad-set/ad IDs and utm_content. No schema change was necessary. A new regression confirms D02/prospecting, `ace-control` and `trader-challenger`, exact IDs and first_touch_at survive the checkout/stash/build round trip. Its provenance remains `website_click` and existing first-touch persistence is preserved.

## Workload definition and fresh observation

The workload query counts non-closed CarbonCraft WhatsApp conversations with customer activity in the preceding seven days. Recent unanswered means last human reply precedes the latest customer message. Wait starts at the first customer message after that reply, within the bounded seven-day inspection, so customer pings do not reset the clock. Automated greetings do not update the human-reply marker.

Staffed waiting minutes use the founder's 10:00–20:00 IST coverage on each day. This is a capacity signal, not message/template eligibility or an assertion that every unanswered customer still wants a reply.

At 03:49 IST: 121 non-closed conversations had customer activity in 24 hours; 37 awaited a human reply, including 25 without any human-reply marker. Three exceeded 30 staffed waiting minutes; the oldest was about 351 staffed minutes. Three unanswered conversations had a recent ad referral. Two actual agent IDs sent human replies over the prior 24 hours. A further 121 unanswered conversations were last active between one and seven days ago. These older records are reported separately from today's queue.

At 03:46 IST, bookings from 8 September onward were seven provider-captured initial receipts/₹11,200 plus one staff-verified manual initial receipt/₹1,000 from 8 September. The manual receipt has no eligible ad referral. Refund and unverified-success diagnostics were zero. D01's launch-period totals therefore remain seven business provider-captured bookings, six ad-linked under its separate attribution model.

## Verification and deployment

- Nine tests passed, including real PostgreSQL execution against inline fixture-only CTEs inside read-only transactions. Cases cover supervisor verification, missing verifier, pending/wrong amount, authorized or malformed gateway evidence, refund/cross-brand rejection, balance/repeat receipts, pre-window first payment, referral window/identity and staffed wait without ping resets.
- Eighteen existing/new payment-truth tests passed against the running backend's application modules with mocked database/provider/send boundaries, including the new D02 round trip.
- Real read-only booking and workload queries succeeded. No customer record was created or edited by tests.
- The shared module is available on the VPS filesystem for the authorized host collector/guard rollout. The running backend image is unchanged because it needs no new executable path for experiment recognition.
- Existing dirty `config/Caddyfile` was preserved. Website rollout is owned and documented separately.

To repeat SQL fixture tests on this VPS:

```sh
CARBONCRAFT_GROWTH_SQL_TESTS=1 PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s backend/tests -p test_growth_measurement.py -v
```

Without the opt-in environment variable, database fixture cases skip. They create no tables and read no real customer fixtures: inline CTEs shadow every referenced production table.
