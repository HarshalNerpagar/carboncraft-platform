"""The extraction step (root): yesterday's lost-with-intent chats plus paid controls, masked, from production.

Database: SELECT only, inside BEGIN READ ONLY, with default_transaction_read_only=on and a statement timeout,
through `docker exec carboncraft_postgres psql` (the same path as ops/sentinels). Stdlib only.

Definitions (IST calendar day D, window [D 00:00, D+1 00:00) IST, payments checked up to the extraction time):
- intent events in the window: a sent Mira quote; a sent payment QR (outbound _qr_attempt/_direct_qr/_qr_text);
  "design chosen" = a sent Mira turn whose own lead assessment says intent=buying with at least one design shown.
- lost: the chat had an intent event in the window and the customer has no verified INR 100+ payment
  (success, verified_at set, not a refund, not a receipt probe) at or after the window start.
- paid control: a chat with a Mira session whose customer's verified payment landed in the window.
Founder/test numbers (customer_pilot recipient and excluded_phones) are left out, as in the weekly review.
"""
import json
import re
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from mask import mask, mask_tree

IST = timezone(timedelta(hours=5, minutes=30))
_UUID = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')
MAX_MESSAGES = 90          # per chat, after trimming: first 20 + last 70 of the window
MESSAGE_CHARS = 700
LOOKBACK_HOURS = 36        # transcript starts this long before the window (chats span days)


class Db:
    """Read-only psql in the postgres container. rows(sql) -> list of dicts."""

    def __init__(self, container='carboncraft_postgres', user='carboncraft', dbname='carboncraft_db', timeout_s=60):
        self.container, self.user, self.dbname, self.timeout_s = container, user, dbname, timeout_s

    def rows(self, sql):
        body = (f"begin read only;\nset local statement_timeout = '{self.timeout_s}s';\n"
                f"select coalesce(json_agg(_row), '[]'::json) from ({sql}) _row;\nrollback;\n")
        out = subprocess.run(['docker', 'exec', '-i', '-e',
                              f'PGOPTIONS=-c default_transaction_read_only=on -c statement_timeout={self.timeout_s * 1000}',
                              self.container, 'psql', '-U', self.user, '-d', self.dbname, '-v', 'ON_ERROR_STOP=1', '-qAt'],
                             input=body, capture_output=True, text=True, timeout=self.timeout_s + 15)
        if out.returncode:
            raise RuntimeError('query failed: ' + out.stderr.strip()[:300])
        start = out.stdout.find('[')
        if start < 0:
            raise RuntimeError('query returned no json')
        return json.loads(out.stdout[start:])


def window(day):
    start = datetime(day.year, day.month, day.day, tzinfo=IST)
    end = start + timedelta(days=1)
    return start, end


def ts(dt):
    return dt.astimezone(timezone.utc).strftime("'%Y-%m-%d %H:%M:%S+00'")


def uuids(ids):
    ids = [i for i in ids if _UUID.match(str(i))]
    return "array[" + ','.join(f"'{i}'" for i in ids) + "]::uuid[]" if ids else "array[]::uuid[]"


PRELUDE = r"""
with cfg as (select customer_pilot c from system_settings where id = 1),
excl as (
  select right(regexp_replace(x, '\D', '', 'g'), 10) p from (
    select c->>'recipient' x from cfg
    union all select jsonb_array_elements_text(coalesce(c->'excluded_phones', '[]'::jsonb)) from cfg) s
  where x is not null),
pay as materialized (
  select p.id, p.order_id, o.customer_id, p.verified_at, coalesce(p.verified_amount, p.amount) amt
  from payments p join orders o on o.id = p.order_id
  where p.status::text = 'success' and p.amount >= 100 and p.verified_at is not null
    and p.payment_type::text <> 'refund' and (p.gateway_response->'pilot'->>'receipt_probe') is distinct from 'true')
"""


