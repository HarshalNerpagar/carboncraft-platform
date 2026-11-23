"""QR moment v2: the payment step in the customer's language, behind `qr_moment_v2.enabled` (default off).

Weekly reviews (Nov 9, 16, 23) lost every QR chat at the same template: a personal payee with no explanation, no
real cards shown, no confirmation time, English inside a Hindi/Hinglish chat, a QR offered on a bare "Ok", an
English order-summary card that re-asks for the QR, the chip-move route priced late, COD answered with surcharge
maths. See docs/council/qrmoment.md.

With the flag off nothing here is reached: prompts, payloads and gateway decisions are byte-identical to before.
With it on:
- the server-written QR explanation and offer card come from LINES, in the customer's language, with every name
  and amount filled by the backend (the model never types the payee's name or an amount);
- up to MAX_PROOF founder-approved real sample photos follow a first QR, when configured;
- a burst of bare acknowledgements cannot start a payment offer, and cannot be passed off as an explicit request;
- both brains get QR_MOMENT_RULES appended (never the private staff panel).

LINES is the founder approval sheet: each customer-facing line has an ID and three variants. Change wording here only.
"""
import re
import unicodedata

FLAG = 'qr_moment_v2'
DEFAULT_CONFIRM_HOURS = 2
MAX_PROOF = 3
LANGUAGES = ('english', 'hinglish', 'hindi')

