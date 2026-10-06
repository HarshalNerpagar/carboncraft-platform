"""Read-only first-paid evidence for acquisition reporting and pause guards.

No application imports, account credentials, model writes or network calls. The
caller executes the returned SQL in a READ ONLY transaction. Registry matching
is derived by the growth service; this never edits CRM acquisition provenance.
"""

from datetime import datetime, timezone


def build_growth_measurement_sql(since_iso: str, until_iso: str) -> str:
    """String-timestamp adapter for guard/collector imports, with identical output."""
    return booking_evidence_sql(datetime.fromisoformat(since_iso.replace("Z", "+00:00")),
                                datetime.fromisoformat(until_iso.replace("Z", "+00:00")))


def build_workload_sql(now_iso: str) -> str:
    """CarbonCraft WhatsApp queue; staffed minutes use founder's 10:00–20:00 IST.

    Counts recent non-closed conversations awaiting a human reply. Waiting starts
    at the first customer message after the last human reply, rather than resetting
    on each customer ping. Automated greetings do not set last_agent_reply_at.
    This is a workload proxy, not permission to send outside a service window.
    """
    now = datetime.fromisoformat(now_iso.replace("Z", "+00:00"))
    if now.tzinfo is None:
        raise ValueError("explicit_timezone_required")
    end = now.astimezone(timezone.utc).isoformat()
    return f"""
WITH recent AS (
 SELECT c.* FROM conversations c JOIN brands b ON b.id=c.brand_id
 WHERE b.slug='carboncraft' AND c.channel::text='whatsapp' AND c.status::text!='closed'
 AND c.last_customer_message_at BETWEEN '{end}'::timestamptz-interval '7 days' AND '{end}'::timestamptz
), waiting AS (
 SELECT c.*,coalesce((SELECT min(m.created_at) FROM messages m WHERE m.conversation_id=c.id
  AND m.sender_type::text='customer' AND m.created_at>coalesce(c.last_agent_reply_at,'-infinity'::timestamptz)
  AND m.created_at BETWEEN '{end}'::timestamptz-interval '7 days' AND '{end}'::timestamptz),
  c.last_customer_message_at) AS waiting_since
 FROM recent c WHERE c.last_agent_reply_at IS NULL OR c.last_customer_message_at>c.last_agent_reply_at
), timed AS (
 SELECT w.*,coalesce((SELECT sum(greatest(0,extract(epoch FROM (
  least('{end}'::timestamptz,(d::date+time '20:00') AT TIME ZONE 'Asia/Kolkata')-
  greatest(w.waiting_since,(d::date+time '10:00') AT TIME ZONE 'Asia/Kolkata')))/60))
  FROM generate_series((w.waiting_since AT TIME ZONE 'Asia/Kolkata')::date,
    ('{end}'::timestamptz AT TIME ZONE 'Asia/Kolkata')::date,interval '1 day') d),0) AS staffed_minutes
 FROM waiting w
)
SELECT json_build_object('observed_at','{end}',
 'within_service_hours',('{end}'::timestamptz AT TIME ZONE 'Asia/Kolkata')::time>=time '10:00'
   AND ('{end}'::timestamptz AT TIME ZONE 'Asia/Kolkata')::time<time '20:00',
 'active_conversations_24h',(SELECT count(*) FROM recent WHERE last_customer_message_at>='{end}'::timestamptz-interval '24 hours'),
 'unanswered_24h',count(*) FILTER(WHERE last_customer_message_at>='{end}'::timestamptz-interval '24 hours'),
 'unanswered_over_30_staffed_minutes',count(*) FILTER(WHERE last_customer_message_at>='{end}'::timestamptz-interval '24 hours' AND staffed_minutes>=30),
 'never_human_replied_24h',count(*) FILTER(WHERE last_customer_message_at>='{end}'::timestamptz-interval '24 hours' AND last_agent_reply_at IS NULL),
 'oldest_unanswered_staffed_minutes',coalesce(max(staffed_minutes) FILTER(WHERE last_customer_message_at>='{end}'::timestamptz-interval '24 hours'),0),
 'pending_older_than_24h_recent7d',count(*) FILTER(WHERE last_customer_message_at<'{end}'::timestamptz-interval '24 hours'),
 'ad_referred_unanswered_24h',count(*) FILTER(WHERE last_customer_message_at>='{end}'::timestamptz-interval '24 hours'
   AND EXISTS(SELECT 1 FROM ad_referrals r WHERE r.conversation_id=timed.id AND r.brand_id=timed.brand_id
    AND r.received_at BETWEEN '{end}'::timestamptz-interval '7 days' AND '{end}'::timestamptz)),
 'humans_responding_24h',(SELECT count(DISTINCT m.agent_id) FROM messages m JOIN conversations c ON c.id=m.conversation_id
   JOIN brands b ON b.id=c.brand_id WHERE b.slug='carboncraft' AND c.channel::text='whatsapp'
   AND m.sender_type::text='agent' AND m.agent_id IS NOT NULL
   AND m.created_at BETWEEN '{end}'::timestamptz-interval '24 hours' AND '{end}'::timestamptz))
FROM timed
"""


