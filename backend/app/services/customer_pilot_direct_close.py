"""Owner brain direct close: a clear request to buy or pay gets the QR in the same turn.

Consent here is never a model claim. The gateway needs the proposal's own valid
quote, a decision naming every unanswered customer message, and a strict code
check of that whole burst (customer_pilot_turns.direct_close_ready). After that
the existing payment gateway applies unchanged: lease, revision guard, outbox,
order and ledger checks, and one order per quote. Direct QR only.
"""
from datetime import timedelta

from sqlalchemy import select

from app.models import Message, MessageType, SenderType
from app.models.conversation import ConversationStatus
from app.models.customer_pilot import PilotRun as Run, PilotOutbound as Outbound
from app.services.customer_pilot_policy import same_quote_spec
from app.services.customer_pilot_turns import direct_close_ready

MAX_BURST = 10


async def burst_check(db, cfg, conv, session, run):
    """(unanswered customer messages, None) when a direct close is possible, else (None, reason)."""
    from app.services import customer_pilot as pilot
    from app.services.customer_pilot_payment_intent import unanswered_burst
    if (cfg.get('payment_mechanism') != 'direct_upi_qr' or not cfg.get('real_payments')
        or not (cfg.get('direct_qr') or {}).get('ready')):
        return None, 'direct_qr_unavailable'
    trigger = await db.get(Message, run.message_id) if run else None
    if not trigger or trigger.sender_type != SenderType.CUSTOMER or trigger.conversation_id != conv.id:
        return None, 'no_customer_trigger'
    if session.status == 'stopped' or conv.status == ConversationStatus.CLOSED:
        return None, 'chat_closed'
    deadline = conv.last_customer_message_at + timedelta(hours=23) if conv.last_customer_message_at else None
    if not deadline or deadline <= pilot.now():
        return None, 'window_closed'
    cutoff, burst = await unanswered_burst(db, conv, session, trigger)
    start = pilot.context_start(cfg, session)
    if not 0 < len(burst) <= MAX_BURST or trigger.id not in {m.id for m in burst} or any(m.created_at < start for m in burst):
        return None, 'customer_evidence_missing'
    if any(m.message_type != MessageType.TEXT or not (m.content or '').strip() for m in burst):
        return None, 'unsupported_customer_message'
    # A teammate's reply since Mira last answered may have moved the terms.
    if await db.scalar(select(Message.id).where(Message.conversation_id == conv.id,
        Message.sender_type == SenderType.AGENT, Message.created_at > cutoff,
        Message.created_at <= trigger.created_at).limit(1)):
        return None, 'human_reply_after_last_answer'
    if not direct_close_ready([m.content for m in burst]):
        return None, 'no_clear_buy_request'
    return burst, None


_OTHER_ACTIONS = ('request_human', 'design_request', 'design_ids', 'resource_ids', 'tasks', 'order_change',
                  'shipping_address', 'button_ids')


def promote(proposal, quote, offered, owner):
    """C2b (24 Nov 2026): the base brain often answers a clear ask to pay with an offer turn instead of the direct close
    its policy describes. When the gateway offered a direct close for this burst and the offer is a plain advance quote
    with nothing else attached, return the proposal as a direct close (the server's QR text carries the terms); else None."""
    from app.services.customer_pilot_policy import PaymentDecision
    if owner or not offered or not offered.get('allowed') or not proposal.payment_offer or proposal.payment_decision or not quote:
        return None
    if quote.spec.payment_plan != 'advance' or quote.spec.discount or quote.spec.pickup:
        return None
    if getattr(proposal, 'payment_method', None) not in (None, 'direct_upi_qr'):
        return None
    if any(getattr(proposal, name, None) for name in _OTHER_ACTIONS):
        return None
    decision = PaymentDecision(kind='direct_close', quote_run_id=offered['run_id'], message_ids=list(offered['message_ids']),
                               payment_question_message_id=None)
    return proposal.model_copy(update={'payment_decision': decision})