# Founder approval sheet. {placeholders} are filled by the backend only: amounts from the ledger/quote calculator,
# {payee_name} from the enabled UPI receiving profile, {payee_role} and {confirm_hours} from qr_moment_v2 config.
LINES = {
    # QR explanation (sent by the server right after the QR image)
    'QR-HEAD': {
        'english': '*Booking advance: {amount}*',
        'hinglish': '*Booking advance: {amount}*',
        'hindi': '*बुकिंग एडवांस: {amount}*'},
    'QR-HEAD-FULL': {
        'english': '*Full payment: {amount}*',
        'hinglish': '*Full payment: {amount}*',
        'hindi': '*पूरा पेमेंट: {amount}*'},
    'QR-PICKUP': {
        'english': ' (includes {pickup} pickup)',
        'hinglish': ' ({pickup} pickup shamil hai)',
        'hindi': ' ({pickup} पिकअप शामिल है)'},
    'QR-ORDER': {
        'english': 'Order: {order} · Total: {total}',
        'hinglish': 'Order: {order} · Total: {total}',
        'hindi': 'ऑर्डर: {order} · कुल: {total}'},
    'QR-REST': {
        'english': 'The remaining {rest} is paid only when your card is ready, before dispatch.',
        'hinglish': 'Baaki {rest} tabhi dena hai jab aapka card ready ho jaye, dispatch se pehle.',
        'hindi': 'बाकी {rest} तभी देना है जब आपका कार्ड तैयार हो जाए, डिस्पैच से पहले।'},
    'QR-REST-COD': {
        'english': 'The remaining {rest} is paid on delivery.',
        'hinglish': 'Baaki {rest} delivery par dena hai.',
        'hindi': 'बाकी {rest} डिलीवरी पर देना है।'},
    'QR-PAYEE': {
        'english': '🔒 Your UPI app will show *{payee_name}*, {payee_role}. We are a small workshop in Nashik, so payments come to this personal account.',
        'hinglish': '🔒 UPI app mein *{payee_name}* naam dikhega, {payee_role}. Hum Nashik ki ek chhoti workshop hain, isliye payment isi personal account mein aata hai.',
        'hindi': '🔒 UPI ऐप में *{payee_name}* नाम दिखेगा, {payee_role}। हम नासिक की एक छोटी वर्कशॉप हैं, इसलिए पेमेंट इसी पर्सनल अकाउंट में आता है।'},
    'QR-PAYEE-NOROLE': {
        'english': '🔒 Your UPI app will show *{payee_name}*. We are a small workshop in Nashik, so payments come to this personal account.',
        'hinglish': '🔒 UPI app mein *{payee_name}* naam dikhega. Hum Nashik ki ek chhoti workshop hain, isliye payment isi personal account mein aata hai.',
        'hindi': '🔒 UPI ऐप में *{payee_name}* नाम दिखेगा। हम नासिक की एक छोटी वर्कशॉप हैं, इसलिए पेमेंट इसी पर्सनल अकाउंट में आता है।'},
    'QR-CHECK': {
        'english': 'Please check the name and amount before paying.',
        'hinglish': 'Pay karne se pehle naam aur amount check kar lijiye.',
        'hindi': 'पे करने से पहले नाम और अमाउंट चेक कर लीजिए।'},
    'QR-CONFIRM': {
        'english': '⏱️ After paying, send the screenshot here. Our team usually confirms within {confirm_hours} hours, then sends your card and delivery details form.',
        'hinglish': '⏱️ Payment ke baad screenshot yahin bhejiye. Hamari team usually {confirm_hours} ghante mein confirm karke card aur delivery details ka form bhej deti hai.',
        'hindi': '⏱️ पेमेंट के बाद स्क्रीनशॉट यहीं भेजिए। हमारी टीम आमतौर पर {confirm_hours} घंटे में कन्फर्म करके कार्ड और डिलीवरी डिटेल्स का फॉर्म भेज देती है।'},
    'QR-PROOF': {
        'english': '📸 Below are real photos of cards we have made.',
        'hinglish': '📸 Neeche hamare banaye hue cards ki asli photos hain.',
        'hindi': '📸 नीचे हमारे बनाए हुए कार्ड्स की असली फोटो हैं।'},
    'QR-ASK': {
        'english': 'Any question before you pay?',
        'hinglish': 'Payment se pehle koi sawaal hai?',
        'hindi': 'पेमेंट से पहले कोई सवाल है?'},
    # Offer card (server-written terms before the QR; replaces the English summary + "Shall I send the payment QR?")
    'OFFER-REST-COD': {
        'english': 'The remaining {rest} is paid on delivery (includes {cod_fee} COD charge).',
        'hinglish': 'Baaki {rest} delivery par dena hai ({cod_fee} COD charge shamil hai).',
        'hindi': 'बाकी {rest} डिलीवरी पर देना है ({cod_fee} COD चार्ज शामिल है)।'},
    'OFFER-TOTAL': {
        'english': 'Total: {total}',
        'hinglish': 'Total: {total}',
        'hindi': 'कुल: {total}'},
    'OFFER-CARDS': {
        'english': '{count} cards in one order',
        'hinglish': 'Ek order mein {count} cards',
        'hindi': 'एक ऑर्डर में {count} कार्ड'},
    'OFFER-SELF': {'english': 'Self-transfer', 'hinglish': 'Self-transfer', 'hindi': 'सेल्फ-ट्रांसफर'},
    'OFFER-FULL': {'english': 'Full service', 'hinglish': 'Full service', 'hindi': 'फुल सर्विस'},
    'OFFER-DESIGN-OURS': {
        'english': 'Our design with your details',
        'hinglish': 'Hamara design, aapki details ke saath',
        'hindi': 'हमारा डिज़ाइन, आपकी डिटेल्स के साथ'},
    'OFFER-DESIGN-CUSTOM': {
        'english': 'Your customised design',
        'hinglish': 'Aapka customised design',
        'hindi': 'आपका कस्टमाइज़्ड डिज़ाइन'},
    'OFFER-DESIGN-CUSTOM-TAP': {
        'english': 'Your customised TapNpay design',
        'hinglish': 'Aapka customised TapNpay design',
        'hindi': 'आपका कस्टमाइज़्ड TapNpay डिज़ाइन'},
    'OFFER-ASK': {
        'english': 'Shall I send the QR for the booking advance?',
        'hinglish': 'Booking advance ka QR bhej doon?',
        'hindi': 'बुकिंग एडवांस का QR भेज दूं?'},
    'OFFER-ASK-FULL': {
        'english': 'Shall I send the QR for the full payment?',
        'hinglish': 'Full payment ka QR bhej doon?',
        'hindi': 'पूरे पेमेंट का QR भेज दूं?'},
    # Model-facing approved answer to "who is this?" / "why a personal account?" ({{payee_name}} stays a slot)
    'QR-WHO': {
        'english': 'The payment goes to *{payee_name}*, {payee_role}. We are a small workshop in Nashik, so we take payments on this personal UPI account. Our team checks every screenshot and confirms your order here.',
        'hinglish': 'Payment *{payee_name}* ke account mein jaata hai, {payee_role}. Hum Nashik ki ek chhoti workshop hain, isliye payment isi personal UPI account par lete hain. Hamari team har screenshot check karke yahin order confirm karti hai.',
        'hindi': 'पेमेंट *{payee_name}* के अकाउंट में जाता है, {payee_role}। हम नासिक की एक छोटी वर्कशॉप हैं, इसलिए पेमेंट इसी पर्सनल UPI अकाउंट पर लेते हैं। हमारी टीम हर स्क्रीनशॉट चेक करके यहीं ऑर्डर कन्फर्म करती है।'},
    'QR-WHO-NOROLE': {
        'english': 'The payment goes to *{payee_name}*. We are a small workshop in Nashik, so we take payments on this personal UPI account. Our team checks every screenshot and confirms your order here.',
        'hinglish': 'Payment *{payee_name}* ke account mein jaata hai. Hum Nashik ki ek chhoti workshop hain, isliye payment isi personal UPI account par lete hain. Hamari team har screenshot check karke yahin order confirm karti hai.',
        'hindi': 'पेमेंट *{payee_name}* के अकाउंट में जाता है। हम नासिक की एक छोटी वर्कशॉप हैं, इसलिए पेमेंट इसी पर्सनल UPI अकाउंट पर लेते हैं। हमारी टीम हर स्क्रीनशॉट चेक करके यहीं ऑर्डर कन्फर्म करती है।'},
}


