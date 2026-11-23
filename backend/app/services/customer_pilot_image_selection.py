"""Conservative, zero-inference selection of already scoped conversation images.

Only clear nonvisual continuations omit older pictures. Ambiguous language keeps
the visual context; new/unanswered pictures and current quoted targets always win.
"""
import re

ORDER_GUIDE_THUMBNAIL = 'https://i.ytimg.com/vi/742ZIBOSYqs/maxresdefault.jpg'

_VISUAL_OR_REFERENCE = re.compile(
    r'\b(?:this|that|these|those|same|previous|earlier|first|second|third|last|'
    r'compare|comparison|both|one|another|other|selected|chosen|different|wrong|instead|actually|correction|not|no|'
    r'image|picture|photo|design|sample|preview|look|colour|color|finish|'
    r'black|silver|gold|blue|red|green|white|front|back|left|right|change|edit|logo|font|'
    r'ye|yeh|yehi|yahi|woh|wo|wahi|pehle|pichla|dono|wala|wali|nahi|nahin)\b',
    re.I,
)
_NONVISUAL_TOPIC = re.compile(
    r'\b(?:pay|payment|advance|deposit|balance|remaining|upi|razorpay|cod|'
    r'delivery|shipping|courier|dispatch|tracking|address|pincode|pickup|'
    r'atm|nfc|tap|swipe|chip|days|timeline|delivery time|kit|refund|'
    r'paise|paisa|bhugtan|bhejna|pahuch|pahunchega)\b', re.I,
)


def _value(value):
    return getattr(value, 'value', value)


def select_image_candidates(rows, quoted, last_reply_at, current_message_id=None, own_catalogue=frozenset()):
    """Return priority-ordered message objects and intentionally omitted IDs.

    `rows` and every `quoted` object must already be scoped by the caller. No
    reads, URLs, model calls, or persistent memory are introduced here.
    `own_catalogue` (diet.skip_own_images) holds the media references of our own
    catalogue and sample photos: those we sent are omitted, since the backend
    already knows which design each one is, unless the current burst quotes one.
    """
    customers = [m for m in rows if _value(m.sender_type) == 'customer']
    active = [m for m in customers if m.id == current_message_id
              or last_reply_at is None or m.created_at >= last_reply_at]
    if not active and customers:
        active = customers[-1:]
    text = ' '.join((m.content or '') for m in active).strip()
    # Never infer an unseen image is irrelevant from an empty or ambiguous yes.
    nonvisual = bool(text and _NONVISUAL_TOPIC.search(text)
                     and not _VISUAL_OR_REFERENCE.search(text))
    mandatory = {m.id for m in active}
    explicit = set()
    for m in active:
        target = quoted.get(m.id)
        if target:
            explicit.add(target.id)
            parent = quoted.get(target.id)
            if parent:
                explicit.add(parent.id)
    mandatory.update(explicit)
    candidates, omitted, seen = [], set(), set()
    ordered = []
    for m in reversed(rows):
        target = quoted.get(m.id)
        if target:
            ordered.append(target)
            parent = quoted.get(target.id)
            if parent:
                ordered.append(parent)
        ordered.append(m)
    # Preserve explicit-current-quote priority even when other burst messages
    # arrived later. The remainder retains the existing most-recent ordering.
    ordered.sort(key=lambda m: m.id not in explicit)
    for m in ordered:
        if m.id in seen or _value(m.message_type) not in {'image', 'sticker', 'document'}:
            continue
        seen.add(m.id)
        guide = (m.media_url == ORDER_GUIDE_THUMBNAIL
                 and _value(m.sender_type) != 'customer')
        ours = m.media_url in own_catalogue and _value(m.sender_type) != 'customer'
        if ((guide or ours) and m.id not in explicit) or (nonvisual and m.id not in mandatory):
            omitted.add(m.id)
        else:
            candidates.append(m)
    return candidates, omitted
