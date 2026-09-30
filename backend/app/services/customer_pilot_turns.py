"""Conversation decisions with no provider or commercial side effects."""
import re


def payment_acceptance(text):
    """Only an affirmative/send request; the caller still binds the current offer.

    Conservative grammar rejects changed terms/negation/questions. This does not
    classify payment as received and does not itself authorize a new quote.
    """
    value = re.sub(r'[.!🙏👍]+$', '', text.strip().lower()).strip()
    if value in {'confirm payment', 'confirm order', 'yes', 'yes please', 'haan', 'ha', 'han', 'send payment link', 'send link'}:
        return True
    patterns = (
        r'(?:yes[, ]+|haan[, ]+|ha[, ]+)?(?:please )?send (?:me )?(?:the )?(?:payment (?:link|request)|link|request|it)(?: please)?',
        r'(?:haan[, ]+|ha[, ]+|ji[, ]+)?(?:(?:payment (?:link|request)|link|request) )?(?:bhej(?:o|iye)?|bhej (?:dijiye|dijiyega|do|dijiye ji))(?: please)?',
    )
    # A request can explicitly defer paying without deferring sending the request.
    value = re.sub(r'(?:[, ]+)(?:main|mai|mein) baad (?:main|mein|me) (?:karta|karunga|kar dunga)(?: (?:huu|hu|hoon))?$', '', value)
    value = re.sub(r"(?:[, ]+)(?:i(?:'ll| will) pay (?:it )?later)$", '', value)
    return any(re.fullmatch(pattern, value) for pattern in patterns)


def closing_ack(text):
    value = re.sub(r'[.!🙏👍😊✨]+', ' ', text.lower()).strip()
    return bool(re.fullmatch(
        r'(?:(?:ok|okay|oky|okk|okkk|ji|yes|ha|haan|han|thanks|thank you|thankyou|shukriya|dhanyawad|so much|sir|maam|ma\x27am|madam|theek hai|thik hai)\s*)+', value))


async def may_end_turn(db, session, run):
    """The model chooses silence; never discard an unanswered burst or offer."""
    from sqlalchemy import select
    from app.models import Message, SenderType, MessageType
    from app.models.customer_pilot import PilotRun, PilotOutbound
    if not session.last_reply_at:
        return False
    latest = await db.scalar(select(Message).where(Message.conversation_id == session.conversation_id,
        Message.sender_type == SenderType.AI).order_by(Message.created_at.desc()).limit(1))
    if not latest or latest.failed_at or '?' in (latest.content or ''):
        return False
    previous = await db.scalar(select(PilotRun).join(PilotOutbound, PilotOutbound.run_id == PilotRun.id)
        .where(PilotOutbound.provider_id == latest.whatsapp_message_id).limit(1))
    if previous and (previous.proposal or {}).get('_payment_offer'):
        return False
    trigger = await db.get(Message, run.message_id)
    if not trigger:
        return False
    messages = list(await db.scalars(select(Message).where(Message.conversation_id == session.conversation_id,
        Message.sender_type == SenderType.CUSTOMER, Message.created_at > session.last_reply_at,
        Message.created_at <= trigger.created_at).order_by(Message.created_at).limit(31)))
    return bool(messages and len(messages) <= 30 and all(m.message_type == MessageType.TEXT and not m.reply_to_message_id and not m.reply_to_whatsapp_id and closing_ack(m.content) for m in messages))
