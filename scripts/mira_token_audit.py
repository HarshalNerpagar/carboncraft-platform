#!/usr/bin/env python3
"""Where do Mira's inference tokens go with no customer value? Read-only; prints markdown tables.

    python3 scripts/mira_token_audit.py --from 2026-10-19 --to 2026-11-01 [--jobs DIR --results DIR]

Database part: customer_pilot_inference_attempts joined to runs (read-only, counts and token totals
only). Prompt part (optional): section sizes of the replay jobs built by scripts/mira_replay_build.py,
calibrated against the token counts the replay runs measured.
"""
import argparse
import json
import os
import statistics
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mira_weekly_review import CLOSING_ACK, IST, AsyncpgDb, PsqlDb, fmt, pct, table  # noqa: E402

ATT = """
with att as (
  select a.id, a.run_id, a.workload, a.outcome, a.created_at,
    coalesce((a.metrics->>'input_tokens')::bigint, 0) as i, coalesce((a.metrics->>'cached_input_tokens')::bigint, 0) as c,
    coalesce((a.metrics->>'output_tokens')::bigint, 0) as o, coalesce((a.metrics->>'reasoning_output_tokens')::bigint, 0) as rs,
    (a.metrics ? 'input_tokens') as reported,
    r.status as rs_status, r.error as r_error, r.proposal as prop, r.message_id,
    row_number() over (partition by a.run_id, a.workload order by a.created_at desc) as rn_from_last,
    count(*) over (partition by a.run_id, a.workload) as n_for_run
  from customer_pilot_inference_attempts a left join customer_pilot_runs r on r.id = a.run_id
  where a.created_at >= {a} and a.created_at < {b})
"""


