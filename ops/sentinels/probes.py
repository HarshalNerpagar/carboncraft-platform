"""The probes. Each one is code only (SQL, a file read or a host command): no model call anywhere.

Every probe has: id, severity (page = immediate message, digest = daily digest only), cadence, its
query or command, its threshold (the pure *_eval functions below, unit-tested), a message template
and one runbook line naming the action. Messages carry counts, ages, order numbers and short ids
only: never a customer name, phone or message text.
"""
import json
import os
import re
import shutil
import statistics
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from engine import Result, age

IST = timezone(timedelta(hours=5, minutes=30))

# ---------------------------------------------------------------- thresholds (one place)
T = dict(
    pickup_stuck_hours=2,
    offsite_max_age_hours=6, local_backup_max_age_hours=3,
    qr_no_proof_hours=24,
    quota_stop_line=70, quota_stop_days_left=2, quota_exhausted=99, quota_snapshot_stale_min=20,
    runtime_stale_s=300, fleet_flip_sessions=20, staff_review_events=5,
    stuck_snapshots_needed=3, stuck_unanswered=3,
    source_drop=0.5, source_min_baseline=10, source_dead_days=3, source_dead_share=0.1,
    owed_old_days=7,
    disk_page_pct=85, disk_critical_pct=92, watchdog_keep_days=35, db_gb=5.0,
    worker_quiet_min=30, worker_hours=(9, 23),
    design_window_min=60, design_min_failed=3, design_fail_rate=0.3,
)


@dataclass
class Probe:
    id: str
    severity: str
    every_min: int
    owner: str
    runbook: str
    threshold: str
    source: str                       # the SQL or command, for the handoff and --list
    run: Callable                     # run(ctx) -> Result
    levels: tuple = ()                # escalation order, lowest first
    repage_hours: object = 24
    tags: list = field(default_factory=list)


# ---------------------------------------------------------------- pure threshold functions (tested)

def quota_eval(used, resets_at, now_ts, slope_per_h, snapshot_age_s, t=T):
    """-> (level, forecast_at_reset, hours_left). Levels: stale < stop_line < will_exhaust < exhausted."""
    hours_left = max(0.0, (resets_at - now_ts) / 3600) if resets_at else 0.0
    forecast = min(200.0, used + max(0.0, slope_per_h or 0.0) * hours_left)
    if used >= t['quota_exhausted']:
        return 'exhausted', forecast, hours_left
    if forecast >= 100 and hours_left > 3:
        return 'will_exhaust', forecast, hours_left
    if used >= t['quota_stop_line'] and hours_left > t['quota_stop_days_left'] * 24:
        return 'stop_line', forecast, hours_left
    if snapshot_age_s > t['quota_snapshot_stale_min'] * 60:
        return 'stale', forecast, hours_left
    return '', forecast, hours_left


def slope(points):
    """Least-squares %/hour over [(epoch_s, used%)]; None with fewer than 2 points or no time spread."""
    if len(points) < 2:
        return None
    xs = [p[0] / 3600 for p in points]
    ys = [p[1] for p in points]
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    den = sum((x - mx) ** 2 for x in xs)
    if den == 0:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den


def source_down(series, day, t=T):
    """series: {date: count} for one source (missing days are 0). day: the last complete IST day.

    -> None, or (kind, detail). 'drop': `day` fell below source_drop x BOTH the trailing 7-day mean
    and the same-weekday mean of the 4 weeks before (each baseline >= source_min_baseline a day).
    'dead': at most source_dead_share of the old mean on each of the last source_dead_days days, after a
    28-day mean >= source_min_baseline (a source that went from ~17/day to 0-1/day is dead).
    """
    get = lambda d: series.get(d, 0)
    y = get(day)
    trailing = statistics.fmean(get(day - timedelta(days=i)) for i in range(1, 8))
    weekday = statistics.fmean(get(day - timedelta(days=7 * i)) for i in range(1, 5))
    base = min(trailing, weekday)
    dead_days = t['source_dead_days']
    recent = [get(day - timedelta(days=i)) for i in range(dead_days)]
    mean28 = statistics.fmean(get(day - timedelta(days=i)) for i in range(dead_days, dead_days + 28))
    if mean28 >= t['source_min_baseline'] and max(recent) <= t['source_dead_share'] * mean28:
        return 'dead', f'{max(recent)} or less a day for {dead_days}+ days (was {mean28:.0f}/day)'
    if base >= t['source_min_baseline'] and y < t['source_drop'] * base:
        return 'drop', f'{y} vs {trailing:.0f}/day (7d) and {weekday:.0f} (same weekday)'
    return None


