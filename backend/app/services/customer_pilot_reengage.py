"""Budgeted re-engagement of quiet, high-intent leads through approved templates.

A lead who saw a price and went quiet is reachable only by a template once the
24-hour service window closes. Every send is reserved against a hard monthly
budget before the provider is called and serialised by an advisory lock, so a
crash, retry or overlapping run can never overspend. Highest intent goes first;
lower tiers are enabled only once the earlier ones show they convert. Off until
`customer_pilot.reengage.enabled` is true.
"""
from datetime import datetime, timedelta, timezone
import re
from zoneinfo import ZoneInfo

import structlog
from sqlalchemy import func, select, text

from app.models import Channel, Conversation, Customer, Message, MessageType, SenderType
from app.models.customer_pilot import PilotSession as Session
from app.models.customer_pilot_reengage import PilotReengagement as Reengagement

logger = structlog.get_logger(__name__)
IST = ZoneInfo('Asia/Kolkata')
HERO = 'https://api-dashboard.carboncraft.in/uploads/cc-reengage-hero-v1.jpg'
STOP_TEXT = 'Not interested'
# Spend statuses: a reservation or an unknown outcome is assumed charged.
CHARGED = ('reserved', 'sent', 'unknown')
DEFAULTS = {
    'enabled': False, 'monthly_budget_paise': 300_000,
    # Conservative per-message estimates including GST; Meta bills delivered sends.
    'cost_paise': {'MARKETING': 115, 'UTILITY': 20},
    'daily_cap': 40, 'per_run': 10, 'tiers': [1],
    'min_quiet_hours': 24, 'max_quiet_days': 30, 'cooldown_days': 14, 'max_per_lead': 2,
    'human_quiet_days': 3, 'send_hours_ist': [10, 20],
}
TIERS = {1: 'Received a payment offer', 2: 'Received a quote', 3: 'Hot lead', 4: 'Warm buying lead'}
TEMPLATES = {1: 'cc_offer_return_v1', 2: 'cc_design_return_v1', 3: 'cc_design_return_v1', 4: 'cc_design_return_v1'}
BUTTONS = {'cc_offer_return_v1': ('Send payment QR', 'I have a question', STOP_TEXT),
           'cc_design_return_v1': ('Show me designs', 'Continue my order', STOP_TEXT)}
FOOTER = 'CarbonCraft · 5,000+ metal cards made'


def settings_for(cfg):
    merged = {**DEFAULTS, **(cfg.get('reengage') or {})}
    merged['cost_paise'] = {**DEFAULTS['cost_paise'], **(merged.get('cost_paise') or {})}
    return merged


def _now():
    return datetime.now(timezone.utc)


def month_start(now=None):
    local = (now or _now()).astimezone(IST)
    return local.replace(day=1, hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)


def day_start(now=None):
    local = (now or _now()).astimezone(IST)
    return local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)


def first_name(name):
    """A real-looking first name, else a neutral greeting; profile names are often handles."""
    word = (name or '').strip().split(' ')[0]
    return word[:1].upper() + word[1:].lower() if re.fullmatch(r"[A-Za-z][A-Za-z.'-]{1,19}", word) else 'there'


def product_phrase(spec):
    spec = spec or {}
    if spec.get('extra_cards'):
        return f"order of {len(spec['extra_cards']) + 1} metal cards"
    if spec.get('tier') == 'tapnpay':
        return 'custom TapNpay metal card' if spec.get('custom') else 'TapNpay metal card'
    return 'custom metal card' if spec.get('custom') else 'metal card'


def body_text(template, name, product):
    if template == 'cc_offer_return_v1':
        return (f"Hi {name} 👋\n\nYour *{product}* is still waiting for you ✨\n\n"
                "Whenever you are ready, tap *Send payment QR* and I will confirm your order. "
                "Have a question first? Just ask here, I reply within a minute.")
    return (f"Hi {name} 👋\n\nStill thinking about your metal card? 💳\n\n"
            "Choose from 300+ ready designs or get your own artwork made, and keep using "
            "the same debit or credit card. Tap below and I will help you in a minute.")