def settings(cfg):
    value = (cfg or {}).get(FLAG)
    return value if isinstance(value, dict) else {}


def enabled(cfg):
    """Only an explicit true turns it on; absent, false or malformed is today's behaviour."""
    return settings(cfg).get('enabled') is True


def confirm_hours(cfg):
    value = settings(cfg).get('confirm_hours', DEFAULT_CONFIRM_HOURS)
    return value if isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 48 else DEFAULT_CONFIRM_HOURS


def payee_role(cfg, language):
    """Founder-supplied relationship of the payee ("our founder's father"), per language; None when not set."""
    roles = settings(cfg).get('payee_role')
    value = roles.get(language) if isinstance(roles, dict) else None
    if not isinstance(value, str):
        return None
    value = ' '.join(value.split())
    return value if 0 < len(value) <= 80 and not re.search(r'[{}*\d]|https?:|www\.', value) else None


def line(key, language, **values):
    variants = LINES[key]
    return variants.get(language, variants['english']).format(**values)


def _inr(paise):
    from app.services.customer_pilot_policy import _inr as inr
    return inr(paise)


def explanation(payment, order, recipient, tap, language, cfg):
    """The v2 text that follows the QR image. Same facts as direct_qr.explanation, in the customer's language,
    plus who receives the money and why, the confirmation time and a closing question."""
    from app.models.payment import PaymentType
    from app.services.customer_pilot_policy import QuoteSpec, product_name, quote_card_lines
    amount = int(payment.amount * 100)
    remaining = int((order.amount - order.total_paid - payment.amount) * 100)
    quote = (payment.gateway_response or {}).get('quote', {})
    full = payment.payment_type == PaymentType.FULL
    text = line('QR-HEAD-FULL' if full else 'QR-HEAD', language, amount=_inr(amount))
    if quote.get('pickup_fee_paise'):
        text += line('QR-PICKUP', language, pickup=_inr(quote['pickup_fee_paise']))
    if (quote.get('spec') or {}).get('extra_cards'):
        cards = quote_card_lines(QuoteSpec.model_validate(quote['spec']))
        text += '\n' + line('OFFER-CARDS', language, count=len(cards)) + ':\n' + '\n'.join(cards)
    elif ((payment.gateway_response or {}).get('pilot') or {}).get('direct_close'):
        spec = QuoteSpec.model_validate(quote['spec'])
        text += (f"\n{product_name(spec)}{' · custom design' if spec.custom and spec.tier != 'tapnpay' else ''}"
                 f" · {line('OFFER-SELF' if spec.service == 'self' else 'OFFER-FULL', language)}")
    text += '\n' + line('QR-ORDER', language, order=order.order_number, total=_inr(int(order.amount * 100)))
    if remaining:
        cod = (quote.get('spec') or {}).get('payment_plan') == 'cod'
        text += '\n' + line('QR-REST-COD' if cod else 'QR-REST', language, rest=_inr(remaining))
    paragraphs = [text]
    if tap:
        paragraphs.append(tap)
    role = payee_role(cfg, language)
    paragraphs.append(line('QR-PAYEE' if role else 'QR-PAYEE-NOROLE', language, payee_name=recipient, payee_role=role)
                      + '\n' + line('QR-CHECK', language))
    paragraphs.append(line('QR-CONFIRM', language, confirm_hours=confirm_hours(cfg)))
    paragraphs.append(line('QR-ASK', language))
    return '\n\n'.join(paragraphs)