def design_eval(failed, sent, t=T):
    total = failed + sent
    return failed >= t['design_min_failed'] and total > 0 and failed / total >= t['design_fail_rate']


def disk_level(pct, t=T):
    if pct >= t['disk_critical_pct']:
        return 'disk_critical'
    if pct >= t['disk_page_pct']:
        return 'disk_high'
    return ''


def in_hours(ist_dt, t=T):
    start, end = t['worker_hours']
    return start <= ist_dt.hour < end


def parse_kv_log(lines, marker='stuck_snapshot'):
    """structlog console lines 'ts [info] stuck_snapshot  a=1 b=2' -> [{'a': '1', ...}] oldest first."""
    out = []
    for line in lines:
        if marker not in line or '=' not in line:
            continue
        out.append(dict(re.findall(r'(\w+)=(\S+)', line)))
    return out


def stuck_eval(snaps, t=T):
    n = t['stuck_snapshots_needed']
    if not snaps:
        return 'snapshot_missing'
    last = snaps[-n:]
    if len(last) < n:
        return ''
    if all(int(s.get('intent_unowned', 0)) > 0 for s in last):
        return 'intent_unowned'
    if all(int(s.get('inv1_unanswered', 0)) >= t['stuck_unanswered'] for s in last):
        return 'unanswered'
    return ''


def last_success_in_log(path, marker='[SUCCESS] Offsite sync complete', chunk=1 << 20, max_bytes=64 << 20):
    """Scan a log backwards for the last line holding marker. -> (timestamp str or None, latest cause line).

    The cause is the newest [ERROR] line that is not the generic 'SYNC FAILED' summary (else that summary).
    """
    errs = []

    def cause():
        specific = [e for e in errs if 'SYNC FAILED' not in e]
        return (specific or errs or [None])[0]
    try:
        with open(path, 'rb') as f:
            f.seek(0, os.SEEK_END)
            end = f.tell()
            pos, tail, read = end, b'', 0
            while pos > 0 and read < max_bytes:
                step = min(chunk, pos)
                pos -= step
                f.seek(pos)
                buf = f.read(step) + tail
                lines = buf.split(b'\n')
                tail = lines[0]  # may be partial; carried into the next (earlier) chunk
                for raw in reversed(lines[1:] if pos > 0 else lines):
                    line = raw.decode('utf-8', 'replace')
                    if len(errs) < 5 and '[ERROR]' in line:
                        errs.append(line)
                    if marker in line:
                        m = re.match(r'\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\]', line)
                        return (m.group(1) if m else None), cause()
                read += step
    except OSError as e:
        return None, f'cannot read {path}: {e.strerror}'
    return None, cause()


def git_blob_sha(data: bytes):
    import hashlib
    return hashlib.sha1(b'blob %d\0' % len(data) + data).hexdigest()


# ---------------------------------------------------------------- probes

def p_pickup(ctx):
    rows = ctx.db.rows(PICKUP_SQL)
    meta = ctx.db.rows(PICKUP_META_SQL)[0]
    stuck = rows
    if not stuck:
        return Result(False)
    oldest = max(r['age_s'] for r in stuck)
    states = {}
    for r in stuck:
        states[r['state']] = states.get(r['state'], 0) + 1
    last = meta.get('last_booking_age_s')
    text = (f"{len(stuck)} Shiprocket pickups stuck >{T['pickup_stuck_hours']}h (oldest {age(oldest)}; "
            + ', '.join(f'{k} {v}' for k, v in sorted(states.items())) + f"). OTP reservation: {meta.get('reservation') or 'none'}. "
            + f"Last successful booking {age(last) + ' ago' if last is not None else 'never'}. Orders: "
            + ', '.join(sorted({r['order_number'] or r['id'][:8] for r in stuck})[:8]))
    return Result(True, text, level='stuck', items=[r['id'][:8] for r in stuck], metrics={'stuck': len(stuck)})


PICKUP_SQL = """
select i.id::text id, i.state, o.order_number,
       extract(epoch from now() - coalesce(i.confirmed_at, i.created_at))::bigint age_s
from shiprocket_pickup_intents i left join orders o on o.id = i.order_id
where i.purpose = 'order' and i.confirmed_at is not null
  and i.state not in ('completed', 'cancelled', 'pickup_scheduled', 'collected', 'in_transit')
  and i.confirmed_at < now() - interval '2 hours'"""
