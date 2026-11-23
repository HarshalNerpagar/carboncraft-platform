#!/usr/bin/env python3
"""Build the Mira gate's regression set: about 120 real moments from production history. Read-only.

Every query runs inside BEGIN READ ONLY with default_transaction_read_only=on, through psql in the Postgres
container (the same path scripts/mira_weekly_review.py uses). Nothing is written to the database.

A moment is one sent model turn (customer_pilot_runs, status sent, no _source, triggered by a customer message):
the conversation up to that message (last 60, pictures by local reference only), the memory and lead the previous
turn left, the state the prompt reads at that time (last sent quote and its message, payment invitation, payment
request sent, verified or pending payment, staff tasks, resources sent, first reply), the live lessons at that
time, the brain, and the proposal that was actually sent (the comparison baseline). Founder/test chats (the
config's recipient, excluded phones and owner_brain.always) are never sampled.

Strata (target counts; one moment per conversation; deterministic by --salt; owner and base mixed):
  qr, payment_offer, price_objection, cod, custom_quote, chip, bare_ok_after_quote, dispute, discount_given,
  image_turn, hindi, hinglish, english, paid_control (chats that went on to a verified payment).

Masking before anything is stored: the customer's name (whole and each part of 3+ letters), phone-like digit runs,
emails/UPI ids and 6-digit PIN codes, in every text field (messages, memory, lead, proposal, tasks). WhatsApp ids are
hashed. Other names a customer types are not detectable and stay; the set lives outside git, root-only (0700).

    python3 scripts/mira_gate_build_set.py                       # -> /var/lib/carboncraft-gate/sets/<UTC date>/
    python3 scripts/mira_gate_build_set.py --days 21 --size 120 --out /var/lib/carboncraft-gate/sets/2026-11-23
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path('/var/lib/carboncraft-gate/sets')
PSQL = ['docker', 'exec', '-i', '-e', 'PGOPTIONS=-c default_transaction_read_only=on -c statement_timeout=300000',
        'carboncraft_postgres', 'psql', '-U', 'carboncraft', '-d', 'carboncraft_db', '-v', 'ON_ERROR_STOP=1', '-X', '-q', '-At']
TARGETS = {'qr': 14, 'payment_offer': 10, 'price_objection': 14, 'cod': 10, 'custom_quote': 10, 'chip': 12,
           'bare_ok_after_quote': 12, 'dispute': 10, 'discount_given': 6, 'image_turn': 6, 'hindi': 8, 'hinglish': 8,
           'english': 6, 'paid_control': 10}
OWNER_SHARE = 0.4
UUID = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')

OBJECTION = re.compile(r'\b(?:costly|expensive|mehe?n?ga|mehnga|mahe?n?ga|discount\w*|kam\s+kar\w*|thoda\s+kam|budget|zyada|jyada|'
                       r'final\s+price|best\s+price|last\s+price|any\s+offer|offer\s+(?:hai|milega|do)|less\s+price|reduce)\b', re.I)
COD = re.compile(r'\bcod\b|cash\s+on\s+delivery|delivery\s+(?:pe|par|ke\s+baad)\s+(?:pay|payment|paisa|paise)', re.I)
CUSTOM = re.compile(r'\b(?:custom\w*|own\s+design|my\s+(?:photo|pic|design|name)|photo|pic|logo|apna|apni|mera|meri)\b', re.I)
CHIP = re.compile(r'\b(?:chip|tap|tapnpay|nfc|contactless|swipe)\b', re.I)
DISPUTE = re.compile(r'not\s+received|nahi\s+(?:mila|aaya|aya)|nhi\s+(?:mila|aaya)|fraud|scam|refund|cheat\w*|fake|complain\w*|'
                     r'paisa\s+wapas|paise\s+wapas|money\s+back|where\s+is\s+my\s+order|kab\s+(?:milega|aayega|ayega)|delay\w*|'
                     r'order\s+status|tracking', re.I)
BARE = re.compile(r'(?:(?:ok+|okay|oky|k|kk|hm+|ji|haan|han|ha|yes|yeah|achha|accha|acha|thik|theek|thik hai|theek hai|'
                  r'👍|🙏|👌)[\s.!,]*)+', re.I)
HINGLISH = re.compile(r'\b(?:hai|hain|nahi|nhi|kya|kitna|kitne|chahiye|bhai|karo|kar|mujhe|aap|hoga|milega|kaise|wala|bhi|kab)\b', re.I)
DEVANAGARI = re.compile(r'[ऀ-ॿ]')


def query(sql):
    out = subprocess.run(PSQL, input='begin read only;\n' + sql.strip().rstrip(';') + ';\ncommit;\n',
                         capture_output=True, text=True)
    if out.returncode:
        sys.exit('query failed: ' + out.stderr.strip()[:500])
    text = out.stdout.strip()  # one json_agg value; it may span lines
    return json.loads(text) if text else None


SCOPE = """
with cfg as (select customer_pilot c, qualification_flow_live q from system_settings where id = 1),
excluded as (
  select right(regexp_replace(p, '[^0-9]', '', 'g'), 10) phone
    from cfg, jsonb_array_elements_text(coalesce(q->'excluded_phones', '[]'::jsonb)) p
  union select right(regexp_replace(c->>'recipient', '[^0-9]', '', 'g'), 10) from cfg where c->>'recipient' is not null),
