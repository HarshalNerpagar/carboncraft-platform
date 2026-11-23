"""Weekly scoreboard: one deterministic phone screen, Monday 09:00 IST, for the IST week just ended.

The funnel reuses the shared CTEs of scripts/mira_weekly_review.py (`prelude`: founder and excluded
numbers out, brain per session, verified INR 100+ payments) so both reports count the same way.
No LLM, counts only.
"""
import importlib.util
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from engine import age

IST = timezone(timedelta(hours=5, minutes=30))


def load_review(repo):
    path = Path(repo) / 'scripts' / 'mira_weekly_review.py'
    spec = importlib.util.spec_from_file_location('mira_weekly_review', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def week_bounds(now):
    """The last full IST Monday-to-Monday week before `now`."""
    local = now.astimezone(IST)
    monday = (local - timedelta(days=local.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    return monday - timedelta(days=7), monday


def per(n, d):
    return f'{100 * n / d:.0f}' if d else '-'


def build(db, repo, state, now):
    start, end = week_bounds(now)
    a = start.astimezone(timezone.utc).strftime("'%Y-%m-%d %H:%M:%S+00'")
    b = end.astimezone(timezone.utc).strftime("'%Y-%m-%d %H:%M:%S+00'")
    lines = [f"CarbonCraft weekly scoreboard {start:%d %b}-{end - timedelta(days=1):%d %b} (IST)"]
    try:
        pre = load_review(repo).prelude(a, b)
        funnel = db.rows(pre + f""",
leads as (
  select cv.cid, cv.customer_id, cv.brain, cv.sid, c.started_at first_cust,
    exists (select 1 from messages m where m.conversation_id = cv.cid and m.sender_type::text = 'customer' and m.message_type::text = 'text'
      and array_length(regexp_split_to_array(btrim(m.content), '\\s+'), 1) >= 4) real_conv
  from convs cv join conversations c on c.id = cv.cid where c.started_at >= {a} and c.started_at < {b}),
q as (select l.cid,
    exists (select 1 from customer_pilot_runs r where r.session_id = l.sid and r.quote is not null and r.status = 'sent') quote_sent,
    exists (select 1 from customer_pilot_runs r join customer_pilot_outbound o on o.run_id = r.id
       where r.session_id = l.sid and o.status = 'sent' and (o.payload ? '_qr_attempt' or o.payload ? '_direct_qr' or o.payload ? '_qr_text')) qr_sent
  from leads l),
paid as (select l.cid, count(distinct p.order_id) orders, coalesce(sum(p.amt), 0) rev
  from leads l join pay p on p.customer_id = l.customer_id and p.verified_at >= l.first_cust group by l.cid)
select l.brain, count(*) leads, count(*) filter (where l.real_conv) real_convs, count(*) filter (where q.quote_sent) quotes,
  count(*) filter (where q.qr_sent) qrs, coalesce(sum(paid.orders), 0) paid, coalesce(sum(paid.rev), 0) rev
from leads l join q on q.cid = l.cid left join paid on paid.cid = l.cid group by l.brain order by l.brain""")
        tot = {k: sum(float(r[k] or 0) for r in funnel) for k in ('leads', 'real_convs', 'quotes', 'qrs', 'paid', 'rev')}
        lines.append(f"Leads {tot['leads']:.0f} | real convs {tot['real_convs']:.0f} | advance Rs {tot['rev']:,.0f} (verified, these leads)")
        lines.append('Per 100 real convs: quote / QR / paid')
        for r in funnel:
            rc = float(r['real_convs'] or 0)
            lines.append(f"  {r['brain']:<10} {per(r['quotes'], rc):>3} / {per(r['qrs'], rc):>3} / {per(r['paid'], rc):>3}   (n={rc:.0f}, Rs {float(r['rev'] or 0):,.0f})")
    except Exception as e:  # the scoreboard still ships without the funnel
        lines.append(f'Funnel unavailable: {type(e).__name__}: {str(e)[:120]}')
    cash = db.rows(f"""
select coalesce(sum(coalesce(p.verified_amount, p.amount)), 0) cash, count(distinct p.order_id) orders
from payments p where p.status::text = 'success' and p.amount >= 100 and p.verified_at >= {a} and p.verified_at < {b}
  and p.payment_type::text <> 'refund' and (p.gateway_response->'pilot'->>'receipt_probe') is distinct from 'true'""")[0]
    lines.append(f"All verified cash in week: Rs {float(cash['cash']):,.0f} on {cash['orders']} orders (any lead age, any channel)")
    snaps = db.rows(f"select quota from customer_pilot_quota_snapshots where created_at >= {a} and created_at < {b}")
    vals = [w.get('used_percent') for s in snaps for w in ((s['quota'] or {}).get('primary') or {}, (s['quota'] or {}).get('secondary') or {})
            if (w.get('window_minutes') or 0) >= 10080 and w.get('used_percent') is not None]
    lines.append(f"Quota peak {max(vals):.0f}%" if vals else 'Quota peak: no snapshots')
    money = db.rows("""
select count(*) filter (where kind = 'payment_review') money_open,
       count(*) filter (where kind = 'payment_review' and created_at < now() - interval '7 days') money_old
from customer_pilot_tasks where status = 'open' and (owner is not null or created_at > now() - interval '14 days')""")[0]
    lines.append(f"Open money tasks {money['money_open']} ({money['money_old']} older than 7d)")
    closures = db.rows(f"""
select owner, count(*) n, count(*) filter (where closed_by like 'done:%') taps
from customer_pilot_tasks where closed_at >= {a} and closed_at < {b} and owner is not null group by owner order by n desc""")
    lines.append('Staff closures (all / Done taps): ' + (', '.join(f"{r['owner']} {r['n']}/{r['taps']}" for r in closures) or 'none'))
    open_ = sorted(((pid, s) for pid, s in (state.get('probes') or {}).items() if s.get('firing')),
                   key=lambda kv: (kv[1].get('severity') != 'page', kv[1].get('first_seen') or 0))[:3]
    lines.append('Top open sentinels:' if open_ else 'Top open sentinels: none')
    for pid, s in open_:
        lines.append(f"  {pid} ({age(now.timestamp() - (s.get('first_seen') or now.timestamp()))}): {(s.get('last_text') or '')[:110]}")
    return '\n'.join(lines)