PICKUP_META_SQL = """
select (select extract(epoch from now() - max(created_at))::bigint from shiprocket_pickup_steps
          where step = 'pickup' and state = 'succeeded') last_booking_age_s,
       (select string_agg(state || coalesce(' (expires ' || to_char(expires_at at time zone 'Asia/Kolkata', 'MM-DD HH24:MI') || ' IST)', ''), ', ')
          from shiprocket_pickup_otp_reservations) reservation"""


def p_backup(ctx):
    log = ctx.env.get('SENTINELS_BACKUP_LOG', '/opt/carboncraft/logs/backup-offsite.log')
    hourly = Path(ctx.env.get('SENTINELS_BACKUP_DIR', '/opt/carboncraft/backups')) / 'hourly'
    when, err = last_success_in_log(log)
    problems, items = [], []
    if when is None:
        problems.append('offsite: no success found in the log')
        items.append('offsite')
        off_age = None
    else:  # backup.sh logs host-local time (Asia/Kolkata on this host); a naive timestamp() reads it as local
        off_age = ctx.now.timestamp() - datetime.strptime(when, '%Y-%m-%d %H:%M:%S').timestamp()
        if off_age > T['offsite_max_age_hours'] * 3600:
            problems.append(f'offsite: last success {when} host time ({age(off_age)} ago)')
            items.append('offsite')
    try:
        newest = max((p.stat().st_mtime for p in hourly.iterdir() if p.is_file()), default=None)
    except OSError:
        newest = None
    local_age = None if newest is None else ctx.now.timestamp() - newest
    if local_age is None or local_age > T['local_backup_max_age_hours'] * 3600:
        problems.append(f"local hourly: newest {age(local_age) + ' old' if local_age is not None else 'missing'}")
        items.append('local')
    if not problems:
        return Result(False)
    text = '; '.join(problems) + (f'. Latest cause: {err.split("] ", 2)[-1][:140]}' if err else '') + '.'
    if 'offsite' in items:
        text += ' Every backup exists only on this VPS.'
    return Result(True, text, level='failing', items=items, metrics={'offsite_age_s': off_age})


def p_money(ctx):
    rows = ctx.db.rows(MONEY_SQL)
    if not rows:
        return Result(False)
    disputes = [r for r in rows if r['kind'] == 'dispute']
    tasks = [r for r in rows if r['kind'] == 'task']
    parts = []
    if disputes:
        parts.append(f"{len(disputes)} 'not received' payment disputes on live orders: " + ', '.join(r['ref'] for r in disputes))
    if tasks:
        oldest = max(r['age_s'] for r in tasks)
        parts.append(f"{len(tasks)} open payment_review tasks nobody is alerted about (owner father or none; oldest {age(oldest)})")
    level = 'dispute' if disputes else 'money_task'
    items = [f"{r['kind']}:{r['ref']}" for r in rows]
    return Result(True, '. '.join(parts) + '.', level=level, items=items, metrics={'disputes': len(disputes), 'tasks': len(tasks)})


MONEY_SQL = """
select 'dispute' kind, o.order_number ref, extract(epoch from now() - pa.decided_at)::bigint age_s
from payment_approvals pa join payments p on p.id = pa.payment_id join orders o on o.id = pa.order_id
where pa.status = 'not_received' and p.status::text <> 'success' and o.status::text not in ('cancelled', 'refunded')
union all
select 'task', left(t.id::text, 8), extract(epoch from now() - t.created_at)::bigint
from customer_pilot_tasks t
where t.status = 'open' and t.kind = 'payment_review'
  and (t.owner = 'father' or (t.owner is null and t.created_at > now() - interval '14 days'))"""


def p_qr(ctx):
    r = ctx.db.rows(QR_SQL)[0]
    if not r['total']:
        return Result(False)
    text = (f"{r['total']} direct QRs sent >{T['qr_no_proof_hours']}h ago (last 30 days) with no payment screenshot; "
            f"{r['new_day']} of them crossed 24h since yesterday. Follow-ups are off, so nobody asks.")
    return Result(True, text, level='open', items=[], metrics=r)


QR_SQL = """
with q as (
  select p.id, p.order_id, p.created_at from payments p join orders o on o.id = p.order_id
  where p.status::text = 'pending' and p.gateway_response ? 'direct_qr' and o.status::text <> 'cancelled'
    and p.created_at < now() - interval '24 hours' and p.created_at > now() - interval '30 days'
    and not exists (select 1 from order_attachments a where a.order_id = p.order_id and a.is_payment_proof)
    and not exists (select 1 from order_payment_proof_captures c where c.order_id = p.order_id))
select count(*) total, count(*) filter (where created_at > now() - interval '48 hours') new_day from q"""