def with_proof(text, language):
    """Insert the proof line before the closing question, so the question stays the last line."""
    head, _, ask = text.rpartition('\n\n')
    return f"{head}\n\n{line('QR-PROOF', language)}\n\n{ask}" if head else text


def offer_body(quote, language, *, tap=None, ask=None):
    """The direct-QR offer card in the customer's language. Booking-advance framing; one closing question."""
    from app.services.customer_pilot_policy import product_name, quote_card_lines
    spec = quote.spec
    full = spec.payment_plan == 'full'
    body = line('QR-HEAD-FULL' if full else 'QR-HEAD', language, amount=_inr(quote.pay_now_paise))
    if quote.pickup_fee_paise:
        body += line('QR-PICKUP', language, pickup=_inr(quote.pickup_fee_paise))
    if quote.balance_paise:
        body += '\n' + (line('OFFER-REST-COD', language, rest=_inr(quote.balance_paise), cod_fee=_inr(quote.cod_surcharge_paise))
                        if spec.payment_plan == 'cod' else line('QR-REST', language, rest=_inr(quote.balance_paise)))
    total = line('OFFER-TOTAL', language, total=_inr(quote.total_paise))
    if spec.extra_cards:
        body += f"\n{total} · {line('OFFER-CARDS', language, count=quote.quantity)}\n" + '\n'.join(quote_card_lines(spec))
    else:
        design = (product_name(spec) if spec.mx_variant else line('OFFER-DESIGN-CUSTOM-TAP', language)
                  if spec.custom and spec.tier == 'tapnpay' else line('OFFER-DESIGN-CUSTOM', language) if spec.custom
                  else line('OFFER-DESIGN-OURS', language))
        service = line('OFFER-SELF' if spec.service == 'self' else 'OFFER-FULL', language)
        body += f"\n{total} · {service} · {design}"
    if tap:
        body += f"\n\n{tap}"
    closing = ask.strip() if isinstance(ask, str) and ask.strip() else line('OFFER-ASK-FULL' if full else 'OFFER-ASK', language)
    return body + f"\n\n{closing}"


# ---- bare acknowledgements ---------------------------------------------------------------------------------------
# "ok", "hmm", "acha", "theek hai", "ji", a thumbs-up: a receipt, not readiness to pay. Deliberately excludes
# yes/haan/ha, which answer a question. Any digit, question mark or other word makes it not bare.
_ACK_TOKEN = re.compile(
    r'(?:o+k+(?:a+y+|e+y+|i+e+|y+)?|k+|o+h+k+|h+m+|a+c+h+a+|a+c+h+h+a+|a+c+c+h+a+|a+c+c+h+h+a+|t+h+e+e+k+h?|t+h+i+k+'
    r'|h+a+i+|h+e+|j+i+|j+e+e+|alright|fine|cool|nice|noted|sir|bhai|maam|madam'
    r'|ओके|ठीक|है|अच्छा|अच्छे|हम्म*|जी)')
