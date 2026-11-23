"""Semantic checkout evidence, bound to immutable sent terms and a complete turn.

The model interprets language; this gateway controls the quote, identity, chronology
and permitted action. Customer text never supplies a charge amount or offer ID.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import re
from uuid import UUID

from sqlalchemy import String, select
from app.models import Message, MessageType, SenderType
from app.models.customer_pilot import PilotRun as Run, PilotOutbound as Outbound
from app.services.customer_pilot_policy import QuoteSpec, compute_quote, same_quote_spec


def _now():
    return datetime.now(timezone.utc)


async def invitation_context(db, conv, session):
    from app.services import customer_pilot as pilot
    cutoff = pilot.context_start(await pilot.config(db), session)
    row = (await db.execute(select(Run, Message).join(Outbound, Outbound.run_id == Run.id)
        .join(Message, Message.whatsapp_message_id == Outbound.provider_id).where(
            Run.session_id == session.id, Run.status == 'sent', Outbound.status == 'sent',
            Outbound.payload['type'].astext == 'text',
            Outbound.payload['_payment_offer'].astext == Run.id.cast(String),
            Message.conversation_id == conv.id, Message.sender_type == SenderType.AI,
            Message.created_at >= cutoff,
            (Message.failed_at.is_(None) | Message.delivered_at.is_not(None) | Message.read_at.is_not(None)))
        .order_by(Message.created_at.desc(), Message.id.desc()).limit(1))).first()
    if not row:
        return {'already_invited': False}
    invitation_run, message = row
    return {'already_invited': True, 'message_id': str(message.id),
        'quote_run_id': str(invitation_run.id), 'quote_spec': (invitation_run.quote or {}).get('spec'),
        'sent_at': message.created_at.isoformat()}


async def latest_sent_quote(db, session, before=None):
    """Latest actually sent structured quote, even if its disclosure is incomplete.

    Keeping incomplete/newer terms prevents an older offer being silently revived.
    Quote age is not customer intent. Current prices and the sending window are
    revalidated separately, without forgetting unchanged terms after one hour.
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
            'sent_at': message.created_at.isoformat(),
            'payment_question': formal_offer, 'disclosed': disclosed, 'current_prices': current_prices,
            'failed': failed, 'total_paise': quote.total_paise, 'pay_now_paise': quote.pay_now_paise,
            'balance_paise': quote.balance_paise}

        candidate = candidate or result
        if disclosed or failed or not current_prices:
            return result
    return candidate


def unavailable(reason, message):
    return {'decision_allowed': False, 'reason': reason, 'blocker_message': message,
        'quote': None, 'customer_messages': [], 'review_messages': [],
        'authorization_expires_at': None}


async def evidence_context(db, conv, session, quote, burst, seller):
    """Shared customer/staff evidence. No language classifier or quote-age timer.

    Review all intervening messages, including human changes to the terms, not
    just the short customer burst. An incomplete review never silently revives
    an old agreement. Deadlines come from the customer window, never staff work.
    """
    from app.services import customer_pilot as pilot
    from app.models.conversation import ConversationStatus
    if session.status == 'stopped' or conv.status == ConversationStatus.CLOSED:
        return unavailable('chat_closed', 'The conversation is closed or the customer has opted out.')
    deadline = conv.last_customer_message_at + timedelta(hours=23) if conv.last_customer_message_at else None
    if not deadline or deadline <= pilot.now():
        return unavailable('window_closed', 'The customer needs to message again before a native payment request can be sent.')
    if not quote:
        return unavailable('quote_missing', 'The agreed card, service, total and advance need to be established in this conversation.')
    latest = await latest_sent_quote(db, session)
    if not latest or latest['spec'] != quote['spec']:
        return unavailable('terms_changed', 'The quoted card or service has changed. Review the current terms with the customer.')
    if not quote['disclosed'] or not quote['current_prices'] or not latest['current_prices']:
        return unavailable('terms_not_current', 'Review the current total and advance with the customer before preparing payment.')
    if quote['failed'] or latest['failed']:
        return unavailable('quote_failed', 'The price message failed to reach the customer. Send the current terms first.')
    cutoff = pilot.context_start(await pilot.config(db), session)
    if not burst or len(burst) > 30 or any(m.created_at < cutoff for m in burst):
        return unavailable('customer_evidence_missing', 'The complete current customer request needs review before payment.')
    rows = list(await db.scalars(select(Message).where(Message.conversation_id == conv.id,
        Message.created_at >= datetime.fromisoformat(quote['sent_at']))
        .order_by(Message.created_at, Message.id).limit(81)))
    if len(rows) > 80 or sum(len(m.content or '') for m in rows) > 24000:
        return unavailable('review_incomplete', 'There is more discussion after this quote than Mira can review in one payment task. Review and restate the current terms first.')
    def item(m):
        return {'id': str(m.id), 'text': pilot.clean_context_text(m.content or ''),
            'type': m.message_type.value, 'speaker': m.sender_type.value,
            'reply_to_message_id': str(m.reply_to_message_id) if m.reply_to_message_id else None,
            'reply_to_whatsapp_id': m.reply_to_whatsapp_id}
    return {'quote': quote, 'customer_messages': [item(m) for m in burst],
        'review_messages': [item(m) for m in rows],
        'latest_seller_message_id': str(seller.id) if seller else None,
        'authorization_expires_at': deadline.isoformat(),
        'decision_allowed': True, 'reason': None, 'blocker_message': None}