always as (select jsonb_array_elements_text(coalesce(c->'owner_brain'->'always', '[]'::jsonb)) cid from cfg)
"""

POOL = SCOPE + """,
runs as (
  select r.id, r.session_id, r.created_at, r.proposal, r.quote, s.conversation_id, cv.customer_id, m.created_at trig_at
    from customer_pilot_runs r
    join customer_pilot_sessions s on s.id = r.session_id
    join conversations cv on cv.id = s.conversation_id
    join customers cu on cu.id = cv.customer_id
    join messages m on m.id = r.message_id and m.sender_type = 'customer'
   where r.status = 'sent' and r.created_at >= now() - make_interval(days => {days})
     and jsonb_typeof(r.proposal) = 'object' and coalesce(r.proposal->>'reply', '') <> ''
     and r.proposal->>'_source' is null and not (r.proposal ? '_followup_id')
     and s.conversation_id::text not in (select cid from always)
     and right(regexp_replace(coalesce(cu.phone, ''), '[^0-9]', '', 'g'), 10) not in (select phone from excluded))
select coalesce(json_agg(x), '[]') from (
  select r.id, r.conversation_id, r.created_at, coalesce(r.proposal->>'_brain', 'base') brain,
         (r.proposal->>'payment_offer')::boolean payment_offer, r.proposal->'payment_decision'->>'kind' decision,
         r.proposal->'quote' quote,
         left(b.burst, 600) burst, b.images,
         exists (select 1 from customer_pilot_runs p where p.session_id = r.session_id and p.status = 'sent'
                 and p.quote is not null and p.created_at < r.created_at) prior_quote,
         exists (select 1 from payments pay join orders o on o.id = pay.order_id
                 where o.customer_id = r.customer_id and pay.status = 'success' and pay.verified_at > r.created_at) paid_after
    from runs r
    cross join lateral (
      select string_agg(coalesce(mm.content, ''), ' | ' order by mm.created_at) burst,
             count(*) filter (where mm.message_type in ('image', 'document', 'sticker')) images
        from messages mm
       where mm.conversation_id = r.conversation_id and mm.sender_type = 'customer' and mm.created_at <= r.trig_at
         and mm.created_at > coalesce((select max(a.created_at) from messages a where a.conversation_id = r.conversation_id
                                       and a.sender_type <> 'customer' and a.created_at < r.trig_at), '-infinity'::timestamptz)) b
) x
"""

DETAILS = """
with picked(id) as (values {values}),
runs as (
  select r.*, s.conversation_id, s.created_at session_created, cv.customer_id, cu.name customer_name, m.created_at trig_at
    from customer_pilot_runs r join picked on picked.id = r.id
    join customer_pilot_sessions s on s.id = r.session_id
    join conversations cv on cv.id = s.conversation_id
    join customers cu on cu.id = cv.customer_id
    join messages m on m.id = r.message_id)
