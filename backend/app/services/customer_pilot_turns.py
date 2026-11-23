"""Conversation decisions with no provider or commercial side effects."""
import re


# Customers answer the same question in English, Hindi, Hinglish and regional
# languages, and our configured payment interface is a UPI QR rather than a
# link. The payment noun and the send verb are therefore both open sets. The
# grammar around them stays conservative: a question, deferral, refusal or
# changed term is still not consent.
_PAY_NOUN = (r'(?:(?:whatsapp )?payment (?:link|request|interface|qr(?: code)?|scanner|page)'
             r'|(?:payment )?(?:qr(?: code)?|scanner)|link|request|it)')
_SEND_VERB = (r'(?:send(?: me| it| the)?|bhej(?:o|iye|na|de)?|bhej d(?:o|ijiye|ijiyega|ena|ijiye ji)'
              r'|dal(?:o|do)|daal d(?:o|ijiye)|share karo|send kar(?:o|do|dijiye)|pathao|pathai do)')
_AFFIRM = (r'(?:ok(?:k+|ay|y)?|yes+|yeah|yep|yup|sure|h(?:a+)n?|ji(?: haan)?'
           r'|theek(?: hai)?|thik(?: hai)?|done|bilkul|acch?ha|chalo|right)')
_COURTESY = r'(?:please|pls|plz|sir|maam|madam|ji|bhai|now|abhi|jaldi)'

# A reply that raises a new question, defers, refuses or moves the commercial
# terms is never an acceptance, however affirmative its opening word.
_NOT_CONSENT = re.compile(
    r"\b(?:no|nope|not|nahi+n?|mat|dont|don't|cancel|change|badal|wait|ruk(?:o|iye)?"
    r"|later|baad|kal|tomorrow|cash|cod|discount|kitna|kitne|kab|kaise|kaha|kahan"
    r"|why|how|when|where|which|what|but|lekin|magar|agar|full payment)\b")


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
        rf'(?:{_AFFIRM}[, ]+)?(?:{_COURTESY} )?send (?:me )?(?:the )?{_PAY_NOUN}(?: {_COURTESY})?',
        rf'(?:can|could|would) you (?:please )?send (?:me )?(?:the )?(?:whatsapp )?payment (?:link|request|interface|qr(?: code)?|scanner)(?: please)?\??',
        rf'(?:{_AFFIRM}[, ]+)?(?:{_COURTESY} )?(?:{_PAY_NOUN} )?{_SEND_VERB}(?: {_COURTESY})?',
    )
    # A request can explicitly defer paying without deferring sending the request.
    value = re.sub(r'(?:[, ]+)(?:main|mai|mein) baad (?:main|mein|me) (?:karta|karunga|kar dunga)(?: (?:huu|hu|hoon))?$', '', value)
    value = re.sub(r"(?:[, ]+)(?:i(?:'ll| will) pay (?:it )?later)$", '', value)
    return any(re.fullmatch(pattern, value) for pattern in patterns)


# A clear wish to buy or pay, in English, Hinglish and Devanagari. Searched inside a
# message, so "Black Centurion self transfer, order karna hai" counts. Still never
# consent on its own: direct_close_ready() also rejects questions and changed terms.
_READY_TO_BUY = re.compile(
    r"(?<![a-z])(?:order (?:karna|karni|karunga|karungi|kar (?:do|dijiye|dena|de)|kardo|krdo|kr (?:do|de)|kre|kare|karo|kru|karu|krna|krni|krde|place|confirm|dena|de do)"
    r"|(?:place|confirm|make) (?:the |my |this )?order"
    r"|book (?:kar|karna|karni|karo|kardo|it|this|now|my)|booking (?:kar|karna|karo|kardo)"
    r"|(?:le|lelo|le lo) (?:lunga|lungi|leta|lete)|(?:main |mai |hum )?(?:isko|ise|ye|yeh) le (?:lunga|lungi)"
    r"|proceed|go ahead|let'?s (?:do it|go|proceed)"
    r"|(?:i )?(?:want|wanna|would like|need) to (?:buy|order|book|purchase)"
    r"|i(?:'ll| will) (?:take|buy|order|book|go for)(?: it| this| the \w+)?"
    r"|(?:pay|payment) kar(?:unga|ungi|dunga|dungi|na hai|ta hu|ta hoon| dunga| dungi| do| dijiye)"
    r"|advance (?:de|dena|bhej|pay)|send (?:me )?(?:the )?payment details|payment details (?:bhej|send|do|dijiye)"
    r"|confirm kar (?:do|dijiye)|order confirm)(?![a-z])"
    r"|ऑर्डर कर(?:ना|नी| दो| दीजिए)|बुक कर|ले लूं[गा]|ले लूँ[गा]|पेमेंट कैसे")