async def unanswered_burst(db, conv, session, trigger):
    """(cutoff, customer messages since Mira last answered or ended a turn, ending at the trigger)."""
    cutoff = session.last_reply_at or session.created_at
    silent = await db.scalar(select(Message.created_at).join(Run, Run.message_id == Message.id).where(
        Run.session_id == session.id, Run.status == 'no_reply', Message.created_at < trigger.created_at)
        .order_by(Message.created_at.desc()).limit(1))
    if silent:
        cutoff = max(cutoff, silent)
    burst = list(await db.scalars(select(Message).where(Message.conversation_id == conv.id,
        Message.sender_type == SenderType.CUSTOMER, Message.created_at > cutoff,
        Message.created_at <= trigger.created_at).order_by(Message.created_at, Message.id).limit(31)))
    return cutoff, burst


async def checkout_context(db, conv, session, run):
    if not run:
        return None
    trigger = await db.get(Message, run.message_id)
    if not trigger or trigger.sender_type != SenderType.CUSTOMER or trigger.conversation_id != conv.id:
        return None
    quote = await latest_sent_quote(db, session, trigger.created_at)
    if not quote:
        return None
    burst = (await unanswered_burst(db, conv, session, trigger))[1]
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
    return await evidence_context(db, conv, session, quote, burst, latest_seller)


async def validate_payment_decision(db, conv, session, run, decision, proposed_quote, *, context=None, bare_ack_strict=False):
    """Return trusted source/preparation/evidence or a stable rejection reason."""
    if decision.kind == 'direct_close':
        return None, 'direct_close_has_its_own_gateway'  # validated only by customer_pilot_direct_close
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
    if bare_ack_strict and not affirmative_only:
        # qr_moment_v2: "hmm", "acha", a thumbs-up are acknowledgements too. Labelling them explicit_request cannot
        # skip the binding to an actual payment question.
        from app.services.customer_pilot_qr_moment import bare_ack
        affirmative_only = all(bare_ack(m['text']) for m in context['customer_messages'])
    source_sent = datetime.fromisoformat(quoted['sent_at'])
    # The commercial quote and the actual payment question are different facts.
    # Staff may rephrase the question without creating another structured quote.
    # Mira interprets meaning; the gateway checks speaker, identity and chronology.
    question_id = decision.payment_question_message_id or quoted['quote_message_id']
    question = None
    if decision.kind == 'accept_offer' or affirmative_only:
        question = await db.get(Message, UUID(question_id))
        if (not question or question.conversation_id != conv.id
            or question.sender_type not in {SenderType.AI, SenderType.AGENT}
            or question.message_type != MessageType.TEXT or not (question.content or '').strip()
            or question.created_at < source_sent
            or question_id not in {m['id'] for m in context['review_messages']}
            or (question.failed_at and not (question.delivered_at or question.read_at))
            or (not decision.payment_question_message_id and not quoted['payment_question'])):
            return None, 'affirmative_not_bound_to_payment_question'
    for item in context['customer_messages']:
        m = await db.get(Message, UUID(item['id']))
        if (m.message_type != MessageType.TEXT or not (m.content or '').strip()
            or (m.provider_sent_at and m.provider_sent_at < source_sent.replace(microsecond=0))):
            return None, 'unsupported_or_delayed_customer_message'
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
            targets_offer = bool(target and str(target.id) == question_id)
            if question.created_at >= m.created_at or not (targets_offer or (
                not target and context['latest_seller_message_id'] == question_id)):
                return None, 'affirmative_not_bound_to_payment_question'
    source = await db.get(Run, UUID(quoted['quote_run_id']))
    prepared = (source.proposal or {}).get('_payment_offer') or {'quote': quoted['spec'], 'address': None, 'mechanism': 'native'}
    return {'source': source, 'prepared': prepared,
        'evidence': {'kind': decision.kind, 'quote_run_id': quoted['quote_run_id'],
            'payment_question_message_id': question_id if question else None,
            'quote_message_id': quoted['quote_message_id'], 'customer_message_ids': actual,
            'review_message_ids': [m['id'] for m in context['review_messages']],
            'authorization_expires_at': context['authorization_expires_at'],
            'reason': 'customer_accepted_current_terms'}}, None