def category_sql(a, b):
    return ATT.format(a=a, b=b) + f"""
select case
   when w.workload not in ('chat', 'founder') then 'other workload: ' || w.workload
   when w.rs_status = 'cancelled' and w.r_error = 'newer_inbound' then 'chat: cancelled, superseded by a newer customer message'
   when w.rs_status = 'cancelled' then 'chat: cancelled, ' || coalesce(w.r_error, 'no code')
   when w.rs_status = 'no_reply' and lower(btrim(m.content)) ~ '{CLOSING_ACK}' then 'chat: silent turn on a bare ok/thanks'
   when w.rs_status = 'no_reply' then 'chat: other silent turn'
   when w.rs_status in ('failed', 'unknown') then 'chat: failed run, ' || coalesce(w.r_error, 'no code')
   when w.n_for_run > 1 and w.rn_from_last > 1 then 'chat: earlier attempt of a retried run'
   when w.rs_status = 'sent' then 'chat: reply sent'
   else 'chat: other (' || coalesce(w.rs_status, 'no run') || ')' end as kind,
  count(*) as attempts, sum(w.i) as input, sum(w.c) as cached, sum(w.o) as output, sum(w.rs) as reasoning,
  count(*) filter (where not w.reported) as unreported
from att w left join messages m on m.id = w.message_id group by 1 order by input desc"""


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--from', dest='start', required=True)
    parser.add_argument('--to', dest='end', required=True)
    parser.add_argument('--via', choices=('psql', 'asyncpg'), default='psql')
    parser.add_argument('--jobs', help='directory with jobs-base.jsonl / jobs-owner.jsonl')
    parser.add_argument('--results', help='directory with results-base.jsonl / results-owner.jsonl')
    args = parser.parse_args()
    start = datetime.combine(date.fromisoformat(args.start), datetime.min.time(), IST)
    end = datetime.combine(date.fromisoformat(args.end) + timedelta(days=1), datetime.min.time(), IST)
    a, b = (t.astimezone(tz=__import__('datetime').timezone.utc).strftime("'%Y-%m-%d %H:%M:%S+00'") for t in (start, end))
    db = PsqlDb() if args.via == 'psql' else AsyncpgDb()
    print(f'## Database: window {args.start} to {args.end} IST\n')

    rows = db.rows(ATT.format(a=a, b=b) + """
select workload, count(*) as attempts, sum(i) as input, sum(c) as cached, sum(o) as output, sum(rs) as reasoning,
  count(*) filter (where not reported) as unreported from att group by 1 order by input desc""")
    total_in = sum(r['input'] or 0 for r in rows) or 1
    print('### Tokens by workload\n')
    print(table(['workload', 'attempts', 'input', 'cached', 'cached share', 'uncached input', 'output', 'reasoning', 'no tokens reported', 'share of all input'],
                [[r['workload'], fmt(r['attempts']), fmt(r['input']), fmt(r['cached']), pct(r['cached'], r['input']), fmt((r['input'] or 0) - (r['cached'] or 0)),
                  fmt(r['output']), fmt(r['reasoning']), fmt(r['unreported']), pct(r['input'], total_in)] for r in rows]))

    cats = db.rows(category_sql(a, b))
    print('\n### Where chat tokens went, by what happened to the run\n')
    print(table(['kind', 'attempts', 'input', 'cached', 'uncached input', 'output', 'reasoning', 'no tokens reported', 'share of all input', 'share of all uncached'],
                [[r['kind'], fmt(r['attempts']), fmt(r['input']), fmt(r['cached']), fmt((r['input'] or 0) - (r['cached'] or 0)), fmt(r['output']), fmt(r['reasoning']),
                  fmt(r['unreported']), pct(r['input'], total_in), pct((r['input'] or 0) - (r['cached'] or 0), sum((x['input'] or 0) - (x['cached'] or 0) for x in cats) or 1)] for r in cats]))

    codes = db.rows(f"""select x->>'code' as code, coalesce(x->'metrics'->>'validation_reason', '-') as validation_reason, r.status as final_status, count(*) as n,
        coalesce(sum((x->'metrics'->>'input_tokens')::bigint), 0) as reported_input
      from customer_pilot_runs r, jsonb_array_elements(r.proposal->'_recovery'->'failures') x
      where r.created_at >= {a} and r.created_at < {b} group by 1, 2, 3 order by n desc""")
    chat = [r for r in rows if r['workload'] == 'chat']
    avg_in = (chat[0]['input'] / chat[0]['attempts']) if chat and chat[0]['attempts'] else 0
    print('\n### Retried or failed attempts by error code (from the run\'s recovery record)\n')
    print(table(['code', 'validation_reason', 'run ended as', 'attempts', 'input tokens reported', 'estimated waste at average attempt size'],
                [[r['code'], r['validation_reason'], r['final_status'], fmt(r['n']), fmt(r['reported_input']), fmt(0 if r['reported_input'] else r['n'] * avg_in)] for r in codes]))
    print(f'\nAverage chat attempt: {avg_in:,.0f} input tokens. A timed-out attempt reports no tokens, so its waste is estimated at that average.')

    fu = db.rows(ATT.format(a=a, b=b) + """
select coalesce(prop->'_followup_decision'->>'decision', case when rs_status = 'sent' then 'send' else 'none (' || coalesce(rs_status, 'no run') || ')' end) as decision,
  coalesce(rs_status, '-') as run_status, count(*) as attempts, sum(i) as input, sum(c) as cached, sum(o) as output
from att where workload = 'followup' group by 1, 2 order by input desc""")
    print('\n### Follow-up inference by what the model decided\n')
    print(table(['decision', 'run status', 'attempts', 'input', 'cached', 'output'], [[r['decision'], r['run_status'], fmt(r['attempts']), fmt(r['input']), fmt(r['cached']), fmt(r['output'])] for r in fu]))

    hours = db.rows(ATT.format(a=a, b=b) + """
select extract(hour from created_at at time zone 'Asia/Kolkata')::int as hour, count(*) as attempts, sum(i) as input, sum(c) as cached
from att where workload = 'chat' group by 1 order by 1""")
    print('\n### Cached share of chat input by IST hour (the cache goes cold when traffic is thin)\n')
    print(table(['IST hour', 'attempts', 'input', 'cached share'], [[r['hour'], fmt(r['attempts']), fmt(r['input']), pct(r['cached'], r['input'])] for r in hours]))

    if args.jobs:
        print('\n## Prompt sections (replay jobs built from real moments)\n')
        sections(Path(args.jobs), Path(args.results) if args.results else None)