_HOW_TO_PAY = re.compile(
    r"(?<![a-z])(?:how (?:do i|to|can i|should i|shall i) pay"
    r"|(?:payment|pay) kaise(?: (?:karu|karun|karna|karoon|karein|kare|kru|dun|du))?"
    r"|kaise (?:pay|payment) (?:karu|karun|karna|karoon|karein|kare)"
    r"|पेमेंट कैसे(?: करूं| करूँ| करना| करें)?)(?![a-z])\??")


def ready_to_buy(text):
    """A strict wish to buy or pay. A question about price, delivery or terms is not one."""
    value = _normal(text)
    return bool(_READY_TO_BUY.search(value) or _HOW_TO_PAY.search(value))


def _normal(text):
    return re.sub(r'\s+', ' ', re.sub(r'[.!\U0001F64F\U0001F44D\U0001F60A\u2728]+$', '', (text or '').strip().lower())).strip()


# Payment, send and block words in the scripts customers write in (Latin, Devanagari, Bengali, Urdu, Gujarati),
# matched as whole tokens: \b is unreliable next to combining vowel signs. A QR charges nobody and the model must
# also choose direct_close, so this is a cheap net, not a classifier: a payment word with a send word, or a bare
# short ask such as "Qr vago", counts; a question, refusal, deferral, payment claim or other method does not.
_TOKEN_SPLIT = re.compile(r"[\s.,;:!?\"'()\[\]{}<>/\\|\-_*~`^+=@#$%&\u0964\u0965\u061f\u060c\u06d4\u20b9]+")
_PAY_WORDS = frozenset((
    'qr', 'qrcode', 'scanner', 'scaner', 'scan', 'upi', 'payment', 'pay', 'link', 'gpay', 'phonepe',
    'क्यूआर', 'क्यू', 'स्कैनर', 'स्कैन', 'पेमेंट', 'पेमेन्ट', 'पे', 'यूपीआई',
    'কিউআর', 'স্ক্যানার', 'স্ক্যান', 'পেমেন্ট', 'পে', 'ইউপিআই',
    'کیو', 'کیوآر', 'اسکینر', 'پیمنٹ', 'ادائیگی', 'پے', 'یوپیآئی',
    'ક્યુઆર', 'સ્કેનર', 'પેમેન્ટ'))
_SEND_WORDS = frozenset((
    'send', 'share', 'give', 'bhej', 'bhejo', 'bhejiye', 'bhejiyega', 'bhejna', 'bhejdo', 'bhejde', 'bhijwa', 'bhijwao',
    'dalo', 'daalo', 'dal', 'daal', 'de', 'do', 'dena', 'dedo', 'dijiye', 'deejiye', 'dijiyega', 'pathao', 'pathai', 'pathan',
    'mokalo', 'moklo', 'vago', 'vaago', 'vagao',
    'भेज', 'भेजो', 'भेजिए', 'भेजिये', 'भेजें', 'भेजना', 'भेजदो', 'दो', 'दीजिए', 'दीजिये', 'दे', 'देना', 'डालो', 'डाल', 'शेयर',
    'পাঠান', 'পাঠাও', 'পাঠিয়ে', 'পাঠাবেন', 'পাঠাই', 'দিন', 'দাও', 'দেন', 'দিয়ে', 'দেবেন',
    'بھیجیں', 'بھیجو', 'بھیج', 'بھیجیے', 'دیں', 'دو', 'دیجیے', 'دے', 'ڈالیں', 'شیئر',
    'મોકલો', 'મોકલ', 'આપો'))