def p_quota(ctx):
    rows = ctx.db.rows(QUOTA_SQL)
    if not rows:
        return Result(True, 'No quota snapshot in 26 h: the worker is not reporting quota.', level='stale', items=['no_snapshots'])

    def weekly(q):
        for name in ('primary', 'secondary'):
            w = (q or {}).get(name) or {}
            if (w.get('window_minutes') or 0) >= 10080:
                return w
        return None
    pts = [(r['t'], weekly(r['quota'])) for r in rows]
    pts = [(t, w) for t, w in pts if w and w.get('used_percent') is not None]
    if not pts:
        return Result(True, 'Quota snapshots carry no weekly window.', level='stale', items=['no_weekly'])
    t_last, w_last = pts[-1]
    same = [(t, float(w['used_percent'])) for t, w in pts if w.get('resets_at') == w_last.get('resets_at')]
    sl = slope(same)
    level, forecast, hours_left = quota_eval(float(w_last['used_percent']), w_last.get('resets_at') or 0,
                                              ctx.now.timestamp(), sl, ctx.now.timestamp() - t_last)
    share = ctx.db.rows(OWNER_SHARE_SQL)[0]['percent']
    if level == 'stop_line' and share is not None and float(share) == 0:
        level = ''  # J2 rule already applied: owner share is 0; nothing to do until reset
    reset = datetime.fromtimestamp(w_last.get('resets_at') or 0, IST).strftime('%a %d %b %H:%M IST')
    text = {
        'exhausted': 'Codex weekly quota exhausted: Mira falls back to the menu bot until reset.',
        'will_exhaust': 'Codex weekly quota will run out before reset at the current burn.',
        'stop_line': f"Codex weekly quota above the {T['quota_stop_line']}% stop line with >{T['quota_stop_days_left']} days left (J2 rule: owner share to 0).",
        'stale': 'Quota snapshots have stopped arriving.',
    }.get(level, '')
    text += (f" Used {w_last['used_percent']:.0f}%, burn {sl or 0:.2f}%/h over 24h, forecast at reset {forecast:.0f}%, "
             f"reset {reset} ({hours_left:.0f}h left), owner share {share}%.")
    return Result(bool(level), text, level=level, items=[], metrics={'used': w_last['used_percent'], 'forecast': round(forecast, 1)})


OWNER_SHARE_SQL = "select (customer_pilot->'owner_brain'->>'percent') percent from system_settings where id = 1"
QUOTA_SQL = """
select extract(epoch from created_at)::bigint t, quota from customer_pilot_quota_snapshots
where created_at > now() - interval '26 hours' order by created_at"""


def p_runtime(ctx):
    r = ctx.db.rows(RUNTIME_SQL)[0]
    rh = r['rh'] or {}
    reasons = []
    state = rh.get('state') or 'missing'
    try:
        stale = ctx.now.timestamp() - datetime.fromisoformat(rh['updated_at']).timestamp()
    except (KeyError, TypeError, ValueError):
        stale = 1e9
    if state != 'ready':
        reasons.append('not_ready')
    if stale > T['runtime_stale_s']:
        reasons.append('stale')
    if r['flipped'] >= T['fleet_flip_sessions']:
        reasons.append('fleet_flip')
    if r['staff_review'] >= T['staff_review_events']:
        reasons.append('staff_review')
    if not reasons:
        return Result(False)
    order = ('staff_review', 'fleet_flip', 'stale', 'not_ready')
    level = max(reasons, key=order.index)
    text = (f"Mira runtime: state {state} (heartbeat {age(stale) if stale < 1e8 else 'never'} ago); "
            f"{r['flipped']} sessions moved to the legacy menu bot and {r['staff_review']} quota staff-review blocks in the last 15 min.")
    return Result(True, text, level=level, items=sorted(reasons), metrics=r | {'state': state})


RUNTIME_SQL = """
select (select customer_pilot->'runtime_health' from system_settings where id = 1) rh,
  (select count(*) from customer_pilot_sessions where owner = 'legacy' and status = 'fallback'
     and updated_at > now() - interval '15 minutes') flipped,
  (select count(*) from customer_pilot_control_events where reason = 'quota_fallback_staff_review'
     and created_at > now() - interval '15 minutes') staff_review"""


