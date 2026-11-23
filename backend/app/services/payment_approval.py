"""Payment approval on WhatsApp: the approver checks the bank, one tap verifies the payment.

The model never authorises. Received runs the same PaymentService.verify_payment as the
dashboard, as a dedicated ADMIN agent. Config: SystemSettings.customer_pilot['payment_approval'].
"""
import hashlib, hmac, json, re, secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import structlog
from sqlalchemy import or_, select, text, update
from sqlalchemy.exc import IntegrityError

from app.core.database import async_session_maker
from app.integrations.whatsapp_client import whatsapp_client_for
from app.models import Agent, AgentRole, Channel, Customer, Message, OrderAuditAction
from app.models.customer_pilot import PilotRun, PilotSession
from app.models.order import Order, OrderStatus
from app.models.order_attachment import OrderAttachment
from app.models.payment import Payment, PaymentType, TransactionStatus
from app.models.payment_approval import PaymentApproval as PA
from app.models.payment_proof_capture import PaymentProofCapture as Capture
from app.models.settings import SystemSettings
from app.services import customer_pilot as pilot
from app.services.customer_pilot_context import read_message_image
from app.services.customer_pilot_receipt_evidence import IMAGE_ERRORS
from app.services.order_payment_continuation import money
from app.services.order_payment_proofs import PROVIDER, mark_reviewed
from app.utils.phone import normalize_whatsapp_id

log = structlog.get_logger(__name__)

OPEN = ('queued', 'asked', 'later', 'unanswered')
DECIDABLE = ('asked', 'later', 'unanswered')
CLOSED = (OrderStatus.CANCELLED, OrderStatus.REFUNDED)
IST = timezone(timedelta(hours=5, minutes=30))
LOCK_KEY = 7_310_202_610_31  # one tick at a time, across workers
TEMPLATE = 'payment_check_v1'
WINDOW = timedelta(hours=23)
WARNING = 'Check the bank account, not only this screenshot. Tap Received only if this exact amount has arrived.'
TITLES = {'r': 'Received', 'n': 'Not received', 'l': 'Check later'}


def now():
    return datetime.now(timezone.utc)


def conf(cfg):
    c = (cfg or {}).get('payment_approval')
    c = c if isinstance(c, dict) else {}
    return (c.get('mode') if c.get('mode') in ('shadow', 'live') else 'off'), c


def _int(c, key, default):
    value = c.get(key)
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else default


def _when(value):
    try:
        parsed = datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None
    return parsed if not parsed or parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _digits(phone):
    return normalize_whatsapp_id(str(phone))[1:]


def _same(a, b):
    try:
        return _digits(a) == _digits(b)
    except Exception:
        return False


def in_hours(c, t):
    hours = c.get('hours_ist')
    start, end = hours if isinstance(hours, list) and len(hours) == 2 and all(isinstance(h, int) for h in hours) else (8, 22)
    return start <= t.astimezone(IST).hour < end


def clean(value, limit=30):
    kept = ''.join(ch for ch in str(value or '') if ch.isalnum() or ch in ' .-')
    kept = ' '.join(kept.split())[:limit].strip()
    return kept if any(ch.isalnum() for ch in kept) else 'Customer'


def flat(value):
    return ' '.join(str(value).split())


def stamp(moment):
    local = (moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)).astimezone(IST)
    return f"{local.day} {local:%b}, {local.hour % 12 or 12}:{local:%M} {'AM' if local.hour < 12 else 'PM'}"


def payload(row, act):
    return f'paycheck:{row.id}:{act}:{row.button_token}'


def order_label(order, payment):
    """The order number, with the card count when one order holds several cards (the approver sees 2 cards, not just an amount)."""
    cards = int(((payment.gateway_response or {}).get('quote') or {}).get('quantity') or 1)
    return order.order_number + (f' ({cards} cards)' if cards > 1 else '')