_BLOCK_WORDS = frozenset((
    # question words, refusal, deferral, a claim that payment already happened, another payment method
    'kyu', 'kyun', 'kyon', 'kya', 'kiska', 'kiski', 'kiske', 'kisko', 'kisne', 'kaun', 'kaunsa', 'kaunse', 'kon', 'konsa',
    'nhi', 'nai', 'later', 'sochta', 'sochte', 'sochungi', 'sochunga', 'soch', 'dekhta', 'dekhte', 'dekhunga', 'dekhenge',
    'rukiye', 'hold', 'paid', 'received', 'screenshot', 'transferred', 'sent', 'emi', 'cheque', 'netbanking', 'paypal', 'razorpay',
    'क्या', 'क्यों', 'क्यूं', 'कौन', 'किसका', 'किसकी', 'किसके', 'कब', 'कहां', 'कहाँ', 'कैसे', 'कितना', 'कितने', 'नहीं', 'नही',
    'मत', 'बाद', 'कल', 'सोच', 'सोचता', 'सोचूंगा', 'रुको', 'रुकिए', 'लेकिन', 'मगर',
    'কি', 'কী', 'কেন', 'কোথায়', 'কখন', 'কীভাবে', 'কিভাবে', 'কত', 'কার', 'কোন', 'না', 'নাহ', 'পরে', 'কাল', 'কিন্তু', 'তবে',
    'ডিসকাউন্ট', 'করেছি', 'দিয়েছি', 'পাঠিয়েছি',
    # deferral: a date, a month, a week, a pay day or "next" means later, not now
    'tarikh', 'tareekh', 'tarikhh', 'date', 'month', 'months', 'mahina', 'mahine', 'mahinay', 'mahiney', 'mahinaa',
    'week', 'weeks', 'weekend', 'hafta', 'hafte', 'haftay', 'next', 'nextweek', 'nextmonth', 'after', 'until', 'till',
    'tonight', 'salary', 'payday', 'tankhwah', 'tankha', 'diwali', 'parso', 'parsoon', 'agle', 'agli', 'aglay', 'jab',
    'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday',
    'तारीख', 'तारीख़', 'महीने', 'महीना', 'हफ्ते', 'हफ़्ते', 'सप्ताह', 'अगले', 'अगली', 'परसों', 'सैलरी', 'तनख्वाह', 'जब',
    'তারিখ', 'মাস', 'মাসে', 'সপ্তাহ', 'পরশু', 'বেতন', 'আগামী',
    'تاریخ', 'مہینے', 'مہینہ', 'ہفتے', 'پرسوں', 'تنخواہ', 'اگلے', 'جب',
    'તારીખ', 'મહિને', 'અઠવાડિયે', 'પગાર',
    'کیا', 'کیوں', 'کب', 'کہاں', 'کیسے', 'کتنا', 'کتنی', 'کس', 'کون', 'نہیں', 'نہ', 'مت', 'بعد', 'کل', 'لیکن', 'مگر', 'سوچ', 'رکو', 'رکیں',
    'શું', 'કેમ', 'ક્યારે', 'કેટલા', 'નહીં', 'નથી', 'પછી', 'કાલે'))