def pctile(values, q):
    values = sorted(values)
    return values[min(len(values) - 1, int(q * len(values)))] if values else 0


def sections(jobs_dir, results_dir):
    for brain in ('base', 'owner'):
        path = jobs_dir / f'jobs-{brain}.jsonl'
        if not path.exists():
            continue
        jobs = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]
        keys = defaultdict(list)
        for job in jobs:
            for k, v in job['_replay']['context_keys_bytes'].items():
                keys[k].append(v)
        ctx = [job['_replay']['context_bytes'] for job in jobs]
        # calibrate tokens per byte and the fixed overhead from measured calls
        slope = intercept = None
        measured = {}
        if results_dir and (results_dir / f'results-{brain}.jsonl').exists():
            by_id = {j['id']: j for j in jobs}
            pts = []
            for line in (results_dir / f'results-{brain}.jsonl').read_text(encoding='utf-8').splitlines():
                r = json.loads(line)
                m = r.get('metrics') or {}
                if r['id'] in by_id and m.get('input_tokens'):
                    j = by_id[r['id']]['_replay']
                    pts.append((j['policy_bytes'] + j['context_bytes'], m['input_tokens'], m.get('cached_input_tokens', 0), j['context_bytes']))
            if len(pts) > 5:
                xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                mx, my = statistics.mean(xs), statistics.mean(ys)
                slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
                intercept = my - slope * mx
                measured = {'calls': len(pts), 'mean_input': my, 'mean_cached': statistics.mean(p[2] for p in pts), 'mean_uncached': statistics.mean(p[1] - p[2] for p in pts)}
        print(f'### {brain} brain ({len(jobs)} jobs): policy {jobs[0]["_replay"]["policy_bytes"]:,} bytes (developer instructions), context median {statistics.median(ctx):,.0f} bytes, p90 {pctile(ctx, 0.9):,.0f}')
        if slope:
            print(f'\nCalibration from {measured["calls"]} measured calls: input_tokens = {intercept:,.0f} + {slope:.3f} x (policy + context bytes). '
                  f'Mean input {measured["mean_input"]:,.0f}, cached {measured["mean_cached"]:,.0f}, uncached {measured["mean_uncached"]:,.0f}.')
        mean_ctx_tokens = (slope or 0.27) * statistics.mean(ctx)
        rows = []
        for k, v in sorted(keys.items(), key=lambda kv: -statistics.mean(kv[1])):
            mean = sum(v) / len(jobs)
            filled = sum(1 for x in v if x > 5)  # {} [] null and false are the empty forms
            rows.append([k, f'{filled}/{len(jobs)}', f'{mean:,.0f}', f'{statistics.median(v):,.0f}', f'{pctile(v, 0.9):,.0f}', f'{100 * mean / statistics.mean(ctx):.1f} %',
                         f'{(slope or 0.27) * mean:,.0f}'])
        print('\n' + table(['context section', 'present', 'mean bytes', 'median', 'p90', 'share of context', 'approx tokens per call'], rows[:14]))
        if measured:
            print(f'\nContext is always uncached (it differs every call): about {mean_ctx_tokens:,.0f} tokens, i.e. {100 * mean_ctx_tokens / measured["mean_uncached"]:.0f} % of the {measured["mean_uncached"]:,.0f} uncached input tokens measured per call in the replay; the rest is stable prefix that missed the cache.')
        print()


if __name__ == '__main__':
    main()