def facts(order, payment, name, when):
    return (f'Payment confirmation needed for order {order_label(order, payment)}.\n\nAmount: {money(payment.amount, payment.currency)}\n'
            f'Customer: {name}\nScreenshot received: {when}')


def window_open(c, t):
    last = _when(c.get('last_inbound_at'))
    return bool(last and last <= t + timedelta(minutes=5) and t - last < WINDOW)


# Money anomalies from this flow go to the founder: the approver ('father') is never alerted by owed_alerts, and
# a "not received" from the approver is a dispute the approver cannot resolve alone.
TASK_OWNER = 'founder'


async def _task(db, order_id, title, summary):
    """Best-effort staff task through the order's pilot session; the audit log is the fallback."""
    from app.services.customer_pilot_tasks import record_order_task
    if await record_order_task(db, order_id, kind='payment_review', title=title, summary=summary, owner=TASK_OWNER) is None:
        log.warning('payment_approval_task_failed', error_type='no_pilot_chat')


async def _audit(db, order_id, action, agent_id, description, value):
    try:
        async with db.begin_nested():
            from app.services.order_audit_service import order_audit_service
            await order_audit_service.log_action(db, order_id, action, agent_id, description[:500], new_value=value)
    except Exception as exc:
        log.warning('payment_approval_audit_failed', error_type=type(exc).__name__)


async def disputes(db, order_ids):
    """{order_id: {'payment_id', 'reported_at'}} for orders whose newest live approval is 'not received' and whose
    payment is still pending. A newer screenshot (a newer approval row) or any money movement ends the fact."""
    ids = [i for i in order_ids if i]
    if not ids:
        return {}
    newest = (await db.execute(select(PA.order_id, PA.payment_id, PA.status, PA.decided_at)
        .where(PA.order_id.in_(ids), PA.mode == 'live')
        .order_by(PA.order_id, PA.created_at.desc(), PA.id.desc()).distinct(PA.order_id))).all()
    found = {}
    for item in newest:
        if item.status == 'not_received' and await db.scalar(select(Payment.status).where(
                Payment.id == item.payment_id)) == TransactionStatus.PENDING:
            found[item.order_id] = {'payment_id': item.payment_id,
                'reported_at': item.decided_at.isoformat() if item.decided_at else None}
    return found


async def duplicate_of(db, sha, order_id, row_id=None):
    """True when this exact image already backs a credit, or evidence on another order/payment."""
    q = select(PA.id).where(PA.image_sha256 == sha, PA.status == 'received', PA.mode == 'live')
    if row_id:
        q = q.where(PA.id != row_id)
    return bool(await db.scalar(q.limit(1))
        or await db.scalar(select(Capture.id).where(Capture.image_sha256 == sha, Capture.order_id.is_not(None), Capture.order_id != order_id).limit(1))
        or await db.scalar(select(Payment.id).where(Payment.gateway_response['receipt_evidence']['image_sha256'].astext == sha).limit(1)))


async def eligible(db, row):
    """Facts that must still hold before a row is shown to the approver."""
    order, payment, att = (await db.get(Order, row.order_id), await db.get(Payment, row.payment_id), await db.get(OrderAttachment, row.attachment_id))
    return bool(order and payment and att and payment.status == TransactionStatus.PENDING and payment.payment_type != PaymentType.REFUND
        and payment.amount == row.amount and order.awaiting_payment_verification and order.status not in CLOSED
        and att.order_id == order.id and not att.payment_proof_reviewed_at
        and (att.receipt_metadata or {}).get('payment_state') != 'failed')


async def close_resolved(db, mode, approver, t):
    """Rows whose payment/order moved on, or that belong to another mode or approver. Any hour."""
    stale = (select(PA.id).join(Payment, Payment.id == PA.payment_id).join(Order, Order.id == PA.order_id)
        .where(PA.status.in_(OPEN), or_(PA.mode != mode, PA.approver_phone != approver, Payment.status != TransactionStatus.PENDING,
            Payment.payment_type == PaymentType.REFUND, Order.status.in_(CLOSED))))
    await db.execute(update(PA).where(PA.id.in_(stale), PA.status.in_(OPEN)).values(status='closed', decided_at=t))