def p_stuck(ctx):
    out = ctx.sh(['docker', 'logs', '--since', '20m', '--tail', '4000', 'carboncraft_queue_worker'], merge=True)
    snaps = parse_kv_log(out.splitlines())
    level = stuck_eval(snaps)
    if not level:
        return Result(False)
    last = snaps[-1] if snaps else {}
    text = {'snapshot_missing': 'No stuck_snapshot from the queue worker in 20 min: the stuck-chat watcher is not running.',
            'intent_unowned': f"Buying chat(s) with nobody responsible for {T['stuck_snapshots_needed']} snapshots in a row",
            'unanswered': 'Customer messages left unanswered for 15+ min'}[level]
    if last:
        text += f" (latest: intent_unowned {last.get('intent_unowned')}, unanswered {last.get('inv1_unanswered')}, no_end {last.get('inv2_no_end')})."
    return Result(True, text, level=level, items=[level])


def p_sources(ctx):
    web = ctx.db.rows(SOURCES_WEB_SQL)
    conv = ctx.db.rows(SOURCES_CONV_SQL)
    series = {}
    for r in web + conv:
        d = datetime.strptime(r['d'], '%Y-%m-%d').date()
        series.setdefault(r['src'], {})[d] = series.setdefault(r['src'], {}).get(d, 0) + r['n']
    for name, parts in (('website_total', [k for k in series if k.startswith('web:')]), ('ads_total', ['web:paid_social', 'chat:ads_ctwa'])):
        agg = {}
        for k in parts:
            for d, n in series.get(k, {}).items():
                agg[d] = agg.get(d, 0) + n
        series[name] = agg
    day = (ctx.now.astimezone(IST) - timedelta(days=1)).date()
    down = []
    for src in sorted(series):
        if src in UNWATCHED_SOURCES:
            continue
        hit = source_down(series[src], day)
        if hit:
            down.append((src, hit))
    if not down:
        return Result(False)
    text = f'Lead sources down on {day:%a %d %b} (IST): ' + '; '.join(f'{s} {k}: {d}' for s, (k, d) in down) + '.'
    return Result(True, text, level='down', items=[f'{s}:{k}' for s, (k, _) in down])


UNWATCHED_SOURCES = {'web:other'}  # the residual class: too noisy to page on, still counted in website_total
_SRC_CASE = """case
       when s = 'whatsapp' or event like 'wa\\_%' then null
       when m like 'paid%' or m in ('cpc', 'ppc') then 'paid_social'
       when s in ('ig', 'instagram') and m = 'social' then 'ig_organic_social'
       when r like '%instagram.%' then 'instagram_referral'
       when r ~ '(google|bing|duckduckgo|brave|yahoo)\\.' then 'search'
       when r like '%youtube.%' then 'youtube'
       when s in ('chatgpt.com', 'gemini', 'perplexity') or r ~ '(chatgpt|gemini|perplexity)' then 'ai_assistant'
       when r = '' or r like '%carboncraft.in%' then 'direct'
       else 'other' end"""
SOURCES_WEB_SQL = f"""
with first as (
  select distinct on (session_id) session_id, created_at, event,
         lower(coalesce(utm_source, '')) s, lower(coalesce(utm_medium, '')) m, lower(coalesce(referrer, '')) r
  from website_events
  where created_at >= (date_trunc('day', now() at time zone 'Asia/Kolkata') - interval '36 days') at time zone 'Asia/Kolkata'
    and coalesce(session_id, '') <> '' and brand_id = '11111111-1111-1111-1111-111111111111'
  order by session_id, created_at),
c as (select (created_at at time zone 'Asia/Kolkata')::date d, {_SRC_CASE} src from first)
select d::text d, 'web:' || src src, count(*) n from c where src is not null group by 1, 2"""
SOURCES_CONV_SQL = """
select (c.started_at at time zone 'Asia/Kolkata')::date::text d,
       case when c.first_ad_source is not null then 'chat:ads_ctwa' else 'chat:' || c.channel::text || '_new' end src, count(*) n
from conversations c
where c.started_at >= (date_trunc('day', now() at time zone 'Asia/Kolkata') - interval '36 days') at time zone 'Asia/Kolkata'
group by 1, 2"""


