"""Turn flow: how long to wait for a burst, which first messages skip the welcome hold,
when a turn needs no model, and the facts the owner brain reads about pace and script.

Nothing here sends, prices, or decides consent. Money, ownership and delivery stay in
the gateway. Every threshold lives in this block so it can be tuned in one place.
"""
import re
import unicodedata
from datetime import timedelta

from sqlalchemy import func, select

from app.models import Message, MessageType, SenderType
from app.models.customer_pilot import PilotRun as Run, PilotTask as Task

# Adaptive wait (cfg debounce_seconds is the base; 0 disables every wait).
DEBOUNCE_EXTENDED_SECONDS = 12   # cfg debounce_extended_seconds overrides; never below the base
SHORT_MESSAGE_WORDS = 5          # fewer words than this is "short"
BURST_WINDOW_SECONDS = 60        # customer messages this close together are one burst
BURST_MIN_MESSAGES = 2           # a burst "looks in progress" from the second message on
PLAIN_ONLY = ('_payment_confirmation', '_followup_id', '_followup_v2', '_onboarding_intro', '_preview_turn', '_design_failure_turn')

# First-reply welcome hold: a real message skips it, a bare hello keeps it.
REAL_MESSAGE_WORDS = 4

# Talkative customers: this many newer_inbound cancellations in the window lowers the effort.
STARVED_RUNS = 2
STARVED_WINDOW_SECONDS = 180

# Receipts that arrive with no owned order are still captured near a QR or a paid claim.
PAID_CLAIM_WINDOW_MINUTES = 30
NOT_RECEIPT_CLAIM_WINDOW_MINUTES = 15

_END_MARKS = ('.', '?', '!', '।', '॥')
_TRAILING = re.compile(r'[\s\U0001F000-\U0001FAFF☀-➿⭐️‍]+$')
_PRICE_OR_ORDER = re.compile(
    r'कीमत|रेट|प्राइस|ऑर्डर|कितना|कितने|क्या|कैसे')
PAID_CLAIM = re.compile(
    r"\b(?:i(?:'ve| have)? paid|paid (?:it|the|already|rs|inr|\d)|already paid|payment (?:is )?(?:done|made|sent|complete[d]?|successful)"
    r"|(?:done|made|sent) (?:the )?payment|pay(?:ment)? kar (?:diya|di|chuka|chuki)|payment ho gaya|paid ho gaya"
    r"|transferred|transfer kar diya|bhej diya|bhej di|screenshot)\b", re.I)
DEFERRAL = re.compile(
    r"(?:\b(?:our |the )?team\b.{0,40}\b(?:will|shall|'ll)\b.{0,30}\b(?:check|confirm|call|contact|get back|revert|update|share)"
    r"|\b(?:we|i)(?:'ll| will| shall)\b.{0,30}\b(?:check|confirm|get back|revert|let you know|update you|call you)"
    r"|\blet me (?:check|confirm)\b|\bget back to you\b|\blet you know\b"
    r"|\b(?:check|confirm) kar(?:ke|ta|ti|ungi|unga|enge)\b|\bbata(?:ungi|unga|yenge|denge)\b)", re.I)

# A bare yes answers an ask even when the ask has no question mark ("Let me know if you want the QR"). These words
# are kept for the model whenever our last line ends in one; a plain ok or thanks still closes the turn.
AFFIRMATIVE_WORDS = frozenset({'yes', 'ha', 'haan', 'han', 'ji'})
ASK_WORDS = re.compile(
    r"\b(?:shall i|should i|do you want|would you like|want me to|let me know|tell me|confirm|proceed|ready to|"
    r"kya (?:aap|main|hum|mai)|chahiye|chahte|chahenge|batao|bataiye|bata dijiye|bataein|karun|kar du|bhej du|bhejun|dikhau)\b", re.I)


def ends_in_ask(text):
    """Whether the last two sentences of our line ask something, with or without a question mark."""
    sentences = re.split(r'(?<=[.!?\u061f\u0964])\s+', ' '.join((text or '').split()))
    tail = ' '.join(sentences[-2:])
    return bool(re.search(r'[?\u061f]', tail) or ASK_WORDS.search(tail))


def word_count(text):
    return len((text or '').split())


def ends_sentence(text):
    return _TRAILING.sub('', text or '').endswith(_END_MARKS)


def looks_unfinished(message_type, text):
    """An image, a short line, or a line with no sentence end: more may follow."""
    return message_type == MessageType.IMAGE or word_count(text) < SHORT_MESSAGE_WORDS or not ends_sentence(text)