async def spent_paise(db, since):
    return int(await db.scalar(select(func.coalesce(func.sum(Reengagement.est_cost_paise), 0)).where(
        Reengagement.created_at >= since, Reengagement.status.in_(CHARGED))) or 0)


CANDIDATES = text("""
WITH last_c AS (
  SELECT m.conversation_id, max(m.created_at) AS at FROM messages m
  WHERE m.sender_type = 'customer' AND m.created_at > :oldest GROUP BY 1
)
SELECT ss.id AS session_id, cv.id AS conversation_id, cv.customer_id, cv.channel_id,
       lc.at AS last_customer_at, ss.lead,
       EXISTS (SELECT 1 FROM customer_pilot_runs r JOIN customer_pilot_outbound o ON o.run_id = r.id
               AND o.status = 'sent' AND o.payload ? '_payment_offer' WHERE r.session_id = ss.id) AS got_offer,
       (SELECT r.quote FROM customer_pilot_runs r WHERE r.session_id = ss.id AND r.status = 'sent'
               AND r.quote IS NOT NULL ORDER BY r.created_at DESC LIMIT 1) AS last_quote
FROM customer_pilot_sessions ss
JOIN conversations cv ON cv.id = ss.conversation_id
JOIN channels ch ON ch.id = cv.channel_id AND ch.phone_number_id = :phone_number_id
JOIN last_c lc ON lc.conversation_id = ss.conversation_id
WHERE ss.status <> 'stopped' AND lc.at < :quiet_before
  AND coalesce(ss.outreach_state->>'reason', '') NOT IN ('declined', 'not_interested', 'staff_paused')
  AND coalesce(ss.lead->>'intent', '') NOT IN ('support', 'not_interested')
  AND NOT EXISTS (SELECT 1 FROM orders o WHERE o.customer_id = cv.customer_id)
  -- The customer is not waiting on us, unless Mira deliberately closed that turn.
  AND NOT EXISTS (
    SELECT 1 FROM messages m WHERE m.conversation_id = cv.id AND m.sender_type = 'customer' AND m.created_at = lc.at
      AND NOT EXISTS (SELECT 1 FROM customer_pilot_runs r WHERE r.message_id = m.id AND r.status = 'no_reply')
      AND NOT EXISTS (SELECT 1 FROM messages x WHERE x.conversation_id = cv.id AND x.created_at > m.created_at
                      AND x.sender_type IN ('ai', 'agent') AND NOT (x.sender_type = 'agent' AND x.agent_id IS NULL)))
  AND NOT EXISTS (SELECT 1 FROM messages m WHERE m.conversation_id = cv.id AND m.sender_type = 'agent'
                  AND m.agent_id IS NOT NULL AND m.created_at > :human_after)
  AND NOT EXISTS (SELECT 1 FROM messages m WHERE m.conversation_id = cv.id AND m.sender_type = 'customer'
                  AND lower(trim(m.content)) = lower(:stop))
  -- A refused or capped send (e.g. 131049, Meta's per-user marketing limit) is not
  -- billed, but retrying it every run would only be refused again: it still cools down.
  AND NOT EXISTS (SELECT 1 FROM customer_pilot_reengagements e WHERE e.customer_id = cv.customer_id
                  AND e.status IN ('reserved', 'sent', 'unknown', 'failed') AND e.created_at > :cooldown_after)
  AND (SELECT count(*) FROM customer_pilot_reengagements e WHERE e.customer_id = cv.customer_id
       AND e.status IN ('reserved', 'sent', 'unknown')) < :max_per_lead
ORDER BY lc.at DESC
LIMIT 500
""")


def tier_of(row):
    lead = row['lead'] or {}
    if row['got_offer']:
        return 1
    if row['last_quote']:
        return 2
    if lead.get('heat') == 'hot':
        return 3
    if lead.get('heat') == 'warm' and lead.get('intent') == 'buying':
        return 4
    return None