def lost_sql(a, b):
    return PRELUDE + f""",
ev as (
  select s.conversation_id cid, 'quote' kind, r.created_at at, (r.quote->>'total_paise')::bigint paise
  from customer_pilot_runs r join customer_pilot_sessions s on s.id = r.session_id
  where r.status = 'sent' and r.quote is not null and r.created_at >= {a} and r.created_at < {b}
  union all
  select s.conversation_id, 'qr', o.created_at, null
  from customer_pilot_outbound o join customer_pilot_runs r on r.id = o.run_id join customer_pilot_sessions s on s.id = r.session_id
  where o.status = 'sent' and (o.payload ? '_qr_attempt' or o.payload ? '_direct_qr' or o.payload ? '_qr_text')
    and o.created_at >= {a} and o.created_at < {b}
  union all
  select s.conversation_id, 'design', r.created_at, null
  from customer_pilot_runs r join customer_pilot_sessions s on s.id = r.session_id
  where r.status = 'sent' and r.created_at >= {a} and r.created_at < {b} and jsonb_typeof(r.proposal) = 'object'
    and r.proposal->'lead'->>'intent' = 'buying' and jsonb_typeof(r.proposal->'design_ids') = 'array'
    and jsonb_array_length(r.proposal->'design_ids') > 0),
c as (
  select ev.cid, cu.id customer_id, min(ev.at) first_at,
    bool_or(kind = 'quote') quote_sent, bool_or(kind = 'qr') qr_sent, bool_or(kind = 'design') design_chosen,
    (array_agg(paise order by at desc) filter (where paise is not null))[1] last_quote_paise
  from ev join conversations cv on cv.id = ev.cid join customers cu on cu.id = cv.customer_id
  where cv.channel::text = 'whatsapp' and right(regexp_replace(coalesce(cu.phone, ''), '\\D', '', 'g'), 10) not in (select p from excl)
  group by ev.cid, cu.id)
select c.*, exists (select 1 from pay p where p.customer_id = c.customer_id and p.verified_at >= {a}) paid
from c order by c.qr_sent desc, c.quote_sent desc, c.last_quote_paise desc nulls last, c.first_at"""


def controls_sql(a, b):
    return PRELUDE + f"""
select distinct on (cv.id) cv.id cid, cv.customer_id, p.verified_at first_at, p.amt
from pay p join conversations cv on cv.customer_id = p.customer_id and cv.channel::text = 'whatsapp'
  join customers cu on cu.id = cv.customer_id
where p.verified_at >= {a} and p.verified_at < {b}
  and exists (select 1 from customer_pilot_sessions s where s.conversation_id = cv.id)
  and right(regexp_replace(coalesce(cu.phone, ''), '\\D', '', 'g'), 10) not in (select p from excl)
order by cv.id, p.verified_at"""


def meta_sql(cids):
    return f"""
select cv.id cid, cu.name customer_name, cu.source::text source, coalesce(cv.first_ad_slug, cu.first_ad_slug) ad_slug,
  cv.started_at,
  (select case when bool_or(r.proposal->>'_brain' = 'owner') then 'owner' else 'base' end
     from customer_pilot_sessions s join customer_pilot_runs r on r.session_id = s.id where s.conversation_id = cv.id) brain,
  (select jsonb_build_object('intent', s.lead->>'intent', 'heat', s.lead->>'heat', 'owner', s.owner)
     from customer_pilot_sessions s where s.conversation_id = cv.id order by s.updated_at desc limit 1) lead,
  (select array_agg(distinct x) from (select o.name_on_card x from orders o where o.customer_id = cu.id
     union all select o.shipping_name from orders o where o.customer_id = cu.id) n where x is not null) other_names
from conversations cv join customers cu on cu.id = cv.customer_id where cv.id = any({uuids(cids)})"""


def quotes_sql(cids, a):
    return f"""
select s.conversation_id cid, r.created_at at, r.quote->>'total_paise' total_paise, r.quote->>'pay_now_paise' pay_now_paise,
  r.quote->>'discount_paise' discount_paise, r.quote->'spec'->>'tier' tier, r.quote->'spec'->>'custom' custom,
  r.quote->'spec'->>'service' service, r.quote->'spec'->>'payment_plan' payment_plan, r.quote->>'quantity' quantity
from customer_pilot_runs r join customer_pilot_sessions s on s.id = r.session_id
where s.conversation_id = any({uuids(cids)}) and r.status = 'sent' and r.quote is not null
  and r.created_at >= {a}::timestamptz - interval '{LOOKBACK_HOURS} hours'
order by r.created_at"""