_BLOCK_PHRASES = (' bad me ', ' bad mein ', ' ho gaya ', ' ho gya ', ' hogaya ', ' hogya ', ' kar diya ', ' kardiya ', ' kr diya ',
    ' kar di ', ' kar liya ', ' payment done ', ' pay later ', ' हो गया ', ' कर दिया ', ' हो गई ', ' হয়ে গেছে ', ' ہو گیا ', ' کر دیا ', ' کر دی ', ' بعد میں ')


def _tokens(value):
    return [token for token in _TOKEN_SPLIT.split(value) if token]


_QUESTION_OPENERS = frozenset(('do', 'does', 'is', 'are', 'am', 'was', 'should', 'shall', 'will'))


def _blocked(value):
    """A question, refusal, deferral, payment claim or other method in any script."""
    tokens = _tokens(value)
    padded = ' ' + ' '.join(tokens) + ' '
    return (bool(tokens) and tokens[0] in _QUESTION_OPENERS or any(token in _BLOCK_WORDS for token in tokens)
        or any(phrase in padded for phrase in _BLOCK_PHRASES))


# A courtesy or urgency word turns a short payment noun into a request ("1400 scanner please"). A noun alone
# ("upi hai", "website link", "qr safe hai") is a statement or a question about the thing, not an ask to send it.
_ASK_MARKERS = frozenset(('please', 'pls', 'plz', 'now', 'abhi', 'jaldi', 'asap', 'urgent', 'तुरंत', 'अभी', 'जल्दी'))


def _pay_request(value):
    """A payment word with a send word (or a please/now), never a bare noun. Callers have already ruled out blocks."""
    tokens = _tokens(value)
    if not any(token in _PAY_WORDS for token in tokens):
        return False
    return any(token in _SEND_WORDS or token in _ASK_MARKERS for token in tokens)


def direct_close_ready(texts):
    """True only when the WHOLE unanswered burst asks to buy or pay and moves nothing else.

    At least one message must be an explicit payment request, a ready-to-buy phrase or a payment
    word in any script with a send word (a bare noun such as "upi hai" or "website link" is not an ask).
    Any question, a later date or month, deferral, refusal, cash/COD/discount/
    full-payment mention, payment claim or other changed term anywhere in the burst fails it,
    except the how-to-pay form itself.
    """
    buying = False
    for text in texts:
        value = _normal(text)
        if not value:
            return False
        how = _HOW_TO_PAY.search(value)
        if how:
            rest = value[:how.start()] + ' ' + value[how.end():]
            if '?' in rest or '\u061f' in rest or _NOT_CONSENT.search(rest) or _blocked(rest):
                return False
            buying = True
            continue
        if '?' in value or '\u061f' in value or _NOT_CONSENT.search(value) or _blocked(value):
            return False
        if payment_acceptance(text, explicit=True) or ready_to_buy(text) or _pay_request(value):
            buying = True
    return buying


def offer_response_acceptance(text):
    """Consent read against our own formal payment offer, not in isolation.

    Used only when the immediately preceding seller message is the stored
    payment offer that asked to send it. Answering that question with a plain
    affirmative is consent in any language or spelling; a bare affirmative with
    no such question still is not, which is why the caller binds the offer.
    A question, deferral, refusal or changed term remains a rejection here.
    """
    if payment_acceptance(text):
        return True
    value = re.sub(r'[.!🙏👍😊✨]+', ' ', text.strip().lower())
    value = re.sub(r'\s+', ' ', value).strip()
    if not value or '?' in text or _NOT_CONSENT.search(value):
        return False
    token = rf'(?:{_AFFIRM}|{_COURTESY}|{_SEND_VERB}|confirm(?:ed)?|order|payment|booking|the|my|this|karo|kar do|kardo)'
    return bool(re.fullmatch(rf'(?:{token})(?:[, ]+(?:{token}))*', value))


def closing_ack(text):
    value = re.sub(r'[.!🙏👍😊✨]+', ' ', text.lower()).strip()
    return bool(re.fullmatch(
        r'(?:(?:ok|okay|oky|okk|okkk|ji|yes|ha|haan|han|thanks|thank you|thankyou|shukriya|dhanyawad|so much|sir|maam|ma\x27am|madam|theek hai|thik hai)\s*)+', value))