async def debounce_seconds(db, cfg, run, now_at):
    """Seconds to let a queued run age before inference. Base wait, or longer while a burst is in progress."""
    base = cfg.get('debounce_seconds', 0)
    if type(base) not in (int, float) or base <= 0:
        return base
    extended = cfg.get('debounce_extended_seconds', DEBOUNCE_EXTENDED_SECONDS)
    if type(extended) not in (int, float) or extended <= base:
        return base
    if any((run.proposal or {}).get(key) for key in PLAIN_ONLY):
        return base
    if (now_at - run.created_at).total_seconds() >= extended:
        return base  # already waited past both windows: no query on the hot path
    trigger = await db.get(Message, run.message_id)
    if not trigger or trigger.sender_type != SenderType.CUSTOMER:
        return base
    recent = await db.scalar(select(func.count(Message.id)).where(Message.conversation_id == trigger.conversation_id,
        Message.sender_type == SenderType.CUSTOMER, Message.created_at <= trigger.created_at,
        Message.created_at >= trigger.created_at - timedelta(seconds=BURST_WINDOW_SECONDS)))
    if (recent or 0) < BURST_MIN_MESSAGES:
        return base
    return extended if looks_unfinished(trigger.message_type, trigger.content) else base


def real_message(text):
    """A question, a price or order word, or four words: more than a hello."""
    from app.services.customer_pilot_brain import BUYING_WORDS, GREETING, _plain
    from app.services.customer_pilot_turns import closing_ack
    plain = _plain(text)
    if not plain or GREETING.fullmatch(plain) or closing_ack(text or ''):
        return False
    return ('?' in text or bool(BUYING_WORDS.search(plain)) or bool(_PRICE_OR_ORDER.search(text))
        or word_count(text) >= REAL_MESSAGE_WORDS)


async def first_burst_is_real(db, cfg, session):
    """True when any customer message since the context start is a real question or request."""
    from app.services import customer_pilot as pilot
    rows = (await db.execute(select(Message.content).where(Message.conversation_id == session.conversation_id,
        Message.sender_type == SenderType.CUSTOMER, Message.created_at >= pilot.context_start(cfg, session))
        .order_by(Message.created_at.desc()).limit(12))).scalars().all()
    return any(real_message(text or '') for text in rows)


# supersede.filler_tolerant: a bare acknowledgement, ping or emoji does not kill the answer being written.
# Conservative on purpose: whole message at most FILLER_MAX_CHARS, at most 3 words, every word from this list,
# anything else only spaces, ?.!, or emoji. Digits, other words, or other scripts make it a real message.
FILLER_MAX_CHARS = 24
FILLER_WORDS = frozenset({'ok', 'okay', 'okey', 'oky', 'okk', 'okkk', 'ohk', 'k', 'kk', 'hm', 'hmm', 'hmmm',
    'ji', 'haan', 'han', 'ha', 'acha', 'accha', 'achha', 'theekhai', 'thikhai', 'hello', 'helo', 'hlo', 'hi', 'hii',
    'hey', 'sir', 'maam', 'mam', 'thanks', 'thankyou', 'thanku', 'thx', 'ty'})
_WORD = re.compile(r'[^\W\d_]+|\d+')
IN_FLIGHT = ('queued', 'running', 'sending', 'receipt_waiting')


def _emoji(char):
    return unicodedata.category(char) == 'So' or char in '\u200d\ufe0f' or 0x1F3FB <= ord(char) <= 0x1F3FF


def is_filler(text):
    """'ok', 'hmm', '?', '👍', 'haan ji', 'hello?': nothing the answer already being written would change for."""
    value = (text or '').strip().lower()
    if not value or len(value) > FILLER_MAX_CHARS:
        return False
    for phrase, word in (('theek hai', 'theekhai'), ('thik hai', 'thikhai'), ('thank you', 'thankyou'), ("ma'am", 'maam')):
        value = value.replace(phrase, word)
    words = _WORD.findall(value)
    if len(words) > 3 or any(word not in FILLER_WORDS for word in words):
        return False
    return all(char.isspace() or char in '?.!,' or _emoji(char) for char in _WORD.sub('', value))