def enabled(cfg, owner):
    """Owner always; base unless customer_pilot.direct_close.base is false (C2 kill switch, 24 Nov 2026)."""
    return bool(owner) or (cfg.get('direct_close') or {}).get('base', True) is not False


async def context(db, cfg, conv, session, run):
    """What the brain may see: offered only when the gateway could accept a direct close."""
    if cfg.get('payment_mechanism') != 'direct_upi_qr' or not run or run.session_id != session.id:
        return None
    burst, reason = await burst_check(db, cfg, conv, session, run)
    if reason:
        return None
    from app.services.customer_pilot_payments import prior_payment, active_existing_order
    if await prior_payment(db, conv) or (cfg.get('production_orders') and await active_existing_order(db, conv)):
        return None
    return {'allowed': True, 'run_id': str(run.id), 'message_ids': [str(m.id) for m in burst]}


async def validate(db, cfg, conv, session, run, proposal, quote):
    """Return (bound payment like validate_payment_decision, None) or (None, stable reason)."""
    from app.services.customer_pilot_brain import brain_for
    from app.services.customer_pilot_payment_intent import latest_sent_quote
    decision = proposal.payment_decision
    if not enabled(cfg, brain_for(cfg, session.conversation_id, session) == 'owner'):
        return None, 'direct_close_not_enabled'
    if (proposal.payment_method not in {None, 'direct_upi_qr'} or decision.payment_question_message_id is not None
        or decision.quote_run_id != str(run.id)):
        return None, 'direct_close_decision_invalid'
    if not quote or quote.spec.payment_plan != 'advance':
        return None, 'direct_close_quote_unsupported'
    burst, reason = await burst_check(db, cfg, conv, session, run)
    if reason:
        return None, reason
    ids = [str(m.id) for m in burst]
    if len(decision.message_ids) != len(set(decision.message_ids)) or set(decision.message_ids) != set(ids):
        return None, 'incomplete_customer_burst'
    # A different earlier quote means the terms moved; a discount or pickup the customer never saw cannot appear here.
    latest = await latest_sent_quote(db, session)
    if latest and not same_quote_spec(latest['spec'], quote.spec):
        return None, 'quote_terms_changed'
    seen = bool(latest and latest['disclosed'] and latest['current_prices'] and not latest['failed'])
    if (quote.spec.discount or quote.spec.pickup) and not seen:
        return None, 'undisclosed_extras'
    for m in burst:
        if not (m.reply_to_message_id or m.reply_to_whatsapp_id):
            continue
        target = await db.get(Message, m.reply_to_message_id) if m.reply_to_message_id else await db.scalar(
            select(Message).where(Message.whatsapp_message_id == m.reply_to_whatsapp_id, Message.conversation_id == conv.id))
        if not target or target.conversation_id != conv.id:
            return None, 'unresolved_reply_target'
        if target.sender_type != SenderType.CUSTOMER:
            other = await db.scalar(select(Run).join(Outbound, Outbound.run_id == Run.id).where(
                Outbound.provider_id == target.whatsapp_message_id, Outbound.status == 'sent',
                Run.quote.is_not(None)).limit(1))
            if other and not same_quote_spec(other.quote.get('spec'), quote.spec):
                return None, 'customer_quoted_other_offer'
    # TapNpay closes like every card (founder, 24 Nov 2026): the team checks the chip after the advance and refunds
    # it in full if the chip cannot carry TapNpay, so no chip photo is asked before the QR.
    deadline = conv.last_customer_message_at + timedelta(hours=23)
    return {'source': run, 'prepared': {'quote': quote.spec.model_dump(), 'address': None,
            'mechanism': 'direct_upi_qr', 'direct_close': True},
        'evidence': {'kind': 'direct_close', 'quote_run_id': str(run.id), 'payment_question_message_id': None,
            'quote_message_id': None, 'customer_message_ids': ids,
            'authorization_expires_at': deadline.isoformat(), 'reason': 'customer_requested_purchase'}}, None