def booking_evidence_sql(start: datetime, until: datetime) -> str:
    """Return one earliest qualifying initial receipt per CarbonCraft order.

    Captured gateway, verified native WhatsApp, and supervisor-verified manual payments remain
    explicitly different evidence. Balances never become another booking. All
    earlier qualifying receipts are considered before applying the report start,
    so a later receipt cannot reacquire an already-paid order.
    """
    if start.tzinfo is None or until.tzinfo is None:
        raise ValueError("explicit_timezone_required")
    start, until = start.astimezone(timezone.utc), until.astimezone(timezone.utc)
    if until < start:
        raise ValueError("invalid_measurement_window")
    since, end = start.isoformat(), until.isoformat()
    return f"""
WITH scoped_orders AS (
 SELECT o.* FROM orders o JOIN brands b ON b.id=o.brand_id
 WHERE b.slug='carboncraft' AND o.created_at <= '{end}'::timestamptz
), payment_checks AS (
 SELECT p.*,o.order_number,
  coalesce(p.brand_id=o.brand_id AND p.status::text='success'
   AND p.payment_type::text IN ('advance','full')
   AND p.currency=coalesce(to_jsonb(o)->>'currency','INR') AND p.currency IN ('INR','AED')
   AND p.verified_at IS NOT NULL AND p.verified_at <= '{end}'::timestamptz
   AND p.amount>0
   AND p.amount=CASE WHEN p.payment_type::text='full' THEN o.amount ELSE o.advance_amount END
   AND (p.verified_amount IS NULL OR p.verified_amount=p.amount),false) AS valid_initial,
  coalesce(p.gateway_response->>'status'='captured'
   AND p.gateway_response->>'currency'=p.currency
   AND p.gateway_response->>'order_id'=o.razorpay_order_id
   AND p.gateway_response->>'id'=p.razorpay_payment_id
   AND p.razorpay_order_id=o.razorpay_order_id
   AND (CASE WHEN p.gateway_response->>'amount' ~ '^[0-9]+([.][0-9]+)?$'
       THEN (p.gateway_response->>'amount')::numeric END)=p.amount*100,false) AS captured,
  coalesce(p.razorpay_payment_id IS NULL AND p.razorpay_order_id IS NULL
   AND (p.gateway_response IS NULL OR (
    -- Mira's admin-confirmed QR receipts carry audit metadata rather than a
    -- gateway capture. Accept only their durable, same-order executed action.
    p.gateway_response->>'mechanism'='manual_upi_qr'
    AND p.gateway_response->>'verification_source'='admin_receipt_attestation'
    AND p.gateway_response->>'verified_by'=o.verified_by_agent_id::text
    AND EXISTS (
     SELECT 1 FROM customer_pilot_staff_entries e
     JOIN customer_pilot_sessions s ON s.id=e.session_id
     JOIN conversations c ON c.id=s.conversation_id
     JOIN agents a ON a.id=o.verified_by_agent_id
     WHERE e.id::text=p.gateway_response->>'staff_entry_id'
      AND a.role::text='admin'
      AND e.result->'ledger_saved'='true'::jsonb
      AND e.result->>'executed_by'=a.id::text
      AND e.result->'action_request'->>'kind' IN ('create_paid_order','record_qr_advance')
      AND e.result->'action_preview'->>'order_id'=o.id::text
      AND CASE WHEN e.result->'action_preview'->>'amount_inr' ~ '^[0-9]+([.][0-9]+)?$'
       THEN (e.result->'action_preview'->>'amount_inr')::numeric END=p.amount
      AND c.id=o.conversation_id AND c.customer_id=o.customer_id AND c.brand_id=o.brand_id
    ))) AND p.verified_amount=p.amount
   AND o.verified_by_agent_id IS NOT NULL
   AND EXISTS(SELECT 1 FROM agents a WHERE a.id=o.verified_by_agent_id)
   AND o.awaiting_payment_verification=false
   AND o.advance_paid>=p.amount,false) AS staff_verified,
  -- Scoped native orders are accepted only through the signed Meta ingress;
  -- the admin/manual receipt route rejects payments carrying pilot metadata.
  -- Recheck its persisted receipt and exact commercial/identity bindings here.
  coalesce(p.gateway_response->>'mechanism'='native'
   AND p.gateway_response->'pilot'->'production_order'='true'::jsonb
   AND coalesce(p.gateway_response->'pilot'->'receipt_probe','false'::jsonb)='false'::jsonb
   AND NOT(p.gateway_response ? 'reconciliation') AND p.error_code IS NULL
   AND o.source::text='whatsapp' AND o.status::text NOT IN ('cancelled','refunded')
   AND p.currency='INR' AND p.verified_amount=p.amount AND o.advance_paid>=p.amount
   AND p.razorpay_payment_id IS NULL AND p.razorpay_order_id IS NULL
   AND p.bank_reference='CCA'||replace(p.id::text,'-','')
   AND p.gateway_response->'receipt'->>'status'='success'
   AND p.gateway_response->'receipt'->>'currency'=p.currency
   AND p.gateway_response->'receipt'->'offset'='100'::jsonb
   AND p.gateway_response->'receipt'->>'transaction_id'=p.upi_id
   AND length(trim(p.upi_id)) BETWEEN 1 AND 100
   AND jsonb_typeof(p.gateway_response->'receipt'->'amount_paise')='number'
   AND (CASE WHEN p.gateway_response->'receipt'->>'amount_paise' ~ '^[0-9]+$'
        THEN (p.gateway_response->'receipt'->>'amount_paise')::numeric END)=p.amount*100
   AND p.gateway_response->'pilot'->>'customer_id'=o.customer_id::text
   AND p.gateway_response->'pilot'->>'conversation_id'=o.conversation_id::text
   AND EXISTS(SELECT 1 FROM conversations c JOIN channels ch ON ch.id=c.channel_id
     WHERE c.id=o.conversation_id AND c.customer_id=o.customer_id AND c.brand_id=o.brand_id
      AND ch.brand_id=o.brand_id AND c.channel::text='whatsapp' AND ch.channel_type::text='whatsapp'
      AND ch.id::text=p.gateway_response->'pilot'->>'channel_id')
   AND NOT EXISTS(SELECT 1 FROM payments other WHERE other.id!=p.id
     AND other.status::text IN ('success','refunded')
     AND (other.upi_id=p.upi_id OR other.razorpay_payment_id=p.upi_id)),false) AS native_whatsapp_verified,
  coalesce(p.status::text='refunded' OR p.refunded_at IS NOT NULL
   OR p.payment_type::text='refund'
   OR (CASE WHEN p.gateway_response->>'amount_refunded' ~ '^[0-9]+([.][0-9]+)?$'
       THEN (p.gateway_response->>'amount_refunded')::numeric ELSE 0 END)>0,false) AS refunded
 FROM scoped_orders o JOIN payments p ON p.order_id=o.id
 WHERE p.created_at <= '{end}'::timestamptz
), review_orders AS (
 SELECT DISTINCT order_id FROM payment_checks WHERE refunded
), qualified AS (
 SELECT p.*,CASE WHEN captured THEN 'provider_captured' WHEN native_whatsapp_verified THEN 'native_whatsapp_verified'
  ELSE 'staff_verified' END AS payment_evidence,
  row_number() OVER(PARTITION BY p.order_id ORDER BY p.verified_at,p.id) AS receipt_rank
 FROM payment_checks p WHERE valid_initial AND (captured OR native_whatsapp_verified OR staff_verified)
 AND NOT EXISTS(SELECT 1 FROM review_orders r WHERE r.order_id=p.order_id)
), first_receipts AS (
 SELECT * FROM qualified WHERE receipt_rank=1 AND verified_at >= '{since}'::timestamptz
), report_orders AS (
 SELECT o.order_number,o.created_at,o.source::text AS checkout_source,
 fp.verified_at AS first_paid_at,fp.currency AS currency,coalesce(to_jsonb(o)->>'market','IN') AS market,
 fp.amount AS verified_upfront,o.amount AS order_value,
 o.advance_paid AS recorded_advance,o.balance_paid AS recorded_balance,
 CASE WHEN fp.currency='INR' THEN fp.amount END AS verified_upfront_inr,
 CASE WHEN fp.currency='INR' THEN o.amount END AS order_value_inr,
 CASE WHEN fp.currency='INR' THEN o.advance_paid END AS recorded_advance_inr,
 CASE WHEN fp.currency='INR' THEN o.balance_paid END AS recorded_balance_inr,o.status::text AS order_status,
 o.payment_status::text AS payment_status,o.service_type::text AS service_type,
 o.card_type::text AS card_type,fp.payment_type::text AS first_payment_type,
 fp.payment_evidence,jsonb_strip_nulls(jsonb_build_object(
  'experiment',o.acquisition->>'experiment','arm',o.acquisition->>'arm',
  'campaign_id',o.acquisition->>'campaign_id','adset_id',o.acquisition->>'adset_id',
  'ad_id',o.acquisition->>'ad_id','utm_campaign',o.acquisition->>'utm_campaign',
  'utm_content',o.acquisition->>'utm_content','provenance',o.acquisition->>'provenance',
  'first_touch_at',o.acquisition->>'first_touch_at')) AS acquisition,
 (SELECT coalesce(json_agg(json_build_object('at',r.received_at,'channel',r.channel,
   'source_type',r.source_type,'ad_id',r.source_id,'slug',r.ad_slug)
   ORDER BY r.received_at),'[]'::json)
  FROM ad_referrals r WHERE r.customer_id=o.customer_id AND r.brand_id=o.brand_id
  AND r.received_at BETWEEN fp.verified_at-interval '7 days' AND fp.verified_at) AS touches
 FROM scoped_orders o JOIN first_receipts fp ON fp.order_id=o.id
)
SELECT json_build_object(
 'orders',(SELECT coalesce(json_agg(x ORDER BY x.first_paid_at),'[]'::json) FROM report_orders x WHERE x.currency='INR' AND x.market='IN'),
 'international_orders',(SELECT coalesce(json_agg(x ORDER BY x.first_paid_at),'[]'::json)
  FROM report_orders x WHERE x.currency!='INR' OR x.market!='IN'),
 'diagnostics',json_build_object(
  'refund_review',(SELECT count(DISTINCT p.order_id) FROM payment_checks p
    JOIN review_orders r ON r.order_id=p.order_id
    WHERE coalesce(p.verified_at,p.created_at)>='{since}'::timestamptz),
  'unverified_success',(SELECT count(DISTINCT order_id) FROM payment_checks
    WHERE status::text='success' AND payment_type::text IN ('advance','full')
    AND coalesce(verified_at,created_at)>='{since}'::timestamptz
    AND NOT(valid_initial AND (captured OR native_whatsapp_verified OR staff_verified))))
)
"""