async def filler_tolerated(db, cfg, conv, session, message):
    """The in-flight run a new filler message should leave alone, or None to supersede as today.

    Only with supersede.filler_tolerant on; only a plain unquoted text filler; only while exactly one run of this
    session is live, it is running (the model is writing), it answers a customer message and carries no special
    contract. Not after our own question (a bare "ok" or thumbs-up may be the answer) and not for a payment
    acceptance while a payment offer stands: both keep today's supersede.
    """
    if (cfg.get('supersede') or {}).get('filler_tolerant') is not True:
        return None
    if (message.message_type != MessageType.TEXT or message.reply_to_message_id or message.reply_to_whatsapp_id
            or not is_filler(message.content)):
        return None
    live = list(await db.scalars(select(Run).where(Run.session_id == session.id, Run.status.in_(IN_FLIGHT))))
    if len(live) != 1 or live[0].status != 'running' or live[0].revision != session.revision:
        return None
    run = live[0]
    if any((run.proposal or {}).get(key) for key in (*PLAIN_ONLY, '_recovery', '_retry_due_at', '_filler_after')):
        return None
    trigger = await db.get(Message, run.message_id)
    if not trigger or trigger.sender_type != SenderType.CUSTOMER or trigger.conversation_id != conv.id:
        return None
    last_seller = await db.scalar(select(Message.content).where(Message.conversation_id == conv.id,
        Message.sender_type != SenderType.CUSTOMER, Message.message_type == MessageType.TEXT,
        Message.created_at < message.created_at).order_by(Message.created_at.desc(), Message.id.desc()).limit(1))
    if last_seller and ends_in_ask(last_seller):
        return None
    from app.services.customer_pilot_turns import payment_acceptance
    if payment_acceptance(message.content or ''):
        offer = (await db.execute(select(Run).where(Run.session_id == session.id,
            Run.revision == session.revision - 1, Run.status == 'sent'))).scalars().first()
        if offer and (offer.proposal or {}).get('_payment_offer'):
            return None
    return run


async def filler_covered(db, run):
    """For a run queued behind an in-flight answer: None while that answer is still live, True once it was sent
    (the filler arrived before it, so it is answered), False if it ended any other way (this run then answers)."""
    from uuid import UUID
    other = await db.get(Run, UUID(run.proposal['_filler_after']))
    if other and other.status in IN_FLIGHT:
        return None
    return bool(other and other.status == 'sent')


async def recent_newer_inbound_cancels(db, session, now_at):
    """Runs of this session cancelled because the customer wrote again, inside the window.

    Runs carry no cancel time, and a run lives for minutes at most, so creation time stands in for it.
    """
    return int(await db.scalar(select(func.count(Run.id)).where(Run.session_id == session.id,
        Run.status == 'cancelled', Run.error == 'newer_inbound',
        Run.created_at >= now_at - timedelta(seconds=STARVED_WINDOW_SECONDS))) or 0)


def script_of(text):
    """'latin', 'devanagari', 'arabic' or 'other' by the most letters; None when there are no letters."""
    counts = {'latin': 0, 'devanagari': 0, 'arabic': 0, 'other': 0}
    for char in text or '':
        if not char.isalpha():
            continue
        name = unicodedata.name(char, '')
        counts['latin' if name.startswith('LATIN') else 'devanagari' if name.startswith('DEVANAGARI')
            else 'arabic' if name.startswith('ARABIC') else 'other'] += 1
    top = max(counts, key=counts.get)
    return top if counts[top] else None


def latest_customer_script(turns):
    """Script of the last customer message that has letters; 'latin' when none ever did."""
    for turn in reversed(turns or []):
        if turn.get('speaker') == 'customer':
            found = script_of(turn.get('text') or '')
            if found:
                return found
    return 'latin'


