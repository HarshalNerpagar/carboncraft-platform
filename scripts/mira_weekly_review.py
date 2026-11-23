#!/usr/bin/env python3
"""Mira weekly scorecard: read-only, markdown out, split by brain (base vs owner).

    # from the host (default): read-only psql in the postgres container
    python3 scripts/mira_weekly_review.py --from 2026-10-25 --to 2026-11-01 > review.md
    # inside the backend container (read-only asyncpg transaction, DATABASE_URL from its env)
    docker exec -i carboncraft_backend python - --via asyncpg --from 2026-10-25 --to 2026-11-01 < scripts/mira_weekly_review.py

--from and --to are IST calendar dates and both days are included. Every query runs in a
READ ONLY transaction; the script has no write path. It prints counts, rates and token
totals only: no customer names, phones or message text leave the database.

Brain: a session's brain is 'owner' if any of its runs carries proposal->>'_brain' = 'owner',
otherwise 'base' (every session before the owner brain existed). Conversations without a Mira
session are shown as 'no session'. The founder's own number and configured excluded numbers
are left out.
"""
import argparse
import asyncio
import json
import os
import statistics
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))
BRAINS = ('base', 'owner')

# Phrases that hand a decision to "the team" instead of answering. Narrow on purpose: a plain
# "our team will do the chip transfer" is product description, not a deferral.
TEAM_CHECK = (r"(team (will |se |ko )?(check|confirm|verify|review|batayegi|bata dengi|revert)"
              r"|check (with|karke|kar ke) (the |our |hamari )?(team|senior)|(pass|forward)(ed)? (this |it |your request )?(on )?to (the |our )?team"
              r"|team .{0,24}(will|karegi|karenge|karegi) (check|confirm|verify|review|get back|reply)"
              r"|senior team|confirm kar ke bata|confirm karke bata)")
CLOSING_ACK = r"^\W*((ok|okay|oky|okk+|ji|yes|ha|haan|han|thanks|thank you|thankyou|shukriya|dhanyawad|theek hai|thik hai|sir|maam|madam)\W*)+$"


class PsqlDb:
    """Host mode: psql inside the postgres container, read-only by session setting."""

    def rows(self, sql):
        wrapped = f"select coalesce(json_agg(t), '[]'::json) from ({sql}) t"
        limit = int(os.environ.get('MIRA_REVIEW_TIMEOUT_MS', '120000'))
        out = subprocess.run(['docker', 'exec', '-i', '-e', f'PGOPTIONS=-c default_transaction_read_only=on -c statement_timeout={limit}',
                              'carboncraft_postgres', 'psql', '-U', 'carboncraft', '-d', 'carboncraft_db', '-v', 'ON_ERROR_STOP=1', '-At'],
                             input=wrapped, capture_output=True, text=True)
        if out.returncode:
            raise SystemExit('query failed: ' + out.stderr.strip()[:400])
        return json.loads(out.stdout.strip() or '[]')


class AsyncpgDb:
    """Container mode: asyncpg with DATABASE_URL from the environment, READ ONLY transaction per query."""

    def rows(self, sql):
        import asyncpg
        url = os.environ['DATABASE_URL'].replace('postgresql+asyncpg://', 'postgresql://')

        async def run():
            conn = await asyncpg.connect(url, timeout=20)
            try:
                async with conn.transaction(readonly=True):
                    await conn.execute("set local statement_timeout = '120s'")
                    value = await conn.fetchval(f"select coalesce(json_agg(t), '[]'::json) from ({sql}) t")
                    return json.loads(value) if isinstance(value, str) else value
            finally:
                await conn.close()
        return asyncio.run(run())