def thanks_only(text):
    value = re.sub(r'[.!🙏👍😊✨]+', ' ', text.lower()).strip()
    return bool(re.fullmatch(
        r'(?:(?:thanks|thank you|thankyou|shukriya|dhanyawad|so much|sir|maam|ma\x27am|madam)\s*)+', value))


async def completion_state(db, session, run):
    """Bind a semantic end-of-turn decision to all unhandled inbound messages.

    No spelling whitelist determines whether a customer is finished. The model
    decides from context; the gateway checks coverage and operational boundaries.
    Previously accepted silent turns are a boundary too, without pretending we
    sent a reply or advancing the WhatsApp service window.
    """
    from sqlalchemy import select, or_
    from app.models import Message, SenderType, MessageType
    from app.models.customer_pilot import PilotRun, PilotOutbound
    from app.models.customer_pilot_collaboration import PilotStaffEntry
    from app.services import customer_pilot as pilot
    from app.services.customer_pilot_policy import redact_sensitive_text
    blocked = {'messages': [], 'allowed_reasons': []}
    if not run or run.session_id != session.id:
        return blocked, None
    trigger = await db.get(Message, run.message_id)
    if (not trigger or trigger.sender_type != SenderType.CUSTOMER
        or trigger.conversation_id != session.conversation_id):
        return blocked, None
    cfg = await pilot.config(db)
    scope_start = pilot.context_start(cfg, session)
    latest = await db.scalar(select(Message).where(Message.conversation_id == session.conversation_id,
        Message.sender_type.in_([SenderType.AI, SenderType.AGENT]),
        Message.created_at >= scope_start, Message.created_at <= trigger.created_at)
        .order_by(Message.created_at.desc(), Message.id.desc()).limit(1))
    if (not latest or not latest.whatsapp_message_id
        or (latest.failed_at and not (latest.delivered_at or latest.read_at))):
        return blocked, None
    sent = (await db.execute(select(PilotRun, PilotOutbound)
        .join(PilotOutbound, PilotOutbound.run_id == PilotRun.id)
        .where(PilotRun.session_id == session.id, PilotOutbound.status == 'sent',
            PilotOutbound.provider_id == latest.whatsapp_message_id,
            PilotOutbound.provider_id.is_not(None)).limit(1))).first()
    previous, outbound = sent if sent else (None, None)
    staff_entry = None
    direct_human = False
    if not sent:
        # A reviewed reply/action is an actual customer-visible boundary too.
        # Private notes, drafts and ambiguous notification attempts are not.
        staff_entry = await db.scalar(select(PilotStaffEntry).where(
            PilotStaffEntry.session_id == session.id,
            PilotStaffEntry.kind.in_(['draft', 'design']),
            or_(
                (PilotStaffEntry.sent_message_id == latest.id)
                & PilotStaffEntry.status.in_(['sent', 'completed']),
                PilotStaffEntry.status.in_(['executing', 'completed', 'action_review_needed'])
                & PilotStaffEntry.result['notifications'].contains([
                    {'status': 'sent', 'message_id': str(latest.id)}]),
            )).limit(1))
        if not staff_entry and cfg.get('auto_handback_enabled') is True:
            # An agent_id alone also appears on reviewed drafts and operational
            # notifications. Only a completed direct-send reservation proves
            # that this exact message was the human's customer-facing reply.
            manual = (session.handback_state or {}).get('manual_send') or {}
            private_evidence = await db.scalar(select(PilotStaffEntry.id).where(or_(
                PilotStaffEntry.sent_message_id == latest.id,
                PilotStaffEntry.result['notifications'].contains([{'message_id': str(latest.id)}]),
            )).limit(1))
            direct_human = bool(not private_evidence and latest.sender_type == SenderType.AGENT
                and latest.agent_id is not None and manual.get('status') == 'sent'
                and manual.get('message_id') == str(latest.id))
        if not staff_entry and not direct_human:
            # Unattributed automation is not evidence that a teammate answered
            # the customer. A provider-accepted, attributed manual answer is:
            # use that exact message below rather than an older Mira reply.
            return blocked, None
    cutoff = max(latest.created_at, session.last_reply_at or latest.created_at, scope_start)
    ended_at = await db.scalar(select(Message.created_at).join(PilotRun, PilotRun.message_id == Message.id)
        .where(PilotRun.session_id == session.id, PilotRun.status == 'no_reply',
            Message.created_at >= scope_start,
            Message.created_at < trigger.created_at).order_by(Message.created_at.desc()).limit(1))
    if ended_at:
        cutoff = max(cutoff, ended_at)
    messages = list(await db.scalars(select(Message).where(Message.conversation_id == session.conversation_id,
        Message.sender_type == SenderType.CUSTOMER, Message.created_at > cutoff,
        Message.created_at <= trigger.created_at).order_by(Message.created_at, Message.id).limit(31)))
    if not messages or len(messages) > 30 or trigger.id not in {m.id for m in messages}:
        return blocked, None
    result = {'messages': [{'id': str(m.id), 'text': redact_sensitive_text(m.content or '')[:1200]} for m in messages],
        'allowed_reasons': []}
    if any(m.message_type != MessageType.TEXT or not (m.content or '').strip()
        # WhatsApp inbound timestamps have second precision, unlike local sends.
        or (m.provider_sent_at and m.provider_sent_at < latest.created_at.replace(microsecond=0))
        or semantic_action_required(m.content) for m in messages):
        return result, None
    for message in messages:
        if not message.reply_to_message_id and not message.reply_to_whatsapp_id:
            continue
        # A thanks quoting the answer we just gave can close a turn. A quoted
        # yes/design selection, older question or unresolved reference cannot.
        quotes_latest = (not message.reply_to_message_id or message.reply_to_message_id == latest.id) and (
            not message.reply_to_whatsapp_id or message.reply_to_whatsapp_id == latest.whatsapp_message_id)
        if not quotes_latest or payment_acceptance(message.content):
            return result, None
    # A yes after a question/offer is an answer requiring action, not a closing
    # acknowledgement. Explicitly deferring or declining can end that exchange.
    reasons = ['customer_will_return', 'declined']
    proposal = (previous.proposal or {}) if previous else {}
    payload = (outbound.payload or {}) if outbound else {}
    staff_result = (staff_entry.result or {}) if staff_entry else {}
    question_or_offer = bool(any(mark in (latest.content or '') for mark in ('?', '\u061f')) or proposal.get('_payment_offer') or payload.get('_payment_offer'))
    pending_approval = bool(question_or_offer or latest.message_type != MessageType.TEXT
        or (direct_human and semantic_action_required(latest.content or ''))
        # A queued preview is work we owe, not a finished design awaiting approval.
        # Acknowledging its preparation must not force another status reply.
        or proposal.get('design_ids')
        or proposal.get('_source') == 'design_preview'
        or payload.get('_payment_id')
        or (staff_entry and staff_entry.kind == 'design')
        or staff_result.get('design_request')
        or (staff_result.get('action_request') or {}).get('kind') == 'send_advance_request'
        # An open preview is an open offer even after a later text: the owner brain answers an ok to it.
        or (await _open_preview_for_owner(db, cfg, session, scope_start)))
    gratitude = all(thanks_only(m.content) for m in messages)
    if pending_approval and not gratitude and all(closing_ack(m.content) or re.fullmatch(
        r'(?:done|approved|confirmed|perfect|looks good|go ahead|this one)[.!🙏👍😊✨\s]*',
        m.content.strip(), re.I) for m in messages):
        return result, {"pending_approval": pending_approval}
    if not question_or_offer and (not pending_approval or gratitude):
        reasons.insert(0, 'acknowledgement')
    result['allowed_reasons'] = reasons
    return result, {"pending_approval": pending_approval}