def qr_sql(cids, a):
    return f"""
select s.conversation_id cid, o.created_at at,
  case when o.payload ? '_direct_qr' then 'direct_qr' when o.payload ? '_qr_attempt' then 'qr' else 'qr_text' end kind
from customer_pilot_outbound o join customer_pilot_runs r on r.id = o.run_id join customer_pilot_sessions s on s.id = r.session_id
where s.conversation_id = any({uuids(cids)}) and o.status = 'sent'
  and (o.payload ? '_qr_attempt' or o.payload ? '_direct_qr' or o.payload ? '_qr_text')
  and o.created_at >= {a}::timestamptz - interval '{LOOKBACK_HOURS} hours'
order by o.created_at"""


def payments_sql(customer_ids, a):
    return f"""
select o.customer_id, p.created_at, p.verified_at, p.status::text status, p.payment_type::text payment_type,
  coalesce(p.verified_amount, p.amount) amount
from payments p join orders o on o.id = p.order_id
where o.customer_id = any({uuids(customer_ids)}) and p.created_at >= {a}::timestamptz - interval '30 days'
order by p.created_at"""


def messages_sql(cids, a):
    return f"""
select conversation_id cid, created_at, sender_type::text who, message_type::text kind, left(content, 1200) content from (
  select m.*, row_number() over (partition by m.conversation_id order by m.created_at desc) rn
  from messages m where m.conversation_id = any({uuids(cids)})
    and m.created_at >= {a}::timestamptz - interval '{LOOKBACK_HOURS} hours') x
where rn <= 400 order by conversation_id, created_at"""


STAFF_SQL = "select distinct name from agents where name is not null"
PAYEES_SQL = """select distinct x name from (select recipient_name x from upi_profiles
  union all select gateway_response->'direct_qr'->>'recipient' from payments where created_at > now() - interval '90 days') s
where x is not null"""
LESSONS_SQL = """select left(id::text, 8) id, status, source, situation, lesson from customer_pilot_lessons
where status in ('live', 'candidate') order by created_at"""


def static_lessons(repo):
    try:
        data = json.loads((Path(repo) / 'backend/app/services/customer_pilot_learning.json').read_text())
    except (OSError, ValueError):
        return []
    return [{'id': r.get('id'), 'status': 'built_in', 'lesson': r.get('lesson', '')}
            for r in data.get('lessons', []) if r.get('status') == 'approved' and r.get('lesson')]


def ist(value):
    """ISO timestamp -> '22 Nov 14:05' IST."""
    if not value:
        return None
    return parse_ts(value).astimezone(IST).strftime('%d %b %H:%M')


def parse_ts(value):
    """Postgres JSON timestamps (any fraction length, 'Z' or +hh[:mm]) -> aware datetime (Python 3.10 safe)."""
    text = str(value).replace('Z', '+00:00').replace(' ', 'T', 1)
    m = re.match(r'^(.*?T\d{2}:\d{2}:\d{2})(?:\.(\d+))?([+-]\d{2})(?::?(\d{2}))?$', text)
    if not m:
        return datetime.fromisoformat(text)
    frac = (m.group(2) or '0').ljust(6, '0')[:6]
    return datetime.fromisoformat(f"{m.group(1)}.{frac}{m.group(3)}:{m.group(4) or '00'}")


def rupees(paise):
    try:
        return round(int(paise) / 100)
    except (TypeError, ValueError):
        return None


WHO = {'customer': 'customer', 'ai': 'mira', 'agent': 'staff'}


def render_message(m, names, staff, payees=()):
    kind = m.get('kind') or 'text'
    text = ' '.join(str(m.get('content') or '').split())
    if kind == 'text':
        body = text
    elif kind == 'audio':
        body = '[voice note]'
    else:
        caption = '' if re.match(r'^(https?://|/|\S+\.(jpe?g|png|webp|mp4|pdf|ogg)$)', text, re.I) else text
        body = f'[{kind}]' + (f' {caption}' if caption else '')
    body = mask(body, names, staff, payees)
    if len(body) > MESSAGE_CHARS:
        body = body[:MESSAGE_CHARS] + ' [...]'
    return {'t': ist(m['created_at']), 'who': WHO.get(m.get('who'), 'system'), 'text': body}


def trim(messages):
    if len(messages) <= MAX_MESSAGES:
        return messages
    head, tail = messages[:20], messages[-(MAX_MESSAGES - 20):]
    return head + [{'t': None, 'who': 'system', 'text': f'[{len(messages) - MAX_MESSAGES} messages omitted]'}] + tail