def prelude(a, b):
    """Shared CTEs. a, b are UTC timestamp literals: window start (inclusive) and end (exclusive)."""
    return f"""
with cfg as (select customer_pilot c from system_settings where id = 1),
excl as (
  select right(regexp_replace(x, '\\D', '', 'g'), 10) p from (
    select c->>'recipient' x from cfg
    union all select jsonb_array_elements_text(coalesce(c->'excluded_phones', '[]'::jsonb)) from cfg) s
  where x is not null),
sess as materialized (
  select s.conversation_id cid, (array_agg(s.id order by s.created_at))[1] sid,
         case when bool_or(r.proposal->>'_brain' = 'owner') then 'owner' else 'base' end brain
  from customer_pilot_sessions s left join customer_pilot_runs r on r.session_id = s.id
  group by s.conversation_id),
convs as materialized (
  select c.id cid, c.customer_id, coalesce(se.brain, 'no session') brain, se.sid
  from conversations c join customers cu on cu.id = c.customer_id left join sess se on se.cid = c.id
  where c.channel::text = 'whatsapp' and right(regexp_replace(coalesce(cu.phone, ''), '\\D', '', 'g'), 10) not in (select p from excl)),
pay as materialized (
  select p.id, p.order_id, o.customer_id, p.verified_at, coalesce(p.verified_amount, p.amount) amt
  from payments p join orders o on o.id = p.order_id
  where p.status::text = 'success' and p.amount >= 100 and p.verified_at is not null
    and p.payment_type::text <> 'refund' and (p.gateway_response->'pilot'->>'receipt_probe') is distinct from 'true')
"""