async def plan_one(db, att, mode, approver, since):
    if att.payment_proof_reviewed_at or att.uploaded_at < since or (att.receipt_metadata or {}).get('payment_state') == 'failed':
        return
    order = await db.get(Order, att.order_id)
    pending = list(await db.scalars(select(Payment).where(Payment.order_id == order.id, Payment.status == TransactionStatus.PENDING,
        Payment.payment_type != PaymentType.REFUND)))
    if len(pending) != 1 or pending[0].amount <= 0:
        return
    payment = pending[0]
    if await db.scalar(select(PA.id).where(PA.attachment_id == att.id, PA.mode == mode)) \
            or await db.scalar(select(PA.id).where(PA.payment_id == payment.id, PA.mode == mode, PA.status.in_(OPEN)).limit(1)):
        return
    message = await db.get(Message, att.source_message_id)
    if not message:
        return
    try:
        sha = hashlib.sha256(await read_message_image(message)).hexdigest()
    except IMAGE_ERRORS:
        log.warning('payment_approval_image_unreadable', attachment_id=str(att.id))
        return
    dup = await duplicate_of(db, sha, order.id)
    db.add(PA(id=uuid4(), order_id=order.id, payment_id=payment.id, attachment_id=att.id, mode=mode, approver_phone=approver,
        amount=payment.amount, button_token=secrets.token_urlsafe(16), status='duplicate' if dup else 'queued', attempts=0,
        later_count=0, image_sha256=sha))
    await db.flush()
    if dup:
        await _task(db, order.id, 'Payment screenshot already used',
            f'The payment screenshot for order {order.order_number} matches an image already used for a payment. '
            'It was not sent for approval and nothing was changed. Review it on the dashboard.')


async def plan(db, mode, approver, since):
    awaiting = select(Order.id).where(Order.awaiting_payment_verification.is_(True), Order.status.notin_(CLOSED))
    # Only the newest proof per order counts: a newer failed or reviewed screenshot overrides older ones.
    latest = (select(OrderAttachment).where(OrderAttachment.is_payment_proof.is_(True), OrderAttachment.storage_provider == PROVIDER,
        OrderAttachment.source_message_id.is_not(None), OrderAttachment.order_id.in_(awaiting))
        .order_by(OrderAttachment.order_id, OrderAttachment.uploaded_at.desc(), OrderAttachment.id).distinct(OrderAttachment.order_id))
    for att in sorted(await db.scalars(latest), key=lambda a: a.uploaded_at):
        try:
            async with db.begin_nested():
                await plan_one(db, att, mode, approver, since)
        except Exception as exc:
            log.error('payment_approval_plan_failed', attachment_id=str(att.id), error_type=type(exc).__name__)