def group(rows, key='cid'):
    out = {}
    for r in rows:
        out.setdefault(r[key], []).append(r)
    return out


def extract(db, day, *, limit=30, controls=5, repo='/opt/carboncraft', now=None):
    """-> (bundle, private_map, stats). The bundle is masked; the map (alias -> ids) stays root-only."""
    a_dt, b_dt = window(day)
    a, b = ts(a_dt), ts(b_dt)
    now = now or datetime.now(IST)
    found = db.rows(lost_sql(a, b))
    lost = [r for r in found if not r['paid']]
    picked = lost[:limit]
    ctl = sorted(db.rows(controls_sql(a, b)), key=lambda r: r['first_at'], reverse=True)[:controls]
    rows = [dict(r, outcome='lost') for r in picked] + [dict(r, outcome='paid_control') for r in ctl]
    stats = {'intent_chats': len(found), 'paid_intent_chats': len(found) - len(lost), 'lost_found': len(lost),
             'lost_picked': len(picked), 'controls_picked': len(ctl)}
    lessons = [dict(r, status=r['status']) for r in db.rows(LESSONS_SQL)] + static_lessons(repo)
    bundle = {'date': day.isoformat(), 'window_ist': [a_dt.isoformat(), b_dt.isoformat()], 'cutoff': now.isoformat(),
              'chats': [], 'existing_lessons': []}
    if not rows:
        bundle['existing_lessons'] = mask_tree(lessons)
        return bundle, {}, stats
    cids = [r['cid'] for r in rows]
    customers = list({r['customer_id'] for r in rows})
    meta = {r['cid']: r for r in db.rows(meta_sql(cids))}
    quotes = group(db.rows(quotes_sql(cids, a)))
    qrs = group(db.rows(qr_sql(cids, a)))
    pays = group(db.rows(payments_sql(customers, a)), 'customer_id')
    msgs = group(db.rows(messages_sql(cids, a)))
    staff = [r['name'] for r in db.rows(STAFF_SQL)]
    payees = [r['name'] for r in db.rows(PAYEES_SQL)]
    private = {}
    for i, r in enumerate(rows, 1):
        alias = f'c{i:02d}'
        m = meta.get(r['cid'], {})
        names = [m.get('customer_name')] + list(m.get('other_names') or [])
        private[alias] = {'conversation_id': r['cid'], 'customer_id': r['customer_id'], 'outcome': r['outcome']}
        source = m.get('source') or 'unknown'
        if m.get('ad_slug'):
            source += ' ad:' + mask(m['ad_slug'], names, staff, payees)
        lead = m.get('lead') or {}
        bundle['chats'].append({
            'alias': alias, 'outcome': r['outcome'], 'brain': m.get('brain') or 'base', 'lead_source': source,
            'chat_started': ist(m.get('started_at')),
            'events_in_window': {k: bool(r.get(k)) for k in ('quote_sent', 'qr_sent', 'design_chosen')},
            'lead_assessment': {'intent': lead.get('intent'), 'heat': lead.get('heat')},
            'session_owner': lead.get('owner'),
            'quotes': [{'at': ist(q['at']), 'total_rupees': rupees(q['total_paise']), 'pay_now_rupees': rupees(q['pay_now_paise']),
                        'discount_rupees': rupees(q['discount_paise']), 'tier': q['tier'], 'custom': q['custom'] == 'true',
                        'service': q['service'], 'payment_plan': q['payment_plan'], 'quantity': q['quantity']}
                       for q in quotes.get(r['cid'], [])],
            'qr_sends': [{'at': ist(q['at']), 'kind': q['kind']} for q in qrs.get(r['cid'], [])],
            'payments_last_30d': [{'created': ist(p['created_at']), 'verified': ist(p['verified_at']), 'status': p['status'],
                                   'type': p['payment_type'], 'amount_rupees': round(float(p['amount'] or 0))}
                                  for p in pays.get(r['customer_id'], [])],
            'last_quote_rupees': rupees(r.get('last_quote_paise')) if r['outcome'] == 'lost' else None,
            'paid_rupees': round(float(r['amt'])) if r['outcome'] == 'paid_control' and r.get('amt') is not None else None,
            'transcript': trim([render_message(x, names, staff, payees) for x in msgs.get(r['cid'], [])]),
        })
    bundle['existing_lessons'] = mask_tree(lessons, (), staff, payees)
    return bundle, private, stats