def sections(db, start_ist, end_ist, note_lines):
    a = start_ist.astimezone(timezone.utc).strftime("'%Y-%m-%d %H:%M:%S+00'")
    b = end_ist.astimezone(timezone.utc).strftime("'%Y-%m-%d %H:%M:%S+00'")
    pre = prelude(a, b)
    out = []
    # 1. Funnel for leads whose first message ever arrived in the window
    funnel = db.rows(pre + f""",
leads as (
  select cv.cid, cv.customer_id, cv.brain, cv.sid, c.started_at first_cust,
    exists (select 1 from messages m where m.conversation_id = cv.cid and m.sender_type::text = 'customer' and m.message_type::text = 'text'
      and array_length(regexp_split_to_array(btrim(m.content), '\\s+'), 1) >= 4) real_conv
  from convs cv join conversations c on c.id = cv.cid
  where c.started_at >= {a} and c.started_at < {b}),
q as (select l.cid,
    exists (select 1 from customer_pilot_runs r where r.session_id = l.sid and r.quote is not null and r.status = 'sent') quote_sent,
    exists (select 1 from customer_pilot_runs r join customer_pilot_outbound o on o.run_id = r.id
       where r.session_id = l.sid and o.status = 'sent' and (o.payload ? '_qr_attempt' or o.payload ? '_direct_qr' or o.payload ? '_qr_text')) qr_sent
  from leads l),
paid as (select l.cid, count(distinct p.order_id) orders, coalesce(sum(p.amt), 0) rev
  from leads l join pay p on p.customer_id = l.customer_id and p.verified_at >= l.first_cust group by l.cid)
select l.brain, count(*) leads, count(*) filter (where l.real_conv) real_convs,
  count(*) filter (where q.quote_sent) quote_sent, count(*) filter (where q.qr_sent) qr_sent,
  coalesce(sum(paid.orders), 0) paid_orders, count(*) filter (where paid.orders > 0) paying_leads, coalesce(sum(paid.rev), 0) revenue
from leads l join q on q.cid = l.cid left join paid on paid.cid = l.cid group by l.brain""")
    f = {r['brain']: r for r in funnel}
    cols = list(BRAINS) + (['no session'] if 'no session' in f else [])
    def g(brain, key):
        return float((f.get(brain) or {}).get(key) or 0)
    def per(num, den):
        return f'{100 * num / den:.1f}' if den else 'n/a'
    rows = []
    for label, key in (('Leads (conversation started in window)', 'leads'), ('Real conversations (a customer message of 4+ words)', 'real_convs'),
                       ('Quote sent', 'quote_sent'), ('QR sent', 'qr_sent'), ('Verified paid orders (success payment of INR 100+)', 'paid_orders'),
                       ('Leads that paid', 'paying_leads'), ('Revenue, INR verified cash', 'revenue')):
        rows.append([label] + [f'{g(c, key):,.0f}' for c in cols])
    for label, key in (('Real conversations', 'real_convs'), ('Quote sent', 'quote_sent'), ('QR sent', 'qr_sent'), ('Paid orders', 'paid_orders'), ('Revenue INR', 'revenue')):
        rows.append([f'{label} per 100 leads'] + [per(g(c, key), g(c, 'leads')) for c in cols])
    for label, key in (('Quote sent', 'quote_sent'), ('QR sent', 'qr_sent'), ('Paid orders', 'paid_orders'), ('Revenue INR', 'revenue')):
        rows.append([f'{label} per 100 real conversations'] + [per(g(c, key), g(c, 'real_convs')) for c in cols])
    out.append(('1. Funnel: leads whose conversation started in the window (outcomes counted up to now)', table(['metric'] + cols, rows),
                'Leads that arrived late in the window have had little time to pay. Payments are any verified success of INR 100+ by the same customer after the conversation started, on any channel (chat, website, dashboard).'))

    # 2. Responsiveness
    resp = db.rows(pre + f""",
turns as (
  select r.id, r.status, cv.brain, m.created_at msg_at, cv.cid
  from customer_pilot_runs r join messages m on m.id = r.message_id join convs cv on cv.sid = r.session_id
  where m.created_at >= {a} and m.created_at < {b} and r.proposal->>'_source' is null and r.proposal->>'_followup_id' is null
    and not (r.status = 'cancelled' and r.error = 'newer_inbound')),
t2 as (select t.*, (select min(x.created_at) from messages x where x.conversation_id = t.cid and x.sender_type::text in ('ai', 'agent') and x.created_at > t.msg_at) first_reply from turns t)
select brain, count(*) turns, count(*) filter (where status = 'no_reply') silent,
  count(*) filter (where status <> 'no_reply' and first_reply <= msg_at + interval '1 hour') answered_1h,
  count(*) filter (where status <> 'no_reply') expected_answers,
  percentile_cont(0.5) within group (order by extract(epoch from first_reply - msg_at)) filter (where first_reply is not null and status <> 'no_reply') median_secs
from t2 group by brain""")
    first = db.rows(pre + f""",
leads as (select cv.cid, cv.brain, cv.sid, c.started_at first_cust from convs cv join conversations c on c.id = cv.cid
  where c.started_at >= {a} and c.started_at < {b}),
fr as (select l.brain, l.cid,
  (select min(x.created_at) from messages x where x.conversation_id = l.cid and x.sender_type::text in ('ai', 'agent') and x.created_at > l.first_cust) any_out,
  (select min(o.created_at) from customer_pilot_runs r join customer_pilot_outbound o on o.run_id = r.id where r.session_id = l.sid and o.status = 'sent'
     and r.proposal->>'_source' is null and o.created_at > l.first_cust) answer, l.first_cust from leads l)
select brain, count(*) leads,
 percentile_cont(0.5) within group (order by extract(epoch from any_out - first_cust)) filter (where any_out is not null) median_any_secs,
 percentile_cont(0.5) within group (order by extract(epoch from answer - first_cust)) filter (where answer is not null) median_answer_secs,
 count(*) filter (where answer is null) never_answered
from fr group by brain""")
    r = {x['brain']: x for x in resp}; fr = {x['brain']: x for x in first}
    def mins(v):
        return f'{v / 60:.1f}' if v is not None else 'n/a'
    rows = [['Turns (customer messages that needed an answer)'] + [fmt(r.get(c, {}).get('turns')) for c in BRAINS],
            ['Answered within an hour, of turns that were not deliberately silent'] + [(per(r.get(c, {}).get('answered_1h') or 0, r.get(c, {}).get('expected_answers') or 0) + ' %') if r.get(c, {}).get('expected_answers') else 'n/a' for c in BRAINS],
            ['Median time to answer a turn, minutes'] + [mins(r.get(c, {}).get('median_secs')) for c in BRAINS],
            ['New leads in window'] + [fmt(fr.get(c, {}).get('leads')) for c in BRAINS],
            ['Median first outbound of any kind (includes the automatic guide), minutes'] + [mins(fr.get(c, {}).get('median_any_secs')) for c in BRAINS],
            ['Median first real Mira answer, minutes'] + [mins(fr.get(c, {}).get('median_answer_secs')) for c in BRAINS],
            ['Leads with no Mira answer yet'] + [fmt(fr.get(c, {}).get('never_answered')) for c in BRAINS]]
    out.append(('2. Responsiveness', table(['metric'] + list(BRAINS), rows),
                'Turns exclude the automatic guide, follow-ups, design previews, fallbacks and turns superseded by a newer message. A reply by the team also counts as an answer within the hour.'))

    # 3. Silent turns and gateway refusals
    silent = db.rows(pre + f""",
t as (select r.id, r.proposal, cv.brain, m.content from customer_pilot_runs r join messages m on m.id = r.message_id join convs cv on cv.sid = r.session_id
  where r.status = 'no_reply' and m.created_at >= {a} and m.created_at < {b})
select brain, coalesce(proposal->'turn_completion'->>'reason', 'unrecorded') reason, count(*) n,
  count(*) filter (where lower(btrim(content)) ~ '{CLOSING_ACK}') bare_ack from t group by 1, 2""")
    refused = db.rows(pre + f""",
f as (select cv.brain, r.id run_id, r.status, x->>'code' code, coalesce(x->'metrics'->>'validation_reason', '-') reason
  from customer_pilot_runs r join convs cv on cv.sid = r.session_id join messages m on m.id = r.message_id,
  jsonb_array_elements(r.proposal->'_recovery'->'failures') x
  where m.created_at >= {a} and m.created_at < {b})
select brain, code, reason, count(*) refusals, count(*) filter (where status = 'sent') later_sent, count(*) filter (where status <> 'sent') not_sent from f group by 1, 2, 3 order by refusals desc""")
    rows = []
    for c in BRAINS:
        mine = [x for x in silent if x['brain'] == c]
        total = sum(x['n'] for x in mine)
        rows.append([c, fmt(total), fmt(sum(x['bare_ack'] for x in mine)),
                     ', '.join(f"{x['reason']} {x['n']}" for x in sorted(mine, key=lambda y: -y['n'])) or '-'])
    body = table(['brain', 'turns ended silent', 'of which a bare ok/thanks', 'by recorded reason'], rows)
    body += '\n\n' + (table(['brain', 'failure code', 'validation_reason', 'refusals', 'later sent', 'not sent'],
                            [[x['brain'], x['code'], x['reason'], fmt(x['refusals']), fmt(x['later_sent']), fmt(x['not_sent'])] for x in refused]) if refused else 'No gateway refusals recorded in the window.')
    out.append(('3. Turns ended silent and turns refused by the gateway', body,
                'A refusal is a model attempt the gateway rejected or that failed; one retry is allowed, so a refused turn can still end in a sent reply (later sent). model_timeout rows are attempts that ran out of time and carry no validation_reason.'))

    # 4. Team-check phrases
    tc = db.rows(pre + f""",
rep as (select cv.brain, m.content from messages m join convs cv on cv.cid = m.conversation_id
  where m.sender_type::text = 'ai' and m.message_type::text = 'text' and m.created_at >= {a} and m.created_at < {b} and cv.sid is not null)
select brain, count(*) replies, count(*) filter (where lower(content) ~ '{TEAM_CHECK}') team_check from rep group by brain""")
    t = {x['brain']: x for x in tc}
    out.append(('4. Team-check phrases', table(['brain', 'text replies sent', 'with a team-check phrase', 'per 100 replies'],
        [[c, fmt(t.get(c, {}).get('replies')), fmt(t.get(c, {}).get('team_check')), per(t.get(c, {}).get('team_check') or 0, t.get(c, {}).get('replies') or 0)] for c in BRAINS]),
        'Pattern: ' + '`' + TEAM_CHECK + '`. It counts a reply once however many phrases it holds.'))

    # 5. Discounts and deferrals
    disc = db.rows(pre + f""",
d as (select cv.brain, cv.customer_id, cv.cid, min(r.created_at) first_discount
  from customer_pilot_runs r join convs cv on cv.sid = r.session_id
  where r.status = 'sent' and r.quote is not null and coalesce((r.quote->'spec'->>'discount')::numeric, 0) > 0
    and r.created_at >= {a} and r.created_at < {b} group by 1, 2, 3)
select d.brain, count(*) sessions, count(*) filter (where exists (select 1 from pay p where p.customer_id = d.customer_id and p.verified_at >= d.first_discount)) paid_after from d group by d.brain""")
    defer = db.rows(pre + f""",
d as (select cv.brain, cv.customer_id, cv.cid, min(r.created_at) at
  from customer_pilot_runs r join convs cv on cv.sid = r.session_id
  where r.status = 'no_reply' and r.proposal->'turn_completion'->>'reason' = 'customer_will_return' and r.created_at >= {a} and r.created_at < {b} group by 1, 2, 3)
select d.brain, count(*) sessions,
  count(*) filter (where exists (select 1 from customer_pilot_followups fu join customer_pilot_sessions s on s.id = fu.session_id where s.conversation_id = d.cid and fu.purpose = 'will_return_check' and fu.created_at >= d.at)) with_check_in,
  count(*) filter (where exists (select 1 from pay p where p.customer_id = d.customer_id and p.verified_at >= d.at)) paid_after from d group by d.brain""")
    dd = {x['brain']: x for x in disc}; ff = {x['brain']: x for x in defer}
    rows = [[c, fmt(dd.get(c, {}).get('sessions')), fmt(dd.get(c, {}).get('paid_after')), fmt(ff.get(c, {}).get('sessions')), fmt(ff.get(c, {}).get('with_check_in')), fmt(ff.get(c, {}).get('paid_after'))] for c in BRAINS]
    out.append(('5. Discounts given and deferrals', table(['brain', 'chats given a discount quote', 'paid after the discount', 'chats deferred (will return)', 'of which got a check-in', 'paid after deferring'], rows),
                'A discount is a sent quote whose spec has discount above 0. A deferral is a turn the model closed as customer_will_return. Paid after means a verified INR 100+ payment by that customer after the event, up to now.'))

    # 6. Tokens
    tok = db.rows(pre + f""",
att as (select (a.created_at at time zone 'Asia/Kolkata')::date as day, coalesce(cv.brain, 'no session') brain, a.workload,
    case when a.workload in ('chat', 'founder') then coalesce(r.proposal->>'_effort', 'low') else a.workload end effort,
    r.status as run_status, r.error as run_error, a.outcome,
    coalesce((a.metrics->>'input_tokens')::bigint, 0) as i, coalesce((a.metrics->>'cached_input_tokens')::bigint, 0) as c,
    coalesce((a.metrics->>'output_tokens')::bigint, 0) as o, coalesce((a.metrics->>'reasoning_output_tokens')::bigint, 0) as rs
  from customer_pilot_inference_attempts a left join customer_pilot_runs r on r.id = a.run_id
  left join customer_pilot_sessions s on s.id = a.session_id left join convs cv on cv.cid = s.conversation_id
  where a.created_at >= {a} and a.created_at < {b})
select * from att""")
    from collections import defaultdict
    by = defaultdict(lambda: [0, 0, 0, 0, 0])
    for x in tok:
        for key in ((x['day'], x['brain'], x['effort']), ('total', x['brain'], x['effort'])):
            v = by[key]; v[0] += 1; v[1] += x['i']; v[2] += x['c']; v[3] += x['o']; v[4] += x['rs']
    keys = sorted(k for k in by if k[0] != 'total')
    rows = [[k[0], k[1], k[2], fmt(by[k][0]), fmt(by[k][1]), fmt(by[k][2]), pct(by[k][2], by[k][1]), fmt(by[k][3]), fmt(by[k][4])] for k in keys]
    totals = sorted(k for k in by if k[0] == 'total')
    rows += [['**window**', k[1], k[2], fmt(by[k][0]), fmt(by[k][1]), fmt(by[k][2]), pct(by[k][2], by[k][1]), fmt(by[k][3]), fmt(by[k][4])] for k in totals]
    body = table(['IST day', 'brain', 'effort / workload', 'attempts', 'input tokens', 'cached input', 'cached share', 'output tokens', 'reasoning tokens'], rows)
    waste = defaultdict(lambda: [0, 0, 0, 0])
    total_in = sum(x['i'] for x in tok) or 1
    for x in tok:
        if x['run_status'] == 'cancelled':
            label = {'newer_inbound': 'superseded by a newer customer message'}.get(x['run_error'], 'cancelled: ' + (x['run_error'] or 'no code'))
        elif x['outcome'] == 'failed':
            label = 'failed attempt (run ' + (x['run_status'] or 'none') + ')'
        else:
            continue
        v = waste[(label, x['brain'])]; v[0] += 1; v[1] += x['i']; v[2] += x['o']; v[3] += x['rs']
    wrows = [[k[0], k[1], fmt(v[0]), fmt(v[1]), fmt(v[2]), fmt(v[3]), f'{100 * v[1] / total_in:.1f} %'] for k, v in sorted(waste.items(), key=lambda kv: -kv[1][1])]
    body += '\n\nCancelled, superseded and failed inference attempts (token waste):\n\n' + (table(['kind', 'brain', 'attempts', 'input tokens', 'output tokens', 'reasoning tokens', 'share of all input'], wrows) if wrows else 'None in the window.')
    out.append(('6. Inference tokens by day and effort', body,
                'Tokens come from customer_pilot_inference_attempts (what the worker reported). Attempts killed before the model finished report little or nothing, so waste is a floor. Effort is the run\'s recorded _effort; base runs are low.'))

    # 7. Quota
    snaps = db.rows(f"""select created_at, quota from customer_pilot_quota_snapshots where created_at >= {a} and created_at < {b} order by created_at""")
    latest = db.rows("select created_at, quota from customer_pilot_quota_snapshots order by created_at desc limit 1")
    def weekly(q):
        for name in ('primary', 'secondary'):
            w = (q or {}).get(name) or {}
            if w.get('window_minutes', 0) >= 10080:
                return w.get('used_percent')
        return None
    vals = [(s['created_at'], weekly(s['quota'])) for s in snaps if weekly(s['quota']) is not None]
    if vals:
        rows = [['Weekly quota used at first snapshot in window', f'{vals[0][1]} %'], ['Weekly quota used at last snapshot in window', f'{vals[-1][1]} %'],
                ['Highest in window', f'{max(v for _, v in vals)} %'], ['Snapshots', str(len(vals))]]
    else:
        rows = [['Snapshots in window', '0']]
    if latest:
        rows.append(['Latest snapshot anywhere', f"{weekly(latest[0]['quota'])} % at {latest[0]['created_at'][:16]} UTC"])
    out.append(('7. Weekly subscription quota', table(['measure', 'value'], rows), 'The quota window resets weekly, so first-to-last can fall inside one reset.'))

    # 8. Lessons
    out.append(('8. Reviewed lessons', lessons_section(db, a, b, start_ist, end_ist), ''))
    out.append(('9. Order guide (the founder\'s video)',) + guide_section(db, pre, a, b))
    return out