async def candidates(db, cfg, now=None, *, tiers=None):
    """Ranked eligible leads. Read-only; also used for the dry-run preview."""
    from app.core.config import settings
    r, now = settings_for(cfg), now or _now()
    tiers = set(tiers if tiers is not None else r['tiers'])
    rows = (await db.execute(CANDIDATES, {
        'oldest': now - timedelta(days=r['max_quiet_days']), 'quiet_before': now - timedelta(hours=r['min_quiet_hours']),
        'human_after': now - timedelta(days=r['human_quiet_days']), 'cooldown_after': now - timedelta(days=r['cooldown_days']),
        'max_per_lead': r['max_per_lead'], 'stop': STOP_TEXT, 'phone_number_id': settings.whatsapp_phone_number_id,
    })).mappings().all()
    ranked = [{**row, 'tier': tier_of(row)} for row in rows]
    ranked = [row for row in ranked if row['tier'] in tiers]
    return sorted(ranked, key=lambda row: (row['tier'], -row['last_customer_at'].timestamp()))


def components(template, row_id, name, product):
    params = [{'type': 'text', 'text': name}] + ([{'type': 'text', 'text': product}] if template == 'cc_offer_return_v1' else [])
    return [{'type': 'header', 'parameters': [{'type': 'image', 'image': {'link': HERO}}]},
            {'type': 'body', 'parameters': params}] + [
            {'type': 'button', 'sub_type': 'quick_reply', 'index': str(i),
             'parameters': [{'type': 'payload', 'payload': f'reengage:{row_id}:{i}'}]} for i in range(3)]


