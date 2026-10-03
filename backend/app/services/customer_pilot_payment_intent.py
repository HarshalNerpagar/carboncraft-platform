"""Semantic checkout evidence, bound to immutable sent terms and a complete turn.

The model interprets language; this gateway controls the quote, identity, chronology
and permitted action. Customer text never supplies a charge amount or offer ID.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import re
from uuid import UUID

from sqlalchemy import select
from app.models import Message, MessageType, SenderType
from app.models.customer_pilot import PilotRun as Run, PilotOutbound as Outbound
from app.services.customer_pilot_policy import QuoteSpec, compute_quote, same_quote_spec


def _now():
    return datetime.now(timezone.utc)


async def latest_sent_quote(db, session, before=None):
    """Latest actually sent structured quote, even if its disclosure is incomplete.

    Keeping incomplete/newer terms prevents an older offer being silently revived.
    Freshness uses actual message send time, not when model work was queued.
    """
    before = before or _now()
    from app.services import customer_pilot as pilot
    cutoff = pilot.context_start(await pilot.config(db), session)
    rows = (await db.execute(select(Run, Message, Outbound).join(Outbound, Outbound.run_id == Run.id)
        .join(Message, Message.whatsapp_message_id == Outbound.provider_id).where(
            Run.session_id == session.id, Run.status == 'sent', Run.quote.is_not(None),
            Outbound.status == 'sent', Outbound.payload['type'].astext == 'text',
            Message.conversation_id == session.conversation_id, Message.sender_type == SenderType.AI,
            Message.created_at >= cutoff, Message.created_at < before)
        .order_by(Message.created_at.desc(), Message.id.desc()).limit(30))).all()
    current_spec, candidate = None, None
    for run, message, outbound in rows:
        try:
            spec = QuoteSpec.model_validate(run.quote['spec'])
            quote = compute_quote(spec)
        except (ValueError, KeyError, TypeError):
            return None
        if current_spec is not None and spec != current_spec:
            break
        current_spec = spec
        text = message.content or ''
        amounts = {int(Decimal(v.replace(',', '')) * 100) for v in re.findall(
            r'(?:₹|\binr|\brs\.?)\s*(\d[\d,]*(?:\.\d{1,2})?)(?!\d|\.\d)', text, re.I)}
        disclosed = {quote.total_paise, quote.pay_now_paise} <= amounts
        persisted = run.quote
        current_prices = all(persisted.get(k) == getattr(quote, k) for k in ('total_paise', 'pay_now_paise', 'balance_paise'))
        failed = bool(message.failed_at and not (message.delivered_at or message.read_at))
        formal_offer = outbound.payload.get('_payment_offer') == str(run.id)
        result = {'quote_run_id': str(run.id), 'quote_message_id': str(message.id),
            'quote_whatsapp_id': message.whatsapp_message_id, 'spec': spec.model_dump(),
            'sent_at': message.created_at.isoformat(), 'expires_at': (message.created_at + timedelta(hours=1)).isoformat(),
            'payment_question': formal_offer, 'disclosed': disclosed, 'current_prices': current_prices,
            'failed': failed, 'total_paise': quote.total_paise, 'pay_now_paise': quote.pay_now_paise,
            'balance_paise': quote.balance_paise}

        candidate = candidate or result
        if disclosed or failed or not current_prices:
            return result
    return candidate


async def checkout_context(db, conv, session, run):
    if not run:
        return None
    trigger = await db.get(Message, run.message_id)
    if not trigger or trigger.sender_type != SenderType.CUSTOMER or trigger.conversation_id != conv.id:
        return None
    quote = await latest_sent_quote(db, session, trigger.created_at)
    if not quote:
        return None
    from app.services.customer_pilot import clean_context_text
    cutoff = session.last_reply_at or session.created_at
    silent = await db.scalar(select(Message.created_at).join(Run, Run.message_id == Message.id).where(
        Run.session_id == session.id, Run.status == 'no_reply', Message.created_at < trigger.created_at)
        .order_by(Message.created_at.desc()).limit(1))
    if silent:
        cutoff = max(cutoff, silent)
    burst = list(await db.scalars(select(Message).where(Message.conversation_id == conv.id,
        Message.sender_type == SenderType.CUSTOMER, Message.created_at > cutoff,
        Message.created_at <= trigger.created_at).order_by(Message.created_at, Message.id).limit(31)))
    # Explicit WhatsApp replies identify the actual question being accepted.
    # An older offer remains usable only if its terms still equal the newest
    # structured commercial terms; a changed quote is never resurrected.
    for m in burst:
        target = await db.get(Message, m.reply_to_message_id) if m.reply_to_message_id else None
        if not target and m.reply_to_whatsapp_id:
            target = await db.scalar(select(Message).where(Message.whatsapp_message_id == m.reply_to_whatsapp_id,
                Message.conversation_id == conv.id))
        if target and target.conversation_id == conv.id:
            candidate = await latest_sent_quote(db, session, target.created_at + timedelta(microseconds=1))
            if (candidate and candidate['quote_message_id'] == str(target.id) and candidate['payment_question']
                and candidate['spec'] == quote['spec'] and candidate['disclosed'] and candidate['current_prices']
                and not candidate['failed']):
                quote = candidate
                break
    latest_seller = await db.scalar(select(Message).where(Message.conversation_id == conv.id,
        Message.sender_type != SenderType.CUSTOMER, Message.created_at < trigger.created_at)
        .order_by(Message.created_at.desc(), Message.id.desc()).limit(1))
    return {'quote': quote, 'customer_messages': [{'id': str(m.id), 'text': clean_context_text(m.content or '')[:1200],
        'type': m.message_type.value, 'reply_to_message_id': str(m.reply_to_message_id) if m.reply_to_message_id else None,
        'reply_to_whatsapp_id': m.reply_to_whatsapp_id} for m in burst],
        'latest_seller_message_id': str(latest_seller.id) if latest_seller else None,
        'decision_allowed': bool(burst and len(burst) <= 30 and quote['disclosed'] and quote['current_prices']
            and not quote['failed'] and _now() < datetime.fromisoformat(quote['expires_at']))}


def contradicts_acceptance(text):
    """Additional explicit change/refusal guard; never an affirmative whitelist."""
    return bool(re.search(r'\b(?:cancel|refund|change|instead|dont|don\x27t|do not|not now|later|tomorrow|wait|stop|'
        r'nahi|nahin|mat|ruk|baad|kal|badal|ruko|but|lekin|magar)\b', text, re.I))


async def validate_payment_decision(db, conv, session, run, decision, proposed_quote, *, context=None):
    """Return trusted source/preparation/evidence or a stable rejection reason."""
    context = context if context is not None else await checkout_context(db, conv, session, run)
    if not context or not context['decision_allowed']:
        return None, 'no_current_disclosed_quote'
    quoted = context['quote']
    if decision.quote_run_id != quoted['quote_run_id']:
        return None, 'quote_superseded_or_wrong'
    actual = [m['id'] for m in context['customer_messages']]
    if len(decision.message_ids) != len(set(decision.message_ids)) or set(decision.message_ids) != set(actual):
        return None, 'incomplete_customer_burst'
    if proposed_quote and not same_quote_spec(quoted['spec'], proposed_quote.spec):
        return None, 'quote_terms_changed'
    from app.services.customer_pilot_turns import closing_ack
    affirmative_only = all(closing_ack(m['text']) for m in context['customer_messages'])
    source_sent = datetime.fromisoformat(quoted['sent_at'])
    for item in context['customer_messages']:
        m = await db.get(Message, UUID(item['id']))
        if (m.message_type != MessageType.TEXT or not (m.content or '').strip()
            or (m.provider_sent_at and m.provider_sent_at < source_sent)):
            return None, 'unsupported_or_delayed_customer_message'
        if contradicts_acceptance(m.content):
            return None, 'customer_changed_or_deferred_terms'
        # An explicit send request may quote a trust/process answer. It must not
        # accept a DIFFERENT commercial quote hidden in that reply target.
        target = await db.get(Message, m.reply_to_message_id) if m.reply_to_message_id else None
        if not target and m.reply_to_whatsapp_id:
            target = await db.scalar(select(Message).where(Message.whatsapp_message_id == m.reply_to_whatsapp_id,
                Message.conversation_id == conv.id))
        if (m.reply_to_message_id or m.reply_to_whatsapp_id) and (not target or target.conversation_id != conv.id):
            return None, 'unresolved_reply_target'
        if target and target.id != UUID(quoted['quote_message_id']):
            target_run = await db.scalar(select(Run).join(Outbound, Outbound.run_id == Run.id).where(
                Outbound.provider_id == target.whatsapp_message_id, Outbound.status == 'sent', Run.quote.is_not(None)).limit(1))
            if target_run and not same_quote_spec(target_run.quote.get('spec'), QuoteSpec.model_validate(quoted['spec'])):
                return None, 'customer_quoted_other_offer'
        if decision.kind == 'accept_offer' or affirmative_only:
            targets_offer = bool(target and str(target.id) == quoted['quote_message_id'])
            if not quoted['payment_question'] or not (targets_offer or (
                not target and context['latest_seller_message_id'] == quoted['quote_message_id'])):
                return None, 'affirmative_not_bound_to_payment_question'
    source = await db.get(Run, UUID(quoted['quote_run_id']))
    prepared = (source.proposal or {}).get('_payment_offer') or {'quote': quoted['spec'], 'address': None, 'mechanism': 'native'}
    return {'source': source, 'prepared': prepared,
        'evidence': {'kind': decision.kind, 'quote_run_id': quoted['quote_run_id'],
            'quote_message_id': quoted['quote_message_id'], 'customer_message_ids': actual,
            'reason': 'customer_accepted_current_terms'}}, None