GUIDE_BRAND = '11111111-1111-1111-1111-111111111111'  # brand id the signed guide links log under


def guide_section(db, pre, a, b):
    """Counts only: guide cards and chapter cards sent in conversations that started in the window, and their opens.

    An open is an estimated-human request to the signed link (bots, previews and prefetches are excluded). It is
    not a view: nobody can tell from a tap whether the video played.
    """
    sends = f""",
leads as (select cv.cid, cv.brain, cv.sid, c.started_at first_cust from convs cv join conversations c on c.id = cv.cid
  where c.started_at >= {a} and c.started_at < {b}),
sends as (
  select l.cid, l.brain, l.first_cust, o.payload->>'_resource' resource, o.created_at sent_at,
    replace(o.payload->'_track'->>'run_id', '-', '') hid
  from leads l join customer_pilot_runs r on r.session_id = l.sid join customer_pilot_outbound o on o.run_id = r.id
  where o.status = 'sent' and (o.payload->>'_resource' = 'order_guide' or o.payload->>'_resource' like 'guide\\_%')),
opens as (
  select e.session_id hid, min(e.created_at) first_open from website_events e
  where e.brand_id = '{GUIDE_BRAND}' and e.event = 'wa_guide_request' and e.meta->>'classification' = 'estimated_human'
    and coalesce(e.meta->>'preview', 'false') = 'false' and e.session_id in (select hid from sends where hid is not null)
  group by e.session_id),
full_cards as (select distinct on (s.cid) s.cid, s.brain, s.sent_at, s.hid from sends s where s.resource = 'order_guide' order by s.cid, s.sent_at)
"""
    cards = db.rows(pre + sends + """
select f.brain,
  (select count(*) from sends s join leads l on l.cid = s.cid where s.resource = 'order_guide' and l.brain = f.brain) cards_sent,
  (select count(*) from sends s join leads l on l.cid = s.cid where s.resource = 'order_guide' and s.hid is null and l.brain = f.brain) untracked_cards,
  count(*) conversations,
  count(o.hid) opened,
  percentile_cont(0.5) within group (order by extract(epoch from o.first_open - f.sent_at)) filter (where o.hid is not null) median_open_secs,
  count(*) filter (where exists (select 1 from messages m where m.conversation_id = f.cid and m.sender_type::text = 'customer'
      and m.created_at > f.sent_at and m.created_at <= f.sent_at + interval '24 hours')) replied_24h,
  count(*) filter (where exists (select 1 from leads l join customer_pilot_runs r on r.session_id = l.sid where l.cid = f.cid
      and r.quote is not null and r.status = 'sent' and r.created_at >= f.sent_at)) reached_quote,
  count(*) filter (where exists (select 1 from leads l join customer_pilot_runs r on r.session_id = l.sid
      join customer_pilot_outbound q on q.run_id = r.id where l.cid = f.cid and q.status = 'sent' and q.created_at >= f.sent_at
      and (q.payload ? '_qr_attempt' or q.payload ? '_direct_qr' or q.payload ? '_qr_text'))) reached_qr
from full_cards f left join opens o on o.hid = f.hid group by f.brain""")
    chapters = db.rows(pre + sends + """
select s.brain, s.resource, count(*) sent, count(o.hid) opened
from sends s left join opens o on o.hid = s.hid where s.resource <> 'order_guide' group by 1, 2 order by 2, 1""")
    c = {x['brain']: x for x in cards}
    def v(brain, key):
        return c.get(brain, {}).get(key)
    def share(brain, key):
        n, d = v(brain, key) or 0, v(brain, 'conversations') or 0
        return f'{fmt(n)} ({per(n, d)} %)' if d else '0'
    secs = lambda brain: f"{v(brain, 'median_open_secs'):.0f}" if v(brain, 'median_open_secs') is not None else 'n/a'
    rows = [['Guide cards sent'] + [fmt(v(x, 'cards_sent')) for x in BRAINS],
            ['of which without a tracked link (sent before tracking)'] + [fmt(v(x, 'untracked_cards')) for x in BRAINS],
            ['Conversations that received the guide'] + [fmt(v(x, 'conversations')) for x in BRAINS],
            ['Guide sends opened (unique, estimated human)'] + [share(x, 'opened') for x in BRAINS],
            ['Median seconds from send to first open'] + [secs(x) for x in BRAINS],
            ['Customer wrote again within 24 h of the guide'] + [share(x, 'replied_24h') for x in BRAINS],
            ['Reached a quote after the guide'] + [share(x, 'reached_quote') for x in BRAINS],
            ['Reached a QR after the guide'] + [share(x, 'reached_qr') for x in BRAINS]]
    body = table(['metric'] + list(BRAINS), rows)
    ch = {}
    for x in chapters:
        ch.setdefault(x['resource'], {})[x['brain']] = x
    if ch:
        body += '\n\nChapter cards (owner brain only; each opens the guide at that minute):\n\n' + table(
            ['chapter', 'base sent', 'base opened', 'owner sent', 'owner opened'],
            [[k] + [fmt(ch[k].get(x, {}).get(m)) for x in BRAINS for m in ('sent', 'opened')] for k in sorted(ch)])
    else:
        body += '\n\nNo chapter cards sent to conversations started in the window.'
    return body, ('Conversations that started in the window; outcomes are counted up to now, so late arrivals have had little time. '
                  'A guide send is opened when its signed link had an estimated-human request: a tap, not proof anyone watched. '
                  'Owner-brain conversations get the guide card inside her first reply; base-brain conversations get it first, on their own.')