def p_owed(ctx):
    rows = ctx.db.rows(OWED_SQL)
    old = [r for r in rows if r['old']]
    if not old:
        return Result(False)
    text = 'Owed items by owner (open / older than %dd / closed in 24h): ' % T['owed_old_days'] + '; '.join(
        f"{r['owner']} {r['open']}/{r['old']}/{r['closed_24h']}" for r in rows) + '.'
    return Result(True, text, level='aging', items=[], metrics={r['owner']: r['old'] for r in rows})


OWED_SQL = """
select owner, count(*) filter (where status = 'open') open,
  count(*) filter (where status = 'open' and created_at < now() - interval '7 days') old,
  count(*) filter (where closed_at > now() - interval '24 hours') closed_24h
from customer_pilot_tasks where owner is not null group by owner order by 2 desc"""


def p_disk(ctx):
    du = shutil.disk_usage(ctx.env.get('SENTINELS_DISK_PATH', '/'))
    pct = round(100 * du.used / (du.used + du.free), 1)  # what df shows (reserved blocks excluded)
    level = disk_level(pct)
    if not level:
        return Result(False, metrics={'pct': pct})
    text = f'Disk / at {pct}% ({du.free / 2**30:.0f} GB free). Prune old base-*/rel-* images (keep last 3 releases) and the watchdog metrics table.'
    return Result(True, text, level=level, items=[], metrics={'pct': pct})


def p_db(ctx):
    r = ctx.db.rows(DB_SQL)[0]
    db_gb, wd_gb, wd_days = r['db'] / 2**30, r['wd'] / 2**30, r['wd_age_days'] or 0
    if wd_days <= T['watchdog_keep_days'] and db_gb < T['db_gb']:
        return Result(False, metrics={'db_gb': round(db_gb, 2)})
    text = (f"DB {db_gb:.1f} GB; watchdog_health_metrics {wd_gb:.1f} GB on disk, ~{r['wd_rows'] / 1e6:.1f}M rows, oldest {wd_days} days "
            f"(keep {T['watchdog_keep_days']}). After pruning, VACUUM returns the space to Postgres, not to the disk.")
    return Result(True, text, level='bloat', items=[], metrics={'db_gb': round(db_gb, 2), 'wd_gb': round(wd_gb, 2), 'wd_days': wd_days})


DB_SQL = """
select pg_database_size(current_database()) db, pg_total_relation_size('watchdog_health_metrics') wd,
  (select reltuples::bigint from pg_class where relname = 'watchdog_health_metrics') wd_rows,
  (select extract(day from now() - min(recorded_at))::int from watchdog_health_metrics) wd_age_days"""


def p_code(ctx):
    repo = ctx.repo
    dirty = [l for l in ctx.sh(['git', '-C', repo, '--no-optional-locks', 'status', '--porcelain', '--', 'backend', 'customer-pilot']).splitlines() if l.strip()]
    # running backend image: git blob ids of app/**/*.py, computed inside the container (read-only)
    script = ("import hashlib,pathlib\n"
              "for p in sorted(pathlib.Path('app').rglob('*.py')):\n"
              "  d=p.read_bytes(); print(hashlib.sha1(b'blob %d\\0'%len(d)+d).hexdigest(), p)\n")
    running = [l.split(' ', 1) for l in ctx.sh(['docker', 'exec', '-w', '/app', 'carboncraft_backend', 'python', '-c', script]).splitlines() if ' ' in l]
    head = {}
    for line in ctx.sh(['git', '-C', repo, 'ls-tree', '-r', 'HEAD', '--', 'backend/app', 'customer-pilot']).splitlines():
        meta, path = line.split('\t', 1)
        head[path] = meta.split()[2]
    # files HEAD does not have (e.g. a stray app/app/ copy in the image) only matter if committed nowhere
    differs = [p for sha, p in running if 'backend/' + p in head and head['backend/' + p] != sha]
    missing = []
    if running:
        check = ctx.sh(['git', '-C', repo, 'cat-file', '--batch-check'], stdin='\n'.join(sha for sha, _ in running) + '\n')
        absent = {l.split()[0] for l in check.splitlines() if l.endswith(' missing')}
        missing = [p for sha, p in running if sha in absent]
    workers = []
    for d, names in (('/usr/local/lib/carboncraft-pilot', ('worker.py', 'design_worker.py', 'runtime_health.py')),):
        for n in names:
            try:
                sha = git_blob_sha(Path(d, n).read_bytes())
            except OSError:
                continue
            if head.get('customer-pilot/' + n) != sha:
                workers.append(n)
    if not (dirty or differs or missing or workers):
        return Result(False)
    parts = []
    if missing:
        parts.append(f'{len(missing)} running backend files are committed nowhere (lost on the next rebuild): ' + ', '.join(missing[:5]))
    if differs:
        parts.append(f'{len(differs)} running backend files differ from HEAD (' + ', '.join(differs[:4]) + ')')
    if dirty:
        parts.append(f'{len(dirty)} uncommitted paths under backend/ or customer-pilot/ in {repo}')
    if workers:
        parts.append('deployed pilot worker differs from HEAD: ' + ', '.join(workers))
    items = [f'live:{p}' for p in missing] + [f'worker:{w}' for w in workers] + (['dirty'] if dirty else []) + (['differs'] if differs else [])
    return Result(True, '; '.join(parts) + '.', level='live_uncommitted' if missing else 'drift', items=items,
                  severity='page' if missing else 'digest', metrics={'dirty': len(dirty), 'differs': len(differs), 'missing': len(missing)})


