"""Conversation decisions with no provider or commercial side effects."""
import re


def payment_acceptance(text, *, explicit=False):
    """Only an affirmative/send request; the caller still binds the current offer.

    Conservative grammar rejects changed terms/negation/questions. This does not
    classify payment as received and does not itself authorize a new quote.
    """
    value = re.sub(r'[.!🙏👍]+$', '', text.strip().lower()).strip()
    value = re.sub(r'\s+', ' ', value)
    if not explicit and value in {'confirm payment', 'confirm order', 'yes', 'yes please', 'haan', 'ha', 'han'}:
        return True
    patterns = (
        r'(?:(?:ok|okay|yes|haan|ha|ji)[, ]+)?(?:please )?send (?:me )?(?:the )?(?:(?:whatsapp )?payment (?:link|request|interface)|link|request|it)(?: please)?',
        r'(?:can|could|would) you (?:please )?send (?:me )?(?:the )?(?:whatsapp )?payment (?:link|request|interface)(?: please)?\??',
        r'(?:haan[, ]+|ha[, ]+|ji[, ]+)?(?:(?:payment (?:link|request|interface)|link|request) )?(?:bhej(?:o|iye)?|bhej (?:dijiye|dijiyega|do|dijiye ji))(?: please)?',
    )
    # A request can explicitly defer paying without deferring sending the request.
    value = re.sub(r'(?:[, ]+)(?:main|mai|mein) baad (?:main|mein|me) (?:karta|karunga|kar dunga)(?: (?:huu|hu|hoon))?$', '', value)
    value = re.sub(r"(?:[, ]+)(?:i(?:'ll| will) pay (?:it )?later)$", '', value)
    return any(re.fullmatch(pattern, value) for pattern in patterns)


def closing_ack(text):
    value = re.sub(r'[.!🙏👍😊✨]+', ' ', text.lower()).strip()
    return bool(re.fullmatch(
        r'(?:(?:ok|okay|oky|okk|okkk|ji|yes|ha|haan|han|thanks|thank you|thankyou|shukriya|dhanyawad|so much|sir|maam|ma\x27am|madam|theek hai|thik hai)\s*)+', value))


async def completion_context(db, session, run):
    """Bind a semantic end-of-turn decision to all unhandled inbound messages.

    No spelling whitelist determines whether a customer is finished. The model
    decides from context; the gateway checks coverage and operational boundaries.
    Previously accepted silent turns are a boundary too, without pretending we
    sent a reply or advancing the WhatsApp service window.
    """
    from sqlalchemy import select
    from app.models import Message, SenderType, MessageType
    from app.models.customer_pilot import PilotRun, PilotOutbound
    from app.services.customer_pilot_policy import redact_sensitive_text
    blocked = {'messages': [], 'allowed_reasons': []}
    if not session.last_reply_at or not run:
        return blocked
    trigger = await db.get(Message, run.message_id)
    if not trigger or trigger.sender_type != SenderType.CUSTOMER:
        return blocked
    latest = await db.scalar(select(Message).where(Message.conversation_id == session.conversation_id,
        Message.sender_type == SenderType.AI, Message.created_at <= trigger.created_at)
        .order_by(Message.created_at.desc(), Message.id.desc()).limit(1))
    if not latest or latest.failed_at:
        return blocked
    previous = await db.scalar(select(PilotRun).join(PilotOutbound, PilotOutbound.run_id == PilotRun.id)
        .where(PilotOutbound.provider_id == latest.whatsapp_message_id).limit(1))
    cutoff = session.last_reply_at
    ended_at = await db.scalar(select(Message.created_at).join(PilotRun, PilotRun.message_id == Message.id)
        .where(PilotRun.session_id == session.id, PilotRun.status == 'no_reply',
            Message.created_at < trigger.created_at).order_by(Message.created_at.desc()).limit(1))
    if ended_at:
        cutoff = max(cutoff, ended_at)
    messages = list(await db.scalars(select(Message).where(Message.conversation_id == session.conversation_id,
        Message.sender_type == SenderType.CUSTOMER, Message.created_at > cutoff,
        Message.created_at <= trigger.created_at).order_by(Message.created_at).limit(31)))
    if not messages or len(messages) > 30:
        return blocked
    result = {'messages': [{'id': str(m.id), 'text': redact_sensitive_text(m.content or '')[:1200]} for m in messages],
        'allowed_reasons': []}
    if any(m.message_type != MessageType.TEXT or not (m.content or '').strip()
        or actionable_text(m.content) for m in messages):
        return result
    for message in messages:
        if not message.reply_to_message_id and not message.reply_to_whatsapp_id:
            continue
        # A thanks quoting the answer we just gave can close a turn. A quoted
        # yes/design selection, older question or unresolved reference cannot.
        quotes_latest = (message.reply_to_message_id == latest.id if message.reply_to_message_id
            else message.reply_to_whatsapp_id == latest.whatsapp_message_id)
        if not quotes_latest or latest.message_type != MessageType.TEXT or payment_acceptance(message.content):
            return result
    # A yes after a question/offer is an answer requiring action, not a closing
    # acknowledgement. Explicitly deferring or declining can end that exchange.
    reasons = ['customer_will_return', 'declined']
    if '?' not in (latest.content or '') and not (previous and (previous.proposal or {}).get('_payment_offer')):
        reasons.insert(0, 'acknowledgement')
    result['allowed_reasons'] = reasons
    return result


def actionable_text(text):
    """Additional fail-closed guards, not the semantic conversation classifier."""
    return bool('?' in text or payment_acceptance(text, explicit=True) or re.search(
        r'\b(?:what|why|where|when|how|which|price|cost|refund|cancel|change|update|batao|kitna|kab|kahan)\b'
        r'|\b(?:please|pls|plz|can you|could you|send me|bhej do)\b', text, re.I))


async def may_end_turn(db, session, run, decision=None):
    state = await completion_context(db, session, run)
    if not state['allowed_reasons']:
        return False
    if decision is None:
        # Compatibility only for workers already in flight at rollout. New
        # model schemas require the explicit semantic decision.
        return ('acknowledgement' in state['allowed_reasons']
            and all(closing_ack(m['text']) for m in state['messages']))
    actual = [m['id'] for m in state['messages']]
    if len(decision.message_ids) != len(set(decision.message_ids)) or set(decision.message_ids) != set(actual):
        return False
    if decision.reason not in state['allowed_reasons']:
        return False
    # A bare affirmative cannot be relabelled as deferral to bypass an offer.
    if decision.reason != 'acknowledgement' and all(closing_ack(m['text']) for m in state['messages']):
        return False
    return True