def lessons_section(db, a, b, start_ist, end_ist):
    try:
        root = Path(__file__).resolve().parent.parent
    except NameError:  # piped into `python -` inside the container
        root = Path.cwd()
    path = 'backend/app/services/customer_pilot_learning.json'
    live = new = 'n/a'
    ids_end = ids_start = None
    try:
        def ids_at(rev):
            blob = subprocess.run(['git', '-C', str(root), 'show', f'{rev}:{path}'], capture_output=True, text=True, check=True).stdout
            return {r['id'] for r in json.loads(blob)['lessons'] if r.get('status') == 'approved'}
        rev_end = subprocess.run(['git', '-C', str(root), 'rev-list', '-1', f'--before={end_ist.isoformat()}', 'HEAD'], capture_output=True, text=True, check=True).stdout.strip()
        rev_start = subprocess.run(['git', '-C', str(root), 'rev-list', '-1', f'--before={start_ist.isoformat()}', 'HEAD'], capture_output=True, text=True, check=True).stdout.strip()
        ids_end = ids_at(rev_end)
        ids_start = ids_at(rev_start) if rev_start else set()
        live, new = len(ids_end), len(ids_end - ids_start)
    except (OSError, subprocess.CalledProcessError, ValueError, KeyError):
        pass
    if ids_end is None:  # no git (container): fall back to the registry the code ships
        for candidate in (root / path, root / 'app/services/customer_pilot_learning.json'):
            try:
                live = len(json.loads(candidate.read_text())['lessons'])
                new = 'n/a (no git here)'
                break
            except (OSError, ValueError):
                continue
    reviews = db.rows(f"""select i->>'id' id, i->>'window_end' we, i->'analysis'->>'status' st,
        jsonb_array_length(coalesce(i->'analysis'->'result'->'lesson_candidates', '[]'::jsonb)) candidates
        from (select coalesce((select customer_pilot->'learning_review' from system_settings
                               where id = 2 and jsonb_exists(customer_pilot, 'learning_review')),
                              (select customer_pilot->'learning_review' from system_settings where id = 1)) lr) s,
          jsonb_array_elements(coalesce(s.lr->'history', '[]'::jsonb)
          || coalesce(jsonb_build_array(s.lr->'last_review'), '[]'::jsonb)) i""")
    inside = [r for r in reviews if r['we'] and start_ist <= datetime.fromisoformat(r['we']) < end_ist]
    rows = [['Live lessons (approved in the registry at window end)', str(live)], ['New live lessons this window (registry diff)', str(new)],
            ['Evidence reviews finished in the window', str(len(inside))], ['Candidate lessons proposed by those reviews', str(sum(r['candidates'] for r in inside))],
            ['Candidate lessons in the latest review overall', str(max(reviews, key=lambda r: r['we'] or '')['candidates']) if reviews else '0']]
    return table(['measure', 'value'], rows) + '\n\nCandidates are proposals for founder review. None becomes a live lesson automatically.'