def p_worker(ctx):
    down = [u for u in ('carboncraft-pilot', 'carboncraft-pilot-design')
            if ctx.sh(['systemctl', 'is-active', u], check=False).strip() != 'active']
    r = ctx.db.rows(WORKER_SQL)[0]
    quiet = (in_hours(ctx.now.astimezone(IST)) and r['inbound_30m'] > 0
             and (r['last_chat_age_s'] is None or r['last_chat_age_s'] > T['worker_quiet_min'] * 60))
    if not down and not quiet:
        return Result(False)
    parts = []
    if down:
        parts.append('service not active: ' + ', '.join(down))
    if quiet:
        parts.append(f"no chat inference for {age(r['last_chat_age_s'] or 0)} while {r['inbound_30m']} customer messages arrived in 30 min")
    return Result(True, 'Pilot worker: ' + '; '.join(parts) + '.', level='service_down' if down else 'no_inference',
                  items=down + (['no_inference'] if quiet else []))


WORKER_SQL = """
select (select extract(epoch from now() - max(created_at))::bigint from customer_pilot_inference_attempts
          where workload = 'chat' and created_at > now() - interval '1 day') last_chat_age_s,
  (select count(*) from messages m join conversations c on c.id = m.conversation_id
     where m.created_at > now() - interval '30 minutes' and m.sender_type::text = 'customer' and c.channel::text = 'whatsapp') inbound_30m"""


def p_design(ctx):
    rows = ctx.db.rows(DESIGN_SQL)
    failed = sum(r['n'] for r in rows if r['status'] == 'failed')
    sent = sum(r['n'] for r in rows if r['status'] == 'sent')
    if not design_eval(failed, sent):
        return Result(False)
    errs = sorted({r['error'] for r in rows if r['status'] == 'failed'})
    text = (f"Design worker: {failed} of {failed + sent} preview jobs failed in the last {T['design_window_min']} min ("
            + ', '.join(f"{r['error']} {r['n']}" for r in rows if r['status'] == 'failed') + ').')
    return Result(True, text, level='failing', items=errs)


DESIGN_SQL = """
select status, coalesce(error, '-') error, count(*) n from customer_pilot_design_jobs
where created_at > now() - interval '60 minutes' and status in ('sent', 'failed') group by 1, 2"""