async def send(db, row, cfg, c, t):
    """Ask the approver (first ask or re-send). True when Meta accepted it."""
    try:
        order, payment, att = (await db.get(Order, row.order_id), await db.get(Payment, row.payment_id), await db.get(OrderAttachment, row.attachment_id))
        message = await db.get(Message, att.source_message_id)
        customer = await db.get(Customer, order.customer_id)
        client = whatsapp_client_for(await db.get(Channel, UUID(cfg['channel_id'])))
        raw = await read_message_image(message)
        if hashlib.sha256(raw).hexdigest() != row.image_sha256:
            raise ValueError('image_changed')
        media_id = await client.upload_media(raw, 'image/jpeg', 'payment-proof.jpg')
        if not media_id:
            raise ValueError('upload_failed')
        name, when, to = clean(customer.name if customer else None), stamp(att.uploaded_at), row.approver_phone
        buttons = [{'id': payload(row, a), 'title': TITLES[a]} for a in 'rnl']
        if window_open(c, t):
            via, result = 'interactive', await client.send_interactive_buttons(to, facts(order, payment, name, when) + '\n\n' + WARNING,
                buttons, header_image_id=media_id)
        else:
            body = [order_label(order, payment), money(payment.amount, payment.currency), name, when]
            via, result = 'template', await client.send_template_message(to, TEMPLATE, 'en', [
                {'type': 'header', 'parameters': [{'type': 'image', 'image': {'id': media_id}}]},
                {'type': 'body', 'parameters': [{'type': 'text', 'text': flat(v)} for v in body]},
                *[{'type': 'button', 'sub_type': 'quick_reply', 'index': str(i), 'parameters': [{'type': 'payload', 'payload': b['id']}]}
                  for i, b in enumerate(buttons)]])
        provider_id = (((result or {}).get('messages') or [{}])[0]).get('id')
    except Exception as exc:
        code = getattr(exc, 'error_code', None) or type(exc).__name__
        found = re.match(r'fail:(\d+):', row.error or '')
        fails = int(found.group(1)) + 1 if found else 1
        row.error = f'fail:{fails}:{code}'[:80]
        row.next_ask_at = t + timedelta(minutes=2 * fails)
        if fails >= 3:
            row.status, row.next_ask_at = ('send_failed' if row.attempts == 0 else 'unanswered'), None
            if row.status == 'send_failed':
                await _task(db, row.order_id, 'Payment check could not be sent',
                    'The WhatsApp payment check could not be delivered to the approver. Nothing was changed; verify on the dashboard.')
        log.warning('payment_approval_send_failed', approval_id=str(row.id), code=str(code), fails=fails)
        return False
    row.status, row.attempts, row.asked_at, row.via = 'asked', row.attempts + 1, t, via
    row.provider_message_id, row.error, row.next_ask_at = provider_id, None, None
    log.info('payment_approval_sent', approval_id=str(row.id), via=via, attempts=row.attempts)
    return True


async def tick(db):
    """Close, plan, then send at most one ask. Never raises."""
    try:
        return await _tick(db)
    except Exception as exc:
        try:
            await db.rollback()
        except Exception:
            pass
        log.error('payment_approval_tick_failed', error_type=type(exc).__name__)
        return {'error': type(exc).__name__}


async def _tick(db):
    cfg = await pilot.config(db)
    mode, c = conf(cfg)
    if mode == 'off':
        return {'mode': 'off'}
    t = now()
    try:
        approver = '+' + _digits(c.get('approver_phone'))
    except Exception:
        return {'error': 'approver_phone'}
    await close_resolved(db, mode, approver, t)
    await db.commit()
    if not in_hours(c, t):
        return {'outside_hours': True}
    # Held until commit: ticks from the cron and from the approver's taps never overlap.
    if not await db.scalar(text('SELECT pg_try_advisory_xact_lock(:k)'), {'k': LOCK_KEY}):
        await db.rollback()
        return {'busy': True}
    since = _when(c.get('since'))
    if since:
        await plan(db, mode, approver, since)
    resend, parked = timedelta(minutes=_int(c, 'resend_minutes', 180)), _int(c, 'max_asks', 2)
    out = {'sent': None}
    asked = await db.scalars(select(PA).where(PA.mode == mode, PA.status == 'asked').order_by(PA.asked_at).with_for_update())
    for row in list(asked):
        if row.asked_at + resend > t or (row.next_ask_at and row.next_ask_at > t):
            await db.commit()
            return {'waiting': str(row.id)}
        if row.attempts < parked:
            out['sent'] = str(row.id) if await send(db, row, cfg, c, t) else None
            await db.commit()
            return out
        row.status = 'unanswered'
    # Oldest first; rows planned together tie on created_at, so the older screenshot wins.
    due = await db.scalars(select(PA).join(OrderAttachment, OrderAttachment.id == PA.attachment_id).where(PA.mode == mode, or_(
        (PA.status == 'queued') & or_(PA.next_ask_at.is_(None), PA.next_ask_at <= t),
        (PA.status == 'later') & (PA.next_ask_at <= t))).order_by(PA.created_at, OrderAttachment.uploaded_at, PA.id)
        .limit(10).with_for_update(of=PA))
    for row in list(due):
        if not await eligible(db, row):
            row.status, row.decided_at = 'closed', t
            continue
        out['sent'] = str(row.id) if await send(db, row, cfg, c, t) else None
        break
    await db.commit()
    return out