async def send_due(db, cfg, now=None, *, client_for=None):
    """One budgeted batch. Returns a summary; never raises for a single lead."""
    from app.integrations.whatsapp_client import whatsapp_client_for
    r, now = settings_for(cfg), now or _now()
    client_for = client_for or whatsapp_client_for
    start, end = r['send_hours_ist']
    if not r['enabled'] or not start <= now.astimezone(IST).hour < end:
        return {'status': 'idle', 'sent': 0}
    await reconcile(db)
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext('customer_pilot_reengage'))"))
    cost = r['cost_paise']['MARKETING']
    budget_left = r['monthly_budget_paise'] - await spent_paise(db, month_start(now))
    today = int(await db.scalar(select(func.count()).select_from(Reengagement).where(
        Reengagement.created_at >= day_start(now), Reengagement.status.in_(CHARGED))) or 0)
    room = min(r['per_run'], r['daily_cap'] - today, budget_left // cost)
    if room <= 0:
        await db.commit()
        return {'status': 'budget_or_cap', 'sent': 0, 'budget_left_paise': budget_left}
    picked = (await candidates(db, cfg, now))[:room]
    reserved = []
    for row in picked:
        template = TEMPLATES[row['tier']]
        entry = Reengagement(session_id=row['session_id'], conversation_id=row['conversation_id'],
            customer_id=row['customer_id'], tier=row['tier'], template=template, category='MARKETING',
            est_cost_paise=cost, status='reserved')
        db.add(entry)
        reserved.append((entry, row))
    await db.commit()  # Reservations are durable before any provider call.
    sent = failed = 0
    for entry, row in reserved:
        customer = await db.get(Customer, row['customer_id'])
        channel = await db.get(Channel, row['channel_id'])
        name, product = first_name(customer.name if customer else None), product_phrase((row['last_quote'] or {}).get('spec'))
        try:
            response = await client_for(channel).send_template_message(
                to=customer.phone, template_name=entry.template, language_code='en',
                components=components(entry.template, entry.id, name, product))
            wamid = ((response or {}).get('messages') or [{}])[0].get('id')
        except Exception as exc:  # Provider refused: Meta does not bill a refused send.
            entry.status, entry.error = 'failed', str(exc)[:200]
            failed += 1
            await db.commit()
            continue
        if not wamid:
            entry.status, entry.error = 'unknown', 'provider returned no message id'
            await db.commit()
            continue
        message = Message(conversation_id=row['conversation_id'], sender_type=SenderType.AI,
            message_type=MessageType.TEXT, whatsapp_message_id=wamid, media_url=HERO,
            content=body_text(entry.template, name, product) + f"\n\n_{FOOTER}_\n[{' · '.join(BUTTONS[entry.template])}]")
        db.add(message)
        await db.flush()
        entry.status, entry.wamid, entry.message_id, entry.sent_at = 'sent', wamid, message.id, _now()
        session = await db.get(Session, row['session_id'])
        # The tap that follows answers this message, so the checkout burst must start here.
        session.last_reply_at = entry.sent_at
        sent += 1
        await db.commit()
    logger.info('customer_pilot_reengage_batch', sent=sent, failed=failed, reserved=len(reserved))
    return {'status': 'sent', 'sent': sent, 'failed': failed}


async def reconcile(db):
    """Refund sends the provider reported as undelivered; Meta bills delivered messages."""
    rows = (await db.execute(select(Reengagement, Message).join(Message, Message.id == Reengagement.message_id).where(
        Reengagement.status == 'sent', Message.failed_at.is_not(None), Message.delivered_at.is_(None),
        Message.read_at.is_(None)))).all()
    for entry, message in rows:
        entry.status, entry.error = 'failed', (message.failure_reason or 'delivery failed')[:200]


async def stats(db, cfg, now=None):
    r, now = settings_for(cfg), now or _now()
    since = month_start(now)
    rows = (await db.execute(text("""
        SELECT e.tier, e.template, e.status, e.est_cost_paise, e.sent_at, m.delivered_at, m.read_at,
          EXISTS (SELECT 1 FROM messages c WHERE c.conversation_id = e.conversation_id AND c.sender_type = 'customer'
                  AND c.created_at > e.sent_at AND c.created_at < e.sent_at + interval '72 hours') AS replied,
          EXISTS (SELECT 1 FROM messages c WHERE c.conversation_id = e.conversation_id AND c.sender_type = 'customer'
                  AND c.created_at > e.sent_at AND lower(trim(c.content)) = lower(:stop)) AS declined,
          EXISTS (SELECT 1 FROM orders o WHERE o.customer_id = e.customer_id AND o.created_at > e.sent_at
                  AND o.created_at < e.sent_at + interval '14 days') AS ordered
        FROM customer_pilot_reengagements e LEFT JOIN messages m ON m.id = e.message_id
        WHERE e.created_at >= :since"""), {'since': since, 'stop': STOP_TEXT})).mappings().all()
    by_tier = {}
    for row in rows:
        t = by_tier.setdefault(row['tier'], {'tier': row['tier'], 'label': TIERS.get(row['tier']), 'sent': 0,
            'delivered': 0, 'read': 0, 'replied': 0, 'declined': 0, 'ordered': 0, 'failed': 0})
        if row['status'] == 'failed':
            t['failed'] += 1
            continue
        if row['status'] in ('sent', 'unknown'):
            t['sent'] += 1
            t['delivered'] += bool(row['delivered_at'] or row['read_at'])
            t['read'] += bool(row['read_at'])
            t['replied'] += bool(row['replied'])
            t['declined'] += bool(row['declined'])
            t['ordered'] += bool(row['ordered'])
    spent = await spent_paise(db, since)
    eligible = {t: 0 for t in TIERS}
    for row in await candidates(db, cfg, now, tiers=TIERS):
        eligible[row['tier']] += 1
    return {'enabled': r['enabled'], 'tiers_enabled': r['tiers'], 'monthly_budget_paise': r['monthly_budget_paise'],
            'spent_paise': spent, 'remaining_paise': max(0, r['monthly_budget_paise'] - spent),
            'cost_paise': r['cost_paise']['MARKETING'], 'daily_cap': r['daily_cap'],
            'by_tier': [by_tier[k] for k in sorted(by_tier)],
            'eligible_now': [{'tier': t, 'label': TIERS[t], 'count': eligible[t]} for t in TIERS]}


async def scheduled_send():
    """Scheduler entry point; the budget and lock make overlapping runs harmless."""
    from app.core.database import async_session_maker
    from app.services import customer_pilot as pilot
    async with async_session_maker() as db:
        cfg = await pilot.config(db)
        if not settings_for(cfg)['enabled']:
            return
        return await send_due(db, cfg)