# Plain reasons a refused payment decision gives back to the model, keyed by the gateway's stable code.
REFUSALS = {
    'existing_offer_requires_decision': "A payment invitation was already sent. Do not invite payment again just because the service, pickup or price changed. "
        "A new customer message is not necessarily consent. Answer their actual question with payment_offer=false and payment_decision=null; "
        "include quote and the current total, advance and balance when terms change. Do not append another QR/proceed question. "
        "Only a genuine request for payment or acceptance of the current payment question uses payment_decision from checkout_context. "
        "Never apply acceptance of old terms to a changed quote.",
    'no_current_disclosed_quote': "No priced quote with total and advance has been sent yet, so there is nothing to accept. "
        "Give the price in text with the quote and leave payment_decision null. "
        "If payment_invitation_context.already_invited is true, set payment_offer=false; otherwise a first payment invitation may use payment_offer=true.",
    'quote_superseded_or_wrong': "payment_decision.quote_run_id did not match checkout_context.quote.quote_run_id. Copy it exactly, or answer in text.",
    'incomplete_customer_burst': "payment_decision.message_ids must be every id in the customer's unanswered messages, no more and no fewer.",
    'quote_terms_changed': "The quote in your reply differs from the terms already sent. Keep exactly checkout_context.quote.spec, or set quote=null.",
    'affirmative_not_bound_to_payment_question': "A short yes counts only as the answer to a seller message that asked to send the payment. "
        "Use kind=accept_offer with payment_question_message_id set to that message, or answer in text.",
    'unsupported_or_delayed_customer_message': "Only plain text sent after the terms can authorise payment. An image, voice note or older message cannot. Answer in text.",
    'unresolved_reply_target': "The customer replied to a message that could not be found, so the payment decision cannot be bound. Answer in text.",
    'customer_quoted_other_offer': "The customer replied to a different offer than the current terms. Answer in text and confirm which terms they mean.",
    'direct_close_decision_invalid': "direct_close needs quote_run_id equal to direct_close_context.run_id, payment_question_message_id null, and payment_method null or direct_upi_qr.",
    'direct_close_quote_unsupported': "direct_close needs a quote with payment_plan advance.",
    'direct_close_not_enabled': "direct_close is not available in this chat. Answer in text.",
    'no_clear_buy_request': "The unanswered messages are not one clear, unconditional request to buy or pay. A question, discount, COD or any changed term blocks it. Answer in text.",
    'tapnpay_chip_check_first': "TapNpay money comes after the chip check, so direct_close is not available for a TapNpay card. "
        "Do not set payment_decision. Answer in text: give the quote with the placeholders, ask for a clear photo of the card's chip in that same message, "
        "and say the QR follows once the chip is cleared.",
    'undisclosed_extras': "The quote adds a discount or pickup the customer has not seen. Show those terms in text first.",
    'human_reply_after_last_answer': "A teammate replied since your last answer. Read it and answer in text.",
    'customer_evidence_missing': "The customer's current messages could not be matched to this payment decision. Answer in text.",
    'no_customer_trigger': "There is no customer message to bind a payment decision to. Do not send one.",
    'unsupported_customer_message': "A non-text message is in the unanswered burst, so a direct close is not possible. Answer in text.",
    'chat_closed': "The chat is closed. Do not send a payment decision.",
    'window_closed': "The customer's messaging window has closed. Do not send a payment decision.",
    'direct_qr_unavailable': "The QR route is not available right now. Say our team will share the payment step, and do not set a payment decision.",
    'bare_ack_no_payment_offer': "The customer only acknowledged ('ok', 'hmm', 'acha', a thumbs-up). That is not readiness to pay, so no payment offer "
        "or QR this turn: set payment_offer=false and payment_decision=null. If that acknowledgement answers your own earlier message asking "
        "to send the QR or payment, use payment_decision kind=accept_offer with payment_question_message_id set to that message instead. "
        "Otherwise reply in their language with one concrete next-step question (design, who moves the chip, any doubt), or end the "
        "turn silently if the turn-completion rules allow it.",
}


def refusal_detail(feedback, run=None):
    """feedback + 'refusal': exactly why a payment decision was refused, when it was."""
    if not feedback:
        return feedback
    code = str(feedback.get('validation_reason') or '')
    if not code.startswith('checkout_'):
        return feedback
    code = code.removeprefix('checkout_')
    return {**feedback, 'refusal': REFUSALS.get(code, f"The payment decision was refused ({code}). "
        "Do not use payment_decision this turn; answer the customer in text.")}


def paid_claim(text):
    return bool(PAID_CLAIM.search(text or ''))


async def recent_paid_claim(db, conv_id, at, minutes, caption=''):
    """A customer message (or this image's caption) claiming payment inside the window before `at`."""
    if paid_claim(caption):
        return True
    rows = (await db.execute(select(Message.content).where(Message.conversation_id == conv_id,
        Message.sender_type == SenderType.CUSTOMER, Message.message_type == MessageType.TEXT,
        Message.created_at <= at, Message.created_at >= at - timedelta(minutes=minutes))
        .order_by(Message.created_at.desc()).limit(10))).scalars().all()
    return any(paid_claim(text) for text in rows)


async def qr_sent_recently(db, session_id, at, minutes):
    """A payment QR or payment request went out in this chat inside the window before `at`."""
    from app.models.customer_pilot import PilotOutbound as Outbound
    return bool(await db.scalar(select(Outbound.id).join(Run, Run.id == Outbound.run_id).where(
        Run.session_id == session_id, Outbound.status == 'sent', Outbound.created_at <= at,
        Outbound.created_at >= at - timedelta(minutes=minutes),
        (Outbound.payload['_direct_qr'].astext.is_not(None)) | (Outbound.payload['_payment_id'].astext.is_not(None))).limit(1)))