_COURTESY_ONLY = frozenset(('sir', 'bhai', 'maam', 'madam', 'है', 'hai', 'he'))


def bare_ack(text):
    value = (text or '').strip().lower()
    if not value or '?' in value or '\u061f' in value or re.search(r'\d', value):
        return False
    # Punctuation, symbols (emoji, skin tones), separators and joiners become spaces; Devanagari vowel signs stay.
    value = ''.join(' ' if unicodedata.category(c)[0] in 'PSZ' or unicodedata.category(c) == 'Cf' or c == '\ufe0f'
                    else c for c in value)
    tokens = value.split()
    if not tokens:
        return True  # emoji or punctuation alone (👍, 🙏, 👌)
    return all(_ACK_TOKEN.fullmatch(t) for t in tokens) and any(t not in _COURTESY_ONLY for t in tokens)


# Same prose test as customer_pilot_payments.requested_quote_evidence (offered_to_send): a teammate's or Mira's
# typed question asking to send the payment.
_PROSE_PAYMENT_QUESTION = re.compile(
    r'\b(?:shall|should|may|can) i send(?: you)? (?:the |a )?(?:whatsapp )?payment '
    r'(?:request|link|interface|qr(?: code)?|scanner)\b[^?]*\?')


async def bare_ack_offer_blocked(db, conv, session, run):
    """True when the whole unanswered burst is bare acknowledgements and our last message did not ask to send the
    payment. Answering our own payment question ("Shall I send the QR?" -> "ok") stays consent, as today."""
    from sqlalchemy import select
    from app.models import Message, MessageType, SenderType
    from app.models.customer_pilot import PilotOutbound as Outbound
    from app.services.customer_pilot_payment_intent import unanswered_burst
    trigger = await db.get(Message, run.message_id) if run and run.message_id else None
    if not trigger or trigger.sender_type != SenderType.CUSTOMER or trigger.conversation_id != conv.id:
        return False
    _, burst = await unanswered_burst(db, conv, session, trigger)
    if not burst or not all(m.message_type == MessageType.TEXT and bare_ack(m.content) for m in burst):
        return False
    seller = await db.scalar(select(Message).where(Message.conversation_id == conv.id,
        Message.sender_type != SenderType.CUSTOMER, Message.created_at < burst[0].created_at)
        .order_by(Message.created_at.desc(), Message.id.desc()).limit(1))
    if not seller:
        return True
    if seller.whatsapp_message_id and await db.scalar(select(Outbound.id).where(
            Outbound.provider_id == seller.whatsapp_message_id, Outbound.status == 'sent',
            Outbound.payload['_payment_offer'].astext.is_not(None)).limit(1)):
        return False
    return not _PROSE_PAYMENT_QUESTION.search((seller.content or '').lower())


# ---- proof photos ------------------------------------------------------------------------------------------------
def proof_ids(cfg):
    """Configured real sample photos (manifest ids, asset_kind sample_photo), at most MAX_PROOF. Empty by default:
    the founder picks them (or supplies delivered-card photos to add to the reviewed sample library)."""
    from app.services.customer_pilot_media import samples
    wanted = settings(cfg).get('proof_sample_ids')
    if not isinstance(wanted, list):
        return []
    library = {item['id']: item for item in samples()}
    found = [i for i in dict.fromkeys(wanted) if isinstance(i, str) and (library.get(i) or {}).get('asset_kind') == 'sample_photo']
    return found[:MAX_PROOF]