async def payment_approval_tick_task(ctx):
    async with async_session_maker() as db:
        await tick(db)


async def _tick_quietly():
    try:
        await payment_approval_tick_task(None)
    except Exception as exc:
        log.error('payment_approval_tick_failed', error_type=type(exc).__name__)


async def _say(channel, to, body):
    try:
        await whatsapp_client_for(channel).send_text_message(to=to, message=body)
    except Exception as exc:
        log.warning('payment_approval_reply_failed', error_type=type(exc).__name__)


async def _heard(message, t):
    """The approver's inbound is the only runtime write to the config; it opens the 23 h window."""
    try:
        sent = datetime.fromtimestamp(int(message.timestamp), tz=timezone.utc)
        heard = min(sent, t)
    except Exception:
        heard = t
    async with async_session_maker() as db:
        current = await db.scalar(select(SystemSettings.customer_pilot).where(SystemSettings.id == 1).with_for_update())
        last = _when(((current or {}).get('payment_approval') or {}).get('last_inbound_at'))
        if last is None or heard > last:
            await db.execute(text("UPDATE system_settings SET customer_pilot = jsonb_set(customer_pilot, '{payment_approval,last_inbound_at}', "
                "to_jsonb(CAST(:v AS text)), true) WHERE id = 1 AND jsonb_typeof(customer_pilot->'payment_approval') = 'object'"),
                {'v': heard.isoformat()})
        await db.commit()


async def _waiting(mode):
    async with async_session_maker() as db:
        return len(list(await db.scalars(select(PA.id).where(PA.mode == mode, PA.status.in_(OPEN)))))


async def _duplicate(row_id, message_id, t):
    async with async_session_maker() as db:
        row = await db.scalar(select(PA).where(PA.id == row_id).with_for_update())
        row.status, row.decided_at, row.decision_message_id = 'duplicate', t, message_id
        order = await db.get(Order, row.order_id)
        await _task(db, row.order_id, 'Payment screenshot already used',
            f'The approver tapped Received for order {order.order_number} but this image already backs another credit. Nothing was changed.')
        await db.commit()