async def deterministic_ack(db, cfg, conv, session, run):
    """Finish a bare ok/thanks as silence without inference. True when the run was finished.

    Only when the gateway would accept silence anyway (acknowledgement allowed), every message is a plain
    closing word, nothing is pending (no question, offer, preview or payment), and nothing is owed (no open
    task, no deferral from us). Consent is never read or written here.
    """
    from app.services import customer_pilot as pilot, customer_pilot_brain as brain
    from app.services.customer_pilot_policy import PilotProposal
    from app.services.customer_pilot_tasks import OPEN
    from app.services.customer_pilot_turns import closing_ack, completion_state
    from app.services.customer_pilot_followups import record_turn_completion
    from app.services.customer_pilot_handback import on_answer
    proposal = run.proposal or {}
    if any(proposal.get(key) for key in (*PLAIN_ONLY, '_recovery', '_retry_due_at')):
        return False
    state, info = await completion_state(db, session, run)
    messages = state['messages']
    if ('acknowledgement' not in state['allowed_reasons'] or not info or info['pending_approval']
        or not messages or not all(closing_ack(m['text']) for m in messages)):
        return False
    if await db.scalar(select(Task.id).where(Task.session_id == session.id, Task.status.in_(OPEN),
        Task.created_at >= pilot.context_start(cfg, session)).limit(1)):
        return False
    from app.services.customer_pilot_payment_intent import latest_sent_quote
    if brain.brain_for(cfg, conv.id, session) == 'owner' and await latest_sent_quote(db, session):
        return False  # An ok on a priced card goes to her, not to silence.
    from app.models.conversation import ConversationStatus  # noqa: F401  (kept for symmetry with other gates)
    last_seller = await db.scalar(select(Message.content).where(Message.conversation_id == conv.id,
        Message.sender_type != SenderType.CUSTOMER, Message.message_type == MessageType.TEXT,
        Message.created_at < (await db.get(Message, run.message_id)).created_at)
        .order_by(Message.created_at.desc(), Message.id.desc()).limit(1))
    if last_seller and DEFERRAL.search(last_seller):
        return False
    if last_seller and ends_in_ask(last_seller) and any(
            AFFIRMATIVE_WORDS & set(re.findall(r"[a-z']+", m['text'].lower())) for m in messages):
        return False  # A yes after an ask is an answer for her to act on, not a closing word.
    ids = [m['id'] for m in messages]
    decision = PilotProposal(reply='', memory_summary=(session.summary or '')[:2400], quote=None, design_ids=[],
        design_request=None, lead=None, resource_ids=[], button_ids=[], tasks=[], request_human=False,
        payment_offer=False, shipping_address=None, turn_completion={'reason': 'acknowledgement', 'message_ids': ids})
    run.proposal = {**proposal, **decision.model_dump(), '_response_mode': 'no_reply',
        '_brain': brain.brain_for(cfg, conv.id, session),
        '_runtime': {'inference_skipped': True, 'reason': 'deterministic_ack'}}
    run.status, run.lease_token, run.leased_until, run.error = 'no_reply', None, None, None
    await record_turn_completion(db, session, 'acknowledgement')
    await on_answer(db, conv, session, cfg, source_message_id=run.message_id)
    await db.commit()
    return True


async def open_preview(db, session, since):
    """A delivered design preview that no quote and no payment request has followed."""
    preview = await db.scalar(select(Run).where(Run.session_id == session.id, Run.status == 'sent',
        Run.proposal['_source'].astext == 'design_preview',
        Run.proposal['_design_failure_notice'].astext.is_distinct_from('true'),
        Run.created_at >= since).order_by(Run.created_at.desc()).limit(1))
    if not preview:
        return False
    if await db.scalar(select(Run.id).where(Run.session_id == session.id, Run.status == 'sent',
        Run.created_at > preview.created_at, Run.quote.is_not(None)).limit(1)):
        return False
    from app.models.customer_pilot import PilotOutbound as Outbound
    return not await db.scalar(select(Outbound.id).join(Run, Run.id == Outbound.run_id).where(
        Run.session_id == session.id, Run.created_at > preview.created_at, Outbound.status == 'sent',
        (Outbound.payload['_direct_qr'].astext.is_not(None)) | (Outbound.payload['_payment_id'].astext.is_not(None))).limit(1))
