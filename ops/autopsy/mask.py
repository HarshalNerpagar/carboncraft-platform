"""Masking for chat text before it leaves the database host step (analyst input, reports). Stdlib only.

Best effort, erring toward over-masking. Masked: the customer's own name and its parts, names typed after
"my name is" / "mera naam" / "name on card", known staff names, the business payee name shown in QR messages,
emails, UPI ids and upi:// links, phone numbers,
any run of 7+ digits, six-digit PIN codes, and whole messages that look like a postal address.
Not masked: other people's names typed freely in a message (no reliable detector).
"""
import re

_UPI_LINK = re.compile(r'upi://\S+', re.IGNORECASE)
_URL = re.compile(r'https?://(?P<host>[^/\s?#]+)\S*', re.IGNORECASE)
_EMAIL = re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+')
_UPI = re.compile(r'(?<![\w.])[\w.\-]{2,}@[A-Za-z][A-Za-z0-9]{1,}(?![\w@])')
_PHONE = re.compile(r'(?<![\w])\+?\d(?:[\s().-]{0,2}\d){9,}(?!\w)')
_LONGNUM = re.compile(r'(?<![\w])\d(?:[\s-]?\d){6,}(?!\w)')
_PIN = re.compile(r'(?<![\w₹.,])[1-9]\d{2}\s?\d{3}(?![\w,])')
_NAME_INTRO = re.compile(
    r"(?i)(?P<lead>\b(?:(?:my name is|my name'?s|mera naam|mera nam|mera name|name on (?:the |my )?card|card (?:pe|par|per) naam)"
    r"\s*(?:is|hai|h|:|-|=)?|(?:name|naam)\s*[:=\-])\s*)(?P<value>[^\n,.;!?:]{1,40})")
_ADDRESS_WORDS = re.compile(
    r'(?i)(?<!\w)(?:house|h\.?\s?no|flat|plot|floor|street|road|rd|lane|gali|nagar|colony|sector|block|apartment|apt|tower'
    r'|society|near|opp|opposite|landmark|village|vill|post|p\.?o|tehsil|district|dist|mohalla|ward|chowk|bazar|bazaar|marg'
    r'|pincode|pin\s?code|address|addr|ward\s?no)(?!\w)')
_STOP = frozenset({'card', 'cards', 'metal', 'gold', 'black', 'silver', 'king', 'queen', 'the', 'sir', 'madam', 'mam', 'maam',
                   'bhai', 'bhaiya', 'ji', 'mr', 'mrs', 'ms', 'dr', 'india', 'carbon', 'craft', 'carboncraft', 'team', 'admin',
                   'mira', 'shop', 'store', 'official', 'user', 'customer', 'hello', 'hii', 'love', 'you', 'and', 'for', 'with'})


def name_parts(*names):
    """Distinct maskable parts of the given names: whole names plus each word of 3+ letters, longest first."""
    parts = set()
    for name in names:
        name = ' '.join(str(name or '').split())
        if not name:
            continue
        words = [w for w in re.findall(r'[^\W\d_]+', name) if len(w) >= 3 and w.lower() not in _STOP]
        if words:
            parts.add(name)
        parts.update(words)
    return sorted(parts, key=lambda p: (-len(p), p.lower()))


def looks_like_address(text):
    words = {m.group().lower() for m in _ADDRESS_WORDS.finditer(text)}
    has_pin = bool(_PIN.search(text))
    return len(words) >= 3 or (has_pin and len(words) >= 1) or (has_pin and len(text) > 40 and text.count(',') >= 2)


_PAYEE_LINE = re.compile(r'(should show \*)([^*\n]{2,60})(\*)', re.IGNORECASE)


def mask(text, names=(), staff=(), payees=()):
    """Masked copy of one message or free-text field."""
    text = str(text or '')
    if not text:
        return text
    if looks_like_address(text):
        return f'[ADDRESS REDACTED, {len(text)} chars]'
    text = _UPI_LINK.sub('[UPI_LINK]', text)
    text = _URL.sub(lambda m: f"[LINK {m.group('host').lower()}]", text)
    text = _EMAIL.sub('[EMAIL]', text)
    text = _UPI.sub('[UPI_ID]', text)

    def intro(m):
        value = m.group('value')
        if not value.strip() or value.strip().startswith('['):
            return m.group(0)
        return m.group('lead') + '[NAME]'
    text = _NAME_INTRO.sub(intro, text)
    text = _PAYEE_LINE.sub(lambda m: m.group(1) + '[PAYEE]' + m.group(3), text)
    for label, parts in (('[NAME]', name_parts(*names)), ('[STAFF]', name_parts(*staff)), ('[PAYEE]', name_parts(*payees))):
        for part in parts:
            text = re.sub(rf'(?<!\w){re.escape(part)}(?!\w)', label, text, flags=re.IGNORECASE)
    text = _PHONE.sub('[PHONE]', text)
    text = _LONGNUM.sub('[NUMBER]', text)
    text = _PIN.sub('[PIN]', text)
    return text


def mask_tree(value, names=(), staff=(), payees=()):
    """mask() applied to every string in a JSON-like value (keys untouched)."""
    if isinstance(value, str):
        return mask(value, names, staff, payees)
    if isinstance(value, list):
        return [mask_tree(v, names, staff, payees) for v in value]
    if isinstance(value, dict):
        return {k: mask_tree(v, names, staff, payees) for k, v in value.items()}
    return value