async def _apply(db, row, act, message, c, mode):
    """Apply one tap under the row lock. Returns (reply, run_tick). Raises when the decision cannot be stored."""
    t, rid = now(), row.id
    order = await db.get(Order, row.order_id)
    num = order.order_number if order else 'unknown'
    approver = None
    try:
        approver = await db.get(Agent, UUID(str(c.get('approver_agent_id'))))
    except Exception:
        pass
    approver = approver if approver and approver.is_active and approver.role == AgentRole.ADMIN else None
    who = c.get('approver_name') or (approver.name if approver else 'the approver')

    async def settle(status, reply, task=None):
        row.status, row.decided_at, row.decision_message_id = status, t, message.id
        if task:
            await _task(db, row.order_id, *task)
        await db.commit()
        return reply, True

    if act == 'l':
        row.decision_message_id, row.later_count = message.id, row.later_count + 1
        if row.later_count >= _int(c, 'max_later', 3):
            return await settle('unanswered', f'Okay. I will stop asking about order {num}. It stays on the dashboard.')
        minutes = _int(c, 'later_minutes', 120)
        row.next_ask_at, row.decided_at = t + timedelta(minutes=minutes), t
        return await settle('later', f'Okay, I will ask again about order {num} in about {minutes} minutes.')
    if mode == 'shadow':
        return await settle('received' if act == 'r' else 'not_received', f'Test mode: nothing was changed. Order {num}')
    if act == 'n':
        await _audit(db, row.order_id, OrderAuditAction.DETAILS_UPDATED, approver.id if approver else None,
            f'{who} reported on WhatsApp that this payment has not arrived; no funds recorded.',
            {'approval_id': str(row.id), 'decision': 'not_received', 'channel': 'whatsapp', 'payment_verified': False})
        payment = await db.get(Payment, row.payment_id)
        amount = f'the {money(row.amount, payment.currency)}' if payment else 'the'
        log.info('payment_dispute_opened', approval_id=str(row.id), order_id=str(row.order_id))
        # Owned by the founder (TASK_OWNER), so owed_alerts sends it; Mira sees payment_not_received (see disputes).
        return await settle('not_received', 'Noted. Nothing changed. The team will check.', (
            'Approver says payment not received', f'{who} says {amount} payment for order {num} has not arrived in the bank. '
            'Nothing was changed and no customer message was sent; Mira tells the customer the team is checking with the bank. '
            'Check the bank, then ask the customer for the UTR, call them, or cancel the order.'))
    # act == 'r' in live: every fact is re-checked under Order -> Payment locks.
    order = await db.scalar(select(Order).where(Order.id == row.order_id).with_for_update().execution_options(populate_existing=True))
    payment = await db.scalar(select(Payment).where(Payment.id == row.payment_id).with_for_update().execution_options(populate_existing=True))
    att = await db.get(OrderAttachment, row.attachment_id)
    if payment and payment.status == TransactionStatus.SUCCESS:
        return await settle('closed', f'Already done. Order {num} was already marked received.')
    if (not order or not payment or payment.order_id != order.id or payment.status != TransactionStatus.PENDING
            or payment.payment_type == PaymentType.REFUND or order.status in CLOSED):
        return await settle('closed', f'Nothing changed. Order {num} no longer has a payment waiting for a check.')
    if payment.amount != row.amount:
        return await settle('closed', f'Nothing changed. The amount on order {num} changed after this check was sent. The team will check.', (
            'Payment amount changed after approval request', f'The amount on order {num} changed after the approver was asked. Nothing was verified.'))
    if not att or att.order_id != order.id or not row.image_sha256:
        return await settle('closed', f'Nothing changed. This screenshot is no longer linked to order {num}.')
    if await duplicate_of(db, row.image_sha256, order.id, row.id):
        return await settle('duplicate', f'Nothing changed. This screenshot was already used for another payment. The team will check.', (
            'Payment screenshot already used', f'The approver tapped Received for order {num} but this image already backs another payment. Nothing was changed.'))
    if not approver:
        await db.rollback()
        log.error('payment_approval_agent_unusable', approval_id=str(rid))
        return f'Nothing changed. The approver account is not set up for order {num}. The team will check.', False
    row.status, row.decided_at, row.decision_message_id = 'received', t, message.id
    payment.gateway_response = {**(payment.gateway_response or {}), 'approval': {'channel': 'whatsapp', 'approval_id': str(rid)}}
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        await _duplicate(rid, message.id, t)
        return f'Nothing changed. This screenshot was already used for another payment. The team will check.', True
    await mark_reviewed(db, order.id, attachment_id=att.id)
    await _audit(db, order.id, OrderAuditAction.VERIFIED_BY_ADMIN, approver.id,
        f'Payment {money(payment.amount, payment.currency)} verified by {who} on WhatsApp',
        {'event': 'payment_verified', 'channel': 'whatsapp', 'approval_id': str(row.id), 'attachment_id': str(att.id)})
    await db.flush()  # autoflush is off and verify_payment re-reads the payment
    from app.services.payment_service import PaymentService
    amount, currency, payment_id = payment.amount, payment.currency, payment.id
    try:
        await PaymentService(db).verify_payment(payment_id, approver.id, proof_attachment_id=att.id)  # commits everything above
    except Exception:
        await db.rollback()
        raise
    try:
        from app.queue.client import enqueue
        await enqueue('continue_verified_payment_task', str(payment_id))
    except Exception:
        log.warning('payment_approval_continuation_uses_recovery', order_id=str(order.id))
    return f'Done. Order {num}, amount {money(amount, currency)} marked received.', True


