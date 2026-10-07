"""Small multilingual shortlist from the approved visual library.

Retrieval supplies evidence, not a send instruction or a made-up exact match.
No model call, external service, price inference or customer media indexing.
"""
import math
import re
import unicodedata
from collections import Counter
from difflib import get_close_matches

# Query aliases describe subjects/finishes, not invented stock or designs.
ALIASES = {
    'sher': 'lion', 'शेर': 'lion', 'सिंह': 'lion', 'simha': 'lion',
    'baagh': 'tiger', 'bagh': 'tiger', 'बाघ': 'tiger',
    'ghoda': 'horse', 'घोड़ा': 'horse', 'घोड़ा': 'horse',
    'ganesh': 'ganesha', 'गणेश': 'ganesha', 'गणेशा': 'ganesha',
    'bajrangbali': 'hanuman', 'बजरंगबली': 'hanuman', 'हनुमान': 'hanuman',
    'sona': 'gold', 'sone': 'gold', 'सोना': 'gold', 'गोल्ड': 'gold',
    'chandi': 'silver', 'चांदी': 'silver', 'सिल्वर': 'silver',
    'kala': 'black', 'kaala': 'black', 'काला': 'black', 'ब्लैक': 'black',
    'फोटो': 'photo', 'तस्वीर': 'photo', 'लोगो': 'logo',
    'डिजाइन': 'design', 'डिज़ाइन': 'design', 'डिज़ाइन': 'design',
    'कार्ड': 'card', 'सैंपल': 'sample', 'नमूना': 'sample',
    'american express': 'amex', 'am ex': 'amex', 'mx': 'amex',
    'बैटमैन': 'batman', 'hanumanji': 'hanuman',
}
STOP = set('a an and are as at be by can could do does for from have i in is it me my of on or our please the this that to we with you your want need like would send show some any hai hain h mujhe muje mera meri mere ka ki ke ko wala wali wale chahiye chaiye chahie dikhao dikhana bhejo bhejna dikha ji yes ok okay card cards metal design designs sample samples image images photo photos pic pics options finish front back both बनाना चाहिए मुझे मेरा मेरी का की के वाला वाली दिखाओ भेजो है हैं'.split())
COLOURS = {'black', 'gold', 'silver', 'green', 'blue', 'red', 'white', 'matte', 'brushed', 'steel', 'brass'}
BROWSE = {'sample', 'samples', 'design', 'designs', 'options', 'show', 'dikhao', 'dikhana', 'dikha', 'दिखाओ', 'नमूना', 'सैंपल'}


def normalized(value):
    text = unicodedata.normalize('NFKC', str(value or '')).casefold()
    text = ' '.join(re.findall(r'[a-z0-9]+|[\u0900-\u097f]+', text))
    for alias, canonical in sorted(ALIASES.items(), key=lambda pair: -len(pair[0])):
        text = re.sub(r'(?<!\w)' + re.escape(alias) + r'(?!\w)', canonical, text)
    return text


def tokens(value):
    return set(normalized(value).split()) - STOP


def customer_query(turns):
    """Current customer burst and real quoted targets; never our sales wording."""
    current = []
    for turn in reversed(turns):
        if turn.get('speaker') == 'customer':
            current.append(turn)
        elif current:
            break
    values, visual = [], False
    for turn in reversed(current):
        values.append(str(turn.get('text') or ''))
        visual |= bool(turn.get('image_label'))
        quoted = turn.get('reply_to')
        for _ in range(2):
            if not isinstance(quoted, dict):
                break
            values.append(str(quoted.get('text') or ''))
            visual |= bool(quoted.get('image_label'))
            quoted = quoted.get('reply_to')
    return normalized(' '.join(values)), visual


def shortlist(assets, turns, limit=16):
    query, visual = customer_query(turns)
    words = tokens(query)
    rows = []
    for asset in assets:
        identity = tokens(' '.join(str(asset.get(k, '')) for k in ('name', 'category', 'variant')))
        description = tokens(asset.get('description', ''))
        finish = tokens(asset.get('finish', ''))
        rows.append((asset, identity, description, finish))
    frequencies = Counter(t for _, name, desc, finish in rows for t in name | desc | finish)
    # Correct only distinctive longer library words. Never map an unknown
    # product onto a common word, colour or a short unrelated design name.
    for word in list(words):
        if word not in frequencies and word.isascii() and len(word) >= 5:
            closest = get_close_matches(word, [t for t in frequencies if len(t) >= 5], n=1, cutoff=.84)
            if closest:
                words.add(closest[0])
    subjects = words - COLOURS
    browse = bool(set(query.split()) & BROWSE)
    ranked = []
    for asset, name, desc, finish in rows:
        subject_matches = subjects & (name | desc)
        matched = words & (name | desc | finish)
        # A missing Batman/company-logo entry must not turn into arbitrary
        # black cards merely because the customer also specified black/gold.
        if subjects and not subject_matches:
            continue
        if words and not matched:
            continue
        if not words and not (browse or visual):
            continue
        score = sum((1 + math.log((len(rows) + 1) / (frequencies[t] + 1)))
            * (3 if t in name else 2 if t in desc else .6) for t in matched)
        preference = int(asset.get('preferred_sample', False))
        # Prefer originals only within the requested subject/finish. A real
        # unrelated sample never outranks a better matching catalogue design.
        ranked.append((score, preference, int(asset.get('asset_kind') == 'sample_photo'), asset))
    if not ranked and visual:
        # Unknown screenshots need a bounded browse index for identification;
        # that does not establish a match or authorize a sample send.
        ranked = [(0, 0, 0, a) for a in assets]
    ranked.sort(key=lambda row: (-row[0], -row[1], -row[2]))
    result = []
    for score, _, _, asset in ranked[:limit]:
        item = {k: asset[k] for k in ('id', 'name', 'category', 'finish', 'finish_id', 'asset_kind', 'view', 'variant', 'preferred_sample') if k in asset}
        item['description'] = str(asset.get('description', ''))[:220]
        item['retrieval'] = 'matching_metadata' if score else 'browse_reference'
        result.append(item)
    return result