PROBES = [
    Probe('pickup_stuck', 'page', 15, 'ops (Shiprocket panel login)',
          'Log into the Shiprocket seller panel, clear the busy OTP reservation, then rebook; tell waiting customers.',
          'confirmed order pickup intent not booked/collected after 2 h', PICKUP_SQL, p_pickup),
    Probe('backup_offsite', 'page', 15, 'engineering',
          'Free space on the offsite host (or add a second target) and run scripts/backup-offsite.sh by hand; check backup-offsite.log.',
          'last "[SUCCESS] Offsite sync complete" older than 6 h, or newest local hourly backup older than 3 h',
          'tail of /opt/carboncraft/logs/backup-offsite.log; mtime of /opt/carboncraft/backups/hourly/*', p_backup),
    Probe('money_disputes', 'page', 5, 'founder (father\'s queue)',
          'Open the desk money lane: answer each dispute customer and close or reassign each payment_review task.',
          "any 'not_received' approval on a live order, or an open payment_review owned by father/nobody", MONEY_SQL, p_money,
          levels=('money_task', 'dispute')),
    Probe('qr_no_screenshot', 'digest', 60, 'sales (Sayali)',
          'Daily: pick the QRs from yesterday and send one human check-in each (follow-ups are off).',
          'pending direct-QR payment >24 h old, last 30 days, no proof attachment or capture', QR_SQL, p_qr),
    Probe('codex_quota', 'page', 5, 'engineering (governor)',
          'Apply the J2 rule: owner_brain.percent to 0 above the stop line; stop other use of the account; restore after reset.',
          f"used >= {T['quota_stop_line']}% with > {T['quota_stop_days_left']} days left and owner share > 0; forecast >= 100% before reset; >= {T['quota_exhausted']}%; no snapshot in {T['quota_snapshot_stale_min']} min",
          QUOTA_SQL, p_quota, levels=('stale', 'stop_line', 'will_exhaust', 'exhausted')),
    Probe('runtime_health', 'page', 5, 'engineering',
          'Check carboncraft-pilot journal and /var/lib/carboncraft-pilot/subscription-health.json; a false usage_limit trip clears itself after the cooldown.',
          f"state != ready, heartbeat > {T['runtime_stale_s']}s, >= {T['fleet_flip_sessions']} sessions to legacy or >= {T['staff_review_events']} staff-review blocks in 15 min",
          RUNTIME_SQL, p_runtime, levels=('staff_review', 'fleet_flip', 'stale', 'not_ready')),
    Probe('stuck_chats', 'page', 5, 'sales (Sayali)',
          'Open the Mira desk stuck lane and take the chat, or hand it back to Mira.',
          'intent_unowned > 0 in 3 consecutive stuck_snapshot lines (15 min), or >= 3 unanswered; no snapshot in 20 min',
          'docker logs --since 20m carboncraft_queue_worker | stuck_snapshot', p_stuck,
          levels=('unanswered', 'intent_unowned', 'snapshot_missing')),
    Probe('lead_source_down', 'page', 60, 'founder (growth)',
          'Check what changed for that source yesterday (ad paused, link removed, tracking broken) and fix or confirm it is deliberate.',
          'yesterday < 50% of both the 7-day mean and the same-weekday 4-week mean (baseline >= 10/day), or <= 10% of the old 28-day mean for 3 days',
          SOURCES_WEB_SQL + '\n-- and --\n' + SOURCES_CONV_SQL, p_sources, repage_hours=None),
    Probe('owed_aging', 'digest', 60, 'founder (team)',
          'Daily: each owner closes or reassigns items older than 7 days; nothing closes order_ready/design_review but a Done tap.',
          'any open owed item older than 7 days', OWED_SQL, p_owed),
    Probe('disk', 'page', 5, 'engineering',
          'docker image prune of old base-*/rel-* (keep last 3), then prune watchdog_health_metrics to 30 days.',
          f"/ used >= {T['disk_page_pct']}% (critical {T['disk_critical_pct']}%)", 'shutil.disk_usage("/")', p_disk,
          levels=('disk_high', 'disk_critical'), repage_hours=24),
    Probe('db_bloat', 'digest', 60, 'engineering',
          'Delete watchdog_health_metrics rows older than 30 days in batches (metrics_retention_days is never applied).',
          f"oldest watchdog_health_metrics row > {T['watchdog_keep_days']} days, or DB >= {T['db_gb']} GB", DB_SQL, p_db),
    Probe('code_drift', 'digest', 60, 'engineering',
          'Commit the running code (git add/commit in /opt/carboncraft) before any rebuild; release or revert the drift.',
          'running backend file content in no git object (page); dirty tree / image != HEAD / worker != HEAD (digest)',
          'git status --porcelain; docker exec carboncraft_backend (blob ids of app/**/*.py); git cat-file --batch-check', p_code),
    Probe('pilot_worker', 'page', 5, 'engineering',
          'systemctl status carboncraft-pilot / -design and journalctl -u carboncraft-pilot -n 50; the orchestrator restarts.',
          f"unit not active; or 09-23 IST, customer messages in 30 min and no chat inference for {T['worker_quiet_min']} min",
          'systemctl is-active carboncraft-pilot carboncraft-pilot-design; ' + WORKER_SQL, p_worker,
          levels=('no_inference', 'service_down')),
    Probe('design_failures', 'page', 5, 'engineering',
          'journalctl -u carboncraft-pilot-design -n 80; design_tool_unavailable is upstream image generation: wait, previews degrade to text.',
          f">= {T['design_min_failed']} failed and >= {int(T['design_fail_rate'] * 100)}% of preview jobs in {T['design_window_min']} min",
          DESIGN_SQL, p_design),
]