select coalesce(json_agg(x), '[]') from (
  select r.id, r.session_id, r.conversation_id, r.created_at, r.trig_at, r.session_created, r.customer_name,
         r.proposal, r.quote,
         (select p.proposal->>'memory_summary' from customer_pilot_runs p where p.session_id = r.session_id and p.status = 'sent'
            and p.created_at < r.created_at and coalesce(p.proposal->>'memory_summary', '') <> '' order by p.created_at desc limit 1) memory,
         (select p.proposal->'lead' from customer_pilot_runs p where p.session_id = r.session_id and p.status = 'sent'
            and p.created_at < r.created_at and jsonb_typeof(p.proposal->'lead') = 'object' order by p.created_at desc limit 1) lead,
         (select json_agg(mm order by mm.created_at) from (
            select id, sender_type, message_type, content, created_at, provider_sent_at, read_at, delivered_at, failed_at,
                   reply_to_message_id, reply_to_whatsapp_id, whatsapp_message_id, media_url
              from messages where conversation_id = r.conversation_id and created_at <= r.trig_at
               and created_at >= r.session_created
             order by created_at desc limit 60) mm) messages,
         (select json_build_object('quote', q.quote, 'formal', coalesce((q.proposal->>'payment_offer')::boolean, false),
                                   'quote_message_id', qm.id, 'quote_run_id', q.id, 'discount', (q.quote->'spec'->>'discount'))
            from customer_pilot_runs q
            join customer_pilot_outbound o on o.run_id = q.id and o.status = 'sent' and o.payload->>'type' = 'text'
            join messages qm on qm.whatsapp_message_id = o.provider_id and qm.conversation_id = r.conversation_id
           where q.session_id = r.session_id and q.status = 'sent' and q.quote is not null and q.created_at < r.created_at
           order by q.created_at desc, (qm.content like '%₹%') desc, qm.created_at desc limit 1) checkout,
         (select max((q.quote->'spec'->>'discount')::int) from customer_pilot_runs q
           where q.session_id = r.session_id and q.status = 'sent' and q.quote is not null and q.created_at < r.created_at) prior_discount,
         (select json_build_object('already_invited', true, 'message_id', im.id, 'quote_run_id', i.id,
                                   'quote_spec', i.quote->'spec', 'sent_at', im.created_at)
            from customer_pilot_runs i
            join customer_pilot_outbound o on o.run_id = i.id and o.status = 'sent' and o.payload->>'type' = 'text'
                 and o.payload->>'_payment_offer' = i.id::text
            join messages im on im.whatsapp_message_id = o.provider_id and im.conversation_id = r.conversation_id
           where i.session_id = r.session_id and i.status = 'sent' and i.created_at < r.created_at
           order by im.created_at desc limit 1) invitation,
         exists (select 1 from customer_pilot_runs p where p.session_id = r.session_id and p.status = 'sent'
                 and jsonb_typeof(p.proposal->'payment_decision') = 'object' and p.created_at < r.created_at) request_sent,
         (select json_build_object('status', pay.status, 'verified', pay.verified_at is not null and pay.verified_at < r.created_at,
                                   'purpose', pay.payment_type, 'amount_inr', pay.amount::text, 'order_status', o.status,
                                   'total_inr', o.amount::text)
            from payments pay join orders o on o.id = pay.order_id
           where o.customer_id = r.customer_id and pay.created_at < r.created_at and pay.status in ('success', 'pending')
           order by (pay.verified_at is not null and pay.verified_at < r.created_at) desc, pay.created_at desc limit 1) payment,
         (select json_agg(t order by t.created_at desc) from (
            select kind, title, summary, case when closed_at is not null and closed_at < r.created_at then status else 'open' end status,
                   case when closed_at is not null and closed_at < r.created_at then resolution_note end resolution_note, created_at
              from customer_pilot_tasks where session_id = r.session_id and created_at < r.created_at
             order by created_at desc limit 8) t) tasks,
         (select json_agg(distinct o.payload->>'_resource') from customer_pilot_runs p
            join customer_pilot_outbound o on o.run_id = p.id and o.status = 'sent'
           where p.session_id = r.session_id and p.created_at < r.created_at and o.payload->>'_resource' is not null) resources,
         not exists (select 1 from customer_pilot_runs p where p.session_id = r.session_id and p.status = 'sent'
                     and p.created_at < r.created_at and coalesce(p.proposal->>'_source', '') <> 'onboarding_guide') first_reply,
         (select json_agg(json_build_object('id', l.id, 'source', l.source, 'situation', l.situation, 'lesson', l.lesson,
                                            'stages', l.stages, 'created_at', l.created_at))
            from customer_pilot_lessons l
           where l.reviewed_at <= r.created_at and (l.status = 'live' or (l.status = 'retired' and l.updated_at > r.created_at))) lessons
    from runs r
) x
"""


def categories(row):
    burst = row.get('burst') or ''
    quote = row.get('quote') if isinstance(row.get('quote'), dict) else {}
    cats = set()
    if row.get('decision'):
        cats.add('qr')
    elif row.get('payment_offer'):
        cats.add('payment_offer')
    if OBJECTION.search(burst):
        cats.add('price_objection')
    if COD.search(burst):
        cats.add('cod')
    if quote.get('custom') or (quote and CUSTOM.search(burst)):
        cats.add('custom_quote')
    if CHIP.search(burst) or quote.get('tier') == 'tapnpay':
        cats.add('chip')
    if row.get('prior_quote') and burst and all(BARE.fullmatch(part.strip()) for part in burst.split(' | ') if part.strip()):
        cats.add('bare_ok_after_quote')
    if DISPUTE.search(burst):
        cats.add('dispute')
    if (quote.get('discount') or 0) > 0:
        cats.add('discount_given')
    if row.get('images'):
        cats.add('image_turn')
    cats.add('hindi' if DEVANAGARI.search(burst) else 'hinglish' if HINGLISH.search(burst) else 'english')
    if row.get('paid_after'):
        cats.add('paid_control')
    return sorted(cats)


def select_moments(pool, size, salt):
    """Stratified, deterministic: rarest strata first, one moment per conversation, owner and base mixed."""
    for row in pool:
        row['categories'] = categories(row)
        row['rank'] = hashlib.sha256(f"{salt}:{row['id']}".encode()).hexdigest()
    available = Counter(c for row in pool for c in row['categories'])
    chosen, conversations = [], set()
    for stratum in sorted(TARGETS, key=lambda s: available.get(s, 0)):
        have = sum(stratum in row['categories'] for row in chosen)
        want = TARGETS[stratum] - have
        if want <= 0:
            continue
        options = sorted((r for r in pool if stratum in r['categories'] and r['conversation_id'] not in conversations),
                         key=lambda r: r['rank'])
        owners = [r for r in options if r['brain'] == 'owner']
        bases = [r for r in options if r['brain'] != 'owner']
        take = owners[:round(want * OWNER_SHARE)]
        take += bases[:want - len(take)]
        take += [r for r in owners if r not in take][:want - len(take)]
        for row in take:
            if len(chosen) >= size or row['conversation_id'] in conversations:
                continue
            row['label'] = stratum
            chosen.append(row)
            conversations.add(row['conversation_id'])
    # Top up to `size` from chats not yet sampled: money moments first, then the rest, both brains in rank order.
    money = {'qr', 'payment_offer', 'price_objection', 'discount_given', 'bare_ok_after_quote', 'cod', 'chip', 'custom_quote'}
    rest = sorted((r for r in pool if r['conversation_id'] not in conversations),
                  key=lambda r: (not (money & set(r['categories'])), r['rank']))
    for row in rest:
        if len(chosen) >= size:
            break
        if row['conversation_id'] in conversations:
            continue
        row['label'] = 'general'
        chosen.append(row)
        conversations.add(row['conversation_id'])
    return chosen, available


class Masker:
    def __init__(self, name):
        parts = [p for p in re.split(r'[\s.,_-]+', name or '') if len(p) >= 3 and p.isalpha()]
        pieces = sorted({name.strip()} | set(parts) if name and len(name.strip()) >= 3 else set(parts), key=len, reverse=True)
        self.names = re.compile(r'(?<!\w)(?:' + '|'.join(re.escape(p) for p in pieces) + r')(?!\w)', re.I) if pieces else None

    ID_OR_TIME = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|\d{4}-\d\d-\d\dT[\d:.]+(?:[+-]\d\d:\d\d|Z)?')

    def text(self, value):
        if not isinstance(value, str) or self.ID_OR_TIME.fullmatch(value):
            return value  # record ids and timestamps are not personal data, and masking them breaks the replay
        value = re.sub(r'[\w.+-]+@[\w.-]+', '[email]', value)
        value = re.sub(r'(?<![\d.:-])\+?\d(?:[\s-]?\d){9,12}(?![\d-])', '[phone]', value)
        value = re.sub(r'(?<![\d.:-])\d{7,}(?![\d-])', '[number]', value)
        value = re.sub(r'(?<![\d.:-])[1-9]\d{5}(?![\d-])', '[pin]', value)
        return self.names.sub('[name]', value) if self.names else value

    def deep(self, value, key=''):
        if isinstance(value, str):
            return value if key == 'id' or key.endswith(('_id', '_at')) else self.text(value)
        if isinstance(value, list):
            return [self.deep(v, key) for v in value]
        if isinstance(value, dict):
            return {k: self.deep(v, k) for k, v in value.items()}
        return value


def wamid(value):
    return 'wamid.' + hashlib.sha256(value.encode()).hexdigest()[:24] if value else None


def moment_from(row, pick, index):
    mask = Masker(row.get('customer_name'))
    messages = []
    for m in row.get('messages') or []:
        messages.append({**{k: m.get(k) for k in ('id', 'sender_type', 'message_type', 'created_at', 'provider_sent_at', 'read_at',
                                                 'delivered_at', 'failed_at', 'reply_to_message_id')},
                         'content': mask.text(m.get('content') or ''), 'whatsapp_message_id': wamid(m.get('whatsapp_message_id')),
                         'reply_to_whatsapp_id': wamid(m.get('reply_to_whatsapp_id')),
                         'media_url': m['media_url'] if str(m.get('media_url') or '').startswith('local:') else None})
    window = {m['id'] for m in messages[-24:]}
    checkout = row.get('checkout') or {}
    quote = (checkout.get('quote') or {}).get('spec') if checkout else None
    payment = row.get('payment')
    texts = [m['content'] for m in messages if m['sender_type'] == 'customer']
    proposal = mask.deep(row.get('proposal') or {})
    brain = proposal.get('_brain') or 'base'
    facts = {
        'first_reply': bool(row.get('first_reply')),
        'last_quote': (row.get('checkout') or {}).get('quote'),
        # Only a quote whose message is still inside the base window: the gate's checkout replay needs its text.
        'checkout': {'spec': quote, 'quote_message_id': checkout.get('quote_message_id'), 'quote_run_id': checkout.get('quote_run_id'),
                     'formal': bool(checkout.get('formal'))}
                    if quote and checkout.get('quote_message_id') in window else None,
        'invitation': row.get('invitation') or {'already_invited': False},
        'payment_request_delivery': {'state': 'sent', 'request_sent': True, 'delivery_confirmed': True} if row.get('request_sent')
                                    else {'state': 'not_created', 'request_sent': False, 'delivery_confirmed': False},
        'verified_payment_state': ({**payment, 'new_request_allowed': False, 'order_number': '[order]',
                                    'verification': 'team_confirms_receipt', 'mechanism': 'direct_upi_qr'} if payment else None),
        'staff_tasks': mask.deep(row.get('tasks') or []),
        'resources_sent': sorted(r for r in (row.get('resources') or []) if r),
        'design_previews': [],
        'prior_discount': int(row.get('prior_discount') or 0),
        'explicit_consent': bool(re.search(r'\b(?:qr|scanner|upi|gpay|phonepe|paytm)\b|pay\s+(?:kar|karna|karta|karti|now)|'
                                           r'payment\s+(?:kar|karna|details|link)|send\s+(?:the\s+)?(?:qr|payment|details)|'
                                           r'kaise\s+pay|how\s+(?:to|do\s+i|can\s+i)\s+pay|account\s+(?:number|details)',
                                           ' '.join(texts[:-1]), re.I)),
    }
    return {'id': f'm{index:03d}', 'label': pick['label'], 'categories': pick['categories'], 'brain': brain,
            'at': row['created_at'], 'source_run': hashlib.sha256(row['id'].encode()).hexdigest()[:12],
            'policy': {'lessons_version': proposal.get('_lessons_version'), 'effort': proposal.get('_effort'),
                       'discount_first_objection': 'forbid'},
            'session': {'id': row['session_id'], 'conversation_id': row['conversation_id'], 'created_at': row['session_created'],
                        'summary': mask.text(row.get('memory') or ''), 'lead': mask.deep(row.get('lead'))},
            'messages': messages, 'facts': facts,
            'lessons': {'live': [{**l, 'id': str(l['id'])} for l in row.get('lessons') or []]},
            'live': {'proposal': {k: v for k, v in proposal.items() if not k.startswith('_') or k in ('_brain', '_effort')},
                     'rendered_reply': proposal.get('rendered_reply'), 'quote': row.get('quote')}}


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--days', type=int, default=14)
    parser.add_argument('--size', type=int, default=120)
    parser.add_argument('--salt', default='gate-1')
    parser.add_argument('--out', default=str(ROOT_DIR / datetime.now(timezone.utc).strftime('%Y-%m-%d')))
    args = parser.parse_args()
    if not 1 <= args.days <= 60 or not 10 <= args.size <= 300:
        sys.exit('--days 1..60, --size 10..300')
    pool = query(POOL.format(days=int(args.days))) or []
    chosen, available = select_moments(pool, args.size, args.salt)
    ids = [r['id'] for r in chosen]
    assert all(UUID.match(i) for i in ids)
    details = {}
    for start in range(0, len(ids), 40):
        batch = ids[start:start + 40]
        for row in query(DETAILS.format(values=', '.join(f"('{i}'::uuid)" for i in batch))) or []:
            details[row['id']] = row
    moments = [moment_from(details[p['id']], p, n) for n, p in enumerate(chosen, 1) if p['id'] in details]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for folder in (out, *([ROOT_DIR.parent] if ROOT_DIR in out.parents else [])):
        os.chmod(folder, 0o700)  # masked, but still customer conversations: root only
    with open(out / 'moments.jsonl', 'w', encoding='utf-8') as handle:
        for moment in moments:
            handle.write(json.dumps(moment, ensure_ascii=False, default=str) + '\n')
    composition = {
        'built_at': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'days': args.days, 'salt': args.salt,
        'pool_runs': len(pool), 'pool_by_category': dict(sorted(available.items())), 'moments': len(moments),
        'targets': TARGETS, 'by_label': dict(sorted(Counter(m['label'] for m in moments).items())),
        'by_category': dict(sorted(Counter(c for m in moments for c in m['categories']).items())),
        'by_brain': dict(sorted(Counter(m['brain'] for m in moments).items())),
        'with_pictures': sum(any(x.get('media_url') for x in m['messages']) for m in moments),
        'with_open_quote': sum(bool(m['facts']['checkout']) for m in moments),
        'with_live_lessons': sum(bool(m['lessons']['live']) for m in moments),
        'messages': sum(len(m['messages']) for m in moments),
        'bytes': (out / 'moments.jsonl').stat().st_size,
        'masking': 'customer name parts, phone-like digit runs, 7+ digit numbers, emails/UPI ids, 6-digit PIN codes; WhatsApp ids hashed',
    }
    (out / 'composition.json').write_text(json.dumps(composition, indent=1, ensure_ascii=False), encoding='utf-8')
    print(json.dumps(composition, ensure_ascii=False))


if __name__ == '__main__':
    main()