async def _tap(message, channel, cfg, mode, c, reply_id):
    parts = reply_id.split(':')
    try:
        row_id = UUID(parts[1])
        if len(parts) != 4 or parts[2] not in TITLES or not parts[3]:
            raise ValueError
    except (ValueError, IndexError):
        log.warning('payment_approval_malformed_payload')
        return True
    reply, again = None, False
    async with async_session_maker() as db:
        row = await db.scalar(select(PA).where(PA.id == row_id).with_for_update().execution_options(populate_existing=True))
        if (row is None or not hmac.compare_digest(row.button_token.encode(), parts[3].encode('utf-8', 'replace'))
                or not _same(row.approver_phone, message.from_) or str(channel.id) != str(cfg.get('channel_id'))):
            log.warning('payment_approval_tap_rejected', approval_id=str(row_id))
            await db.rollback()
            return True
        if row.decision_message_id == message.id:
            await db.rollback()
            return True  # a retransmission of the tap that already decided this row
        if row.status not in DECIDABLE:
            reply = 'This one is already done. Nothing changed.'
        elif row.mode != mode:
            reply = 'Payment checks are not active for this request. Nothing changed.'
        else:
            reply, again = await _apply(db, row, parts[2], message, c, mode)
    await _say(channel, message.from_, reply)
    if again:
        await _tick_quietly()
    return True


async def intercept(message, parsed, channel):
    """True when the approver's message was consumed here. Ordinary customers cost one config read.

    Only a paycheck: tap may raise (the durable inbox then retries it); anything else fails open."""
    reply_id = parsed.get('reply_id') if isinstance(parsed, dict) else None
    try:
        return await _intercept(message, parsed, channel)
    except Exception as exc:
        if isinstance(reply_id, str) and reply_id.startswith('paycheck:'):
            raise
        log.error('payment_approval_intercept_failed', error_type=type(exc).__name__)
        return False


async def _intercept(message, parsed, channel):
    reply_id = parsed.get('reply_id') if isinstance(parsed, dict) else None
    tap = isinstance(reply_id, str) and reply_id.startswith('paycheck:')
    try:
        async with async_session_maker() as db:
            cfg = await pilot.config(db)
        mode, c = conf(cfg)
    except Exception as exc:
        log.error('payment_approval_config_unreadable', error_type=type(exc).__name__)
        if tap:
            raise
        return False
    if mode == 'off' and not tap:
        return False
    is_approver = _same(c.get('approver_phone'), message.from_) if c.get('approver_phone') else False
    if tap and not is_approver:
        log.warning('payment_approval_tap_from_other_sender')
        return True
    if not is_approver:
        return False
    if str(channel.id) != str(cfg.get('channel_id')):
        if tap:
            log.warning('payment_approval_tap_on_other_channel')
        return tap
    try:
        await _heard(message, now())
    except Exception as exc:
        log.warning('payment_approval_inbound_not_recorded', error_type=type(exc).__name__)
    if tap:
        return await _tap(message, channel, cfg, mode, c, reply_id)
    try:
        await _say(channel, message.from_, f'Only the buttons work here. Payment checks waiting: {await _waiting(mode)}')
        await _tick_quietly()
    except Exception as exc:
        log.error('payment_approval_text_failed', error_type=type(exc).__name__)
    return True