async def _open_preview_for_owner(db, cfg, session, since):
    from app.services import customer_pilot_brain as brain
    from app.services.customer_pilot_flow import open_preview
    return brain.brain_for(cfg, session.conversation_id, session) == 'owner' and await open_preview(db, session, since)


async def completion_context(db, session, run):
    """The end-of-turn contract the model and the gateway share; see completion_state."""
    return (await completion_state(db, session, run))[0]


def actionable_text(text):
    """Conservative legacy-worker guard; not used to veto semantic endings."""
    return bool('?' in text or payment_acceptance(text, explicit=True) or re.search(
        r'\b(?:what|why|where|when|how|which|price|cost|refund|cancel|change|update|batao|kitna|kab|kahan)\b'
        r'|\b(?:please|pls|plz|can you|could you|send me|bhej do)\b', text, re.I))


def semantic_action_required(text):
    """Protect actual questions/requests without classifying endings by keywords.

    A courtesy or embedded temporal clause ("please wait", "when I get home")
    does not imply an action. An imperative to send/call/change still does,
    including "send the request now, I will pay later". The model determines
    the meaning of everything else; it must cover the complete customer burst.
    """
    if '?' in text or payment_acceptance(text, explicit=True):
        return True
    clauses = re.split(r'[.!;\n,]+|\b(?:but|also|and|lekin|magar)\b', text, flags=re.I)
    for clause in clauses:
        value = clause.strip().lower()
        value = re.sub(r'^(?:(?:ok|okay|yes|ji|haan|ha|sure|thanks)\s+)+', '', value)
        value = re.sub(r'^(?:please|pls|plz)\s+', '', value)
        if re.match(r'^(?:what|why|where|when|how|which)\s+(?:is|are|do|does|did|will|can|could|would|should|much|many)\b', value):
            return True
        if re.match(r'^(?:(?:can|could|would|will)\s+you\s+(?:please\s+)?)?'
            r'(?:send|share|show|give|call|remind|refund|cancel|change|update|confirm|book|create|approve|proceed|batao|bhej(?:o|iye)?)\b', value):
            return True
        if re.match(r'^(?:qr|scanner|(?:whatsapp\s+)?payment(?:\s+(?:link|request|interface))?|link|request)\s+'
            r'(?:dalo|bhej(?:o|iye)?|send|share|de\s+do)\b', value):
            return True
        if re.match(r'^i\s+(?:want|need|would like)\s+(?:(?:a|the)\s+)?'
            r'(?:refund|payment\s+(?:link|request|interface)|callback|call|change|update)\b', value):
            return True
        if re.match(r'^(?:i\s+(?:approve|confirm|accept)\b|approved\b|confirmed\b|'
            r'(?:i(?:\s+have|\x27ve)?\s+)?paid\b|payment\s+(?:done|successful|complete(?:d)?|sent)\b)', value):
            return True
    return False


async def may_end_turn(db, session, run, decision=None):
    state = await completion_context(db, session, run)
    if not state['allowed_reasons']:
        return False
    if decision is None:
        # Compatibility only for workers already in flight at rollout. New
        # model schemas require the explicit semantic decision.
        return ('acknowledgement' in state['allowed_reasons']
            and all(not actionable_text(m['text']) and closing_ack(m['text']) for m in state['messages']))
    actual = [m['id'] for m in state['messages']]
    if len(decision.message_ids) != len(set(decision.message_ids)) or set(decision.message_ids) != set(actual):
        return False
    if decision.reason not in state['allowed_reasons']:
        return False
    # A bare affirmative cannot be relabelled as deferral to bypass an offer.
    if decision.reason != 'acknowledgement' and all(closing_ack(m['text']) for m in state['messages']):
        return False
    return True