def fmt(v):
    if v is None:
        return '0'
    return f'{int(v):,}' if float(v) == int(float(v)) else f'{float(v):,.1f}'


def pct(n, d):
    return f'{100 * n / d:.0f} %' if d else 'n/a'


def per(n, d):
    return f'{100 * n / d:.1f}' if d else 'n/a'


def table(head, rows):
    lines = ['| ' + ' | '.join(head) + ' |', '|' + '|'.join(['---'] * len(head)) + '|']
    lines += ['| ' + ' | '.join(str(c) for c in row) + ' |' for row in rows]
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--from', dest='start', required=True, help='first IST day, YYYY-MM-DD')
    parser.add_argument('--to', dest='end', required=True, help='last IST day, YYYY-MM-DD (included)')
    parser.add_argument('--via', choices=('psql', 'asyncpg'), default='psql')
    args = parser.parse_args()
    start = datetime.combine(date.fromisoformat(args.start), datetime.min.time(), IST)
    end = datetime.combine(date.fromisoformat(args.end) + timedelta(days=1), datetime.min.time(), IST)
    if end <= start:
        raise SystemExit('--to must not be before --from')
    db = PsqlDb() if args.via == 'psql' else AsyncpgDb()
    asof = datetime.now(IST).strftime('%Y-%m-%d %H:%M IST')
    print(f'# Mira weekly scorecard: {args.start} to {args.end} (IST, both days included)\n')
    print(f'Generated {asof}. Read-only. Brain is taken per session from `customer_pilot_runs.proposal->>\'_brain\'`; sessions without it count as base.\n')
    print('> **What this cannot see.** Everything that happens after the advance (design approval, address and card details, production, shipping, balance, delivery) is handled by the team on other WhatsApp numbers. It is not in this database as chat, so none of it is scored here. A lead that "stalls" after the QR may be doing fine with the team; read paid orders and revenue as the advance, not the whole sale.\n')
    for title, body, note in sections(db, start, end, []):
        print(f'## {title}\n\n{body}\n')
        if note:
            print(f'_{note}_\n')


if __name__ == '__main__':
    main()