async def proof_payloads(db, cfg, conv, payment_payload):
    """Proof photos to follow a FIRST direct QR presentation; none on a resend or for photos this chat already has."""
    from app.models.payment import Payment
    from uuid import UUID
    ids = proof_ids(cfg)
    if not ids or not payment_payload or not payment_payload.get('_direct_qr'):
        return []
    payment = await db.get(Payment, UUID(payment_payload['_payment_id']))
    if not payment or (payment.gateway_response or {}).get('qr_history'):
        return []
    from app.services.customer_pilot_asset_context import history, registry
    _, _, _, sample_resource = registry()
    had = {key for key, value in (await history(db, conv)).items() if value['status'] != 'failed'}
    from app.services.customer_pilot_media import design_payload, samples
    assets = {item['id']: item for item in samples()}  # the reviewed, hash-checked sample library only
    return [{**design_payload(assets[i]), '_qr_proof': True} for i in ids
            if i in assets and sample_resource.get(i, i) not in had]


# ---- model policy ------------------------------------------------------------------------------------------------
QR_MOMENT_RULES = (
    "QR MOMENT: The QR step is where buyers drop off; make it feel safe. qr_moment in context has the approved facts.\n"
    "- Language: at the payment step write only in the customer's language (qr_moment.language). The server's offer card and QR "
    "message are already in that language; never add an English order summary.\n"
    "- Payee: the server's QR message names who receives the money and why it is a personal account. If the customer asks who "
    "the payee is, why a personal account, or whether this is safe, reply with qr_moment.payee_line exactly (it keeps "
    "{{payee_name}}; never type the payee's name yourself), then one line of reassurance.\n"
    "- Proof: for trust, fraud, 'real or fake' or advance worries, send up to 3 of qr_moment.proof_sample_ids (or other real "
    "sample photos) in design_ids without asking. The server already attaches them after a first QR; do not repeat them.\n"
    "- Confirmation time: our team confirms a payment screenshot usually within qr_moment.confirm_hours hours. Never promise "
    "instant or automatic confirmation.\n"
    "- Advance framing: {{quote_upfront}} / {{classic_deposit}} is a booking advance; the rest ({{quote_balance}}) is paid only "
    "when the card is ready, before dispatch. For a COD or 'pay on delivery' asker, lead with this framing, then say COD "
    "is possible with its extra charge ({{quote_cod_fee}}) in one line. Never open with 'full COD isn't possible' or surcharge "
    "arithmetic.\n"
    "- Bare acknowledgement: 'ok', 'okay', 'hmm', 'acha', 'theek hai', 'ji' or a thumbs-up alone is not readiness to pay. Do not "
    "set payment_offer=true for it unless it answers our own message asking to send the payment (then use payment_decision "
    "accept_offer). Otherwise ask one concrete next-step question: the design, who moves the chip, or any doubt. The backend "
    "refuses a payment offer on a bare acknowledgement.\n"
    "- No re-asking: when the customer has clearly asked for the QR or accepted the current payment question, use "
    "payment_decision. Never send another summary asking whether to send the QR.\n"
    "- Who moves the chip: until the customer has said whether they will move the chip themselves or want us to, quote BOTH routes "
    "in the same reply, never only self-transfer: with quote set (single card, not TapNpay) use {{route_self}} self-transfer (you "
    "move the chip with our video) and {{route_full}} full service (we move it; {{pickup_fee}} more if we collect your card). "
    "Without a quote use {{classic_self}} / {{classic_full}} or the AMEX slots.\n"
    "- End every payment-step reply with one short question.\n")


def policy(base, cfg, read_only):
    """Both brains' customer policy, with QR_MOMENT_RULES only while the flag is on. Never the staff panel."""
    return base + QR_MOMENT_RULES if enabled(cfg) and not read_only else base


async def context(db, cfg, conv):
    """Facts the rules refer to; added to the scoped context only while the flag is on."""
    from app.services.customer_pilot_payments import customer_language
    language = await customer_language(db, conv)
    role = payee_role(cfg, language)
    return {'language': language, 'confirm_hours': confirm_hours(cfg), 'proof_sample_ids': proof_ids(cfg),
            'payee_line': line('QR-WHO' if role else 'QR-WHO-NOROLE', language, payee_name='{{payee_name}}', payee_role=role)}


async def payee_name(db, conv):
    """{{payee_name}} for a model reply: the enabled receiving profile's display name, never model text."""
    from app.services.customer_pilot_direct_qr import profile_for
    return (await profile_for(db, conv))['recipient']
