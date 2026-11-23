#!/usr/bin/env python3
"""CarbonCraft nightly lost-sale autopsy (council workstream J). Stdlib only.

    python3 autopsy.py run                               # what the timer runs (adds --write-candidates)
    python3 autopsy.py run --date 2026-11-22 --limit 5   # one night, report only, nothing written to the DB
    python3 autopsy.py run --date 2026-11-22 --extract-only   # masked bundle only, no model calls

`run` starts as root and does three steps:
  1. extract (root): read-only SQL through `docker exec carboncraft_postgres psql`, masked bundle ->
     runs/<date>/bundle.json (root:carboncraft-autopsy 0640); alias -> ids map -> private/<date>.json (root 0600).
  2. analyse (drops to carboncraft-autopsy: no docker group, no DB, HOME=state/home): `claude -p` per chat
     (sonnet) and once for the night (opus), no tools, JSON schema -> runs/<date>/analysis.json.
     The OAuth token is read by root from /etc/carboncraft/claude-autopsy.env and handed only to this child.
  3. publish (root): reports/<date>.md + .json, the candidate check (always, read-only) and, only with
     --write-candidates, at most 2 candidates through the backend's lessons service; latest.txt for the digest.
"""
import argparse
import fcntl
import json
import os
import pwd
import subprocess
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analyst  # noqa: E402
import extract  # noqa: E402

STATE = Path(os.environ.get('AUTOPSY_STATE_DIR', '/var/lib/carboncraft-autopsy'))
TOKEN_FILE = '/etc/carboncraft/claude-autopsy.env'
USER = 'carboncraft-autopsy'
REPO = os.environ.get('AUTOPSY_REPO', '/opt/carboncraft')
BACKEND = 'carboncraft_backend'
KEEP_RUN_DAYS, KEEP_REPORT_DAYS = 14, 120
CAUSE_ORDER = list(analyst.CAUSES)
IST = extract.IST


def paths(day):
    d = day.isoformat()
    return {'run': STATE / 'runs' / d, 'bundle': STATE / 'runs' / d / 'bundle.json', 'analysis': STATE / 'runs' / d / 'analysis.json',
            'private': STATE / 'private' / f'{d}.json', 'md': STATE / 'reports' / f'{d}.md', 'json': STATE / 'reports' / f'{d}.json',
            'latest': STATE / 'latest.txt', 'home': STATE / 'home'}


def write_json(path, value, mode=0o640, group=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=1, default=str))
    os.chmod(tmp, mode)
    if group is not None and os.geteuid() == 0:
        os.chown(tmp, 0, group)
    os.replace(tmp, path)


def read_token(path=TOKEN_FILE):
    for line in Path(path).read_text().splitlines():
        line = line.strip()
        if line.startswith('export '):
            line = line[7:]
        if line.startswith('CLAUDE_CODE_OAUTH_TOKEN='):
            return line.split('=', 1)[1].strip().strip('"').strip("'")
    raise SystemExit(f'autopsy: no CLAUDE_CODE_OAUTH_TOKEN in {path}')


# ---------------------------------------------------------------- report

def leak_table(bundle, diagnoses):
    """{cause: {'owner': n, 'base': n, 'total': n, 'rupees': quote value at stake}} over analysed lost chats."""
    brains = {c['alias']: c for c in bundle['chats']}
    table = {}
    for d in diagnoses:
        if d.get('outcome') != 'lost' or 'error' in d:
            continue
        chat = brains[d['alias']]
        row = table.setdefault(d['primary_cause'], {'owner': 0, 'base': 0, 'total': 0, 'rupees': 0})
        row[chat['brain'] if chat['brain'] in ('owner', 'base') else 'base'] += 1
        row['total'] += 1
        row['rupees'] += chat.get('last_quote_rupees') or 0
    return dict(sorted(table.items(), key=lambda kv: (-kv[1]['total'], -kv[1]['rupees'], CAUSE_ORDER.index(kv[0]))))


def tally(diagnoses, key):
    out = {}
    for d in diagnoses:
        if d.get('outcome') == 'lost' and 'error' not in d:
            out[d[key]] = out.get(d[key], 0) + 1
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))


def usage(analysis):
    calls = [m for d in analysis.get('diagnoses', []) for m in d.get('_calls', [])] + list((analysis.get('night') or {}).get('_calls', []))
    models = {}
    for m in calls:
        for name, u in (m.get('model_usage') or {}).items():
            row = models.setdefault(name, {'calls': 0, 'input': 0, 'cache_read': 0, 'cache_write': 0, 'output': 0, 'list_usd': 0.0})
            row['calls'] += 1
            row['input'] += u.get('inputTokens') or 0
            row['cache_read'] += u.get('cacheReadInputTokens') or 0
            row['cache_write'] += u.get('cacheCreationInputTokens') or 0
            row['output'] += u.get('outputTokens') or 0
            row['list_usd'] += u.get('costUSD') or 0
    return {'calls': len(calls), 'seconds': round(sum((m.get('duration_ms') or 0) for m in calls) / 1000), 'models': models}


def fmt_rs(n):
    return f'Rs {n:,.0f}' if n else '-'


def build_report(day, bundle, private, stats, analysis, candidates, args):
    diagnoses = analysis.get('diagnoses', [])
    night = analysis.get('night') or {}
    table = leak_table(bundle, diagnoses)
    lost_ok = [d for d in diagnoses if d.get('outcome') == 'lost' and 'error' not in d]
    chats = []
    for d in diagnoses:
        c = next(x for x in bundle['chats'] if x['alias'] == d['alias'])
        chats.append({'alias': d['alias'], 'conversation': private.get(d['alias'], {}).get('conversation_id', '')[:8],
                      'outcome': d['outcome'], 'brain': c['brain'], 'lead_source': c['lead_source'],
                      'events': c['events_in_window'], 'last_quote_rupees': c.get('last_quote_rupees'),
                      'paid_rupees': c.get('paid_rupees'),
                      **{k: v for k, v in d.items() if not k.startswith('_') and k not in ('alias', 'outcome')}})
    return {
        'date': day.isoformat(), 'generated_at': datetime.now(IST).isoformat(timespec='seconds'),
        'window_ist': bundle.get('window_ist'), 'payments_checked_until': bundle.get('cutoff'),
        'options': {'limit': args.limit, 'controls': args.controls, 'write_candidates': bool(args.write_candidates)},
        'counts': {**stats, 'lost_analysed': len(lost_ok),
                   'controls_analysed': sum(1 for d in diagnoses if d.get('outcome') == 'paid_control' and 'error' not in d),
                   'unanalysed': sum(1 for d in diagnoses if 'error' in d),
                   'rupees_at_stake': sum(r['rupees'] for r in table.values())},
        'stopped': analysis.get('stopped', ''),
        'leak_table': table, 'stages': tally(diagnoses, 'stage_lost'), 'fix_types': tally(diagnoses, 'fix_type'),
        'night': {k: v for k, v in night.items() if not k.startswith('_') and k != 'candidates'},
        'candidates': candidates, 'chats': chats, 'usage': usage(analysis),
    }


def render_md(r):
    c = r['counts']
    out = [f"# Lost-sale autopsy, {r['date']} (IST)", '',
           f"Generated {r['generated_at']}. Payments checked until {r['payments_checked_until']}. "
           f"Intent chats {c['intent_chats']}, paid {c['paid_intent_chats']}, lost {c['lost_found']} "
           f"(analysed {c['lost_analysed']}{', capped by --limit' if c['lost_picked'] < c['lost_found'] else ''}); "
           f"paid controls {c['controls_analysed']}; unanalysed {c['unanalysed']}.", '']
    if r['stopped']:
        out += [f"**Stopped early:** {r['stopped']}", '']
    if r['night'].get('summary'):
        out += ['## Summary', '', r['night']['summary'], '']
    elif r['night'].get('error'):
        out += ['## Summary', '', f"Night call failed: {r['night']['error']}", '']
    out += ['## Leak table (primary cause x brain, lost chats)', '', '| cause | owner | base | total | quote value at stake |',
            '|---|---:|---:|---:|---:|']
    for cause, row in r['leak_table'].items():
        out.append(f"| {cause} | {row['owner']} | {row['base']} | {row['total']} | {fmt_rs(row['rupees'])} |")
    out.append(f"| **all** | {sum(x['owner'] for x in r['leak_table'].values())} | {sum(x['base'] for x in r['leak_table'].values())} | "
               f"{sum(x['total'] for x in r['leak_table'].values())} | {fmt_rs(c['rupees_at_stake'])} |")
    out += ['', 'Quote value = the last quote total sent in each lost chat (not margin, not a forecast).', '',
            'Stage lost: ' + (', '.join(f'{k} {v}' for k, v in r['stages'].items()) or '-'),
            'Fix type: ' + (', '.join(f'{k} {v}' for k, v in r['fix_types'].items()) or '-'), '']
    out += ['## Candidate lessons', '']
    if not r['candidates']:
        out += ['None tonight.', '']
    for i, cand in enumerate(r['candidates'], 1):
        status = ('stored as candidate ' + str(cand.get('id') or '')) if cand.get('stored') else \
            (f"refused: {cand['refused']}" if cand.get('refused') else ('passes the backend checks (not written: no --write-candidates)'
                                                                       if cand.get('backend_ok') else 'not checked'))
        out += [f"### {i}. {cand['cause']} ({', '.join(cand['case_aliases'])}): {status}", '',
                f"- When: {cand['situation']}", f"- Lesson: {cand['lesson']}", f"- Stages: {', '.join(cand['stages']) or '-'}",
                f"- Evidence: {cand['evidence']}", f"- Counterexample: {cand['counterexample']}",
                f"- Evaluation scenario: {cand['evaluation_scenario']}", f"- Coverage check: {cand['coverage_check']}", '']
    for key, title in (('patterns', 'Patterns'), ('fact_gaps', 'Fact gaps'), ('code_issues', 'Code issues'),
                       ('founder_questions', 'Founder questions')):
        items = r['night'].get(key) or []
        if items:
            out += [f'## {title}', '']
            out += [f"- {p['cause']} ({', '.join(p['aliases'])}): {p['description']}" if isinstance(p, dict) else f'- {p}' for p in items]
            out.append('')
    out += ['## Chats', '']
    for ch in r['chats']:
        head = f"### {ch['alias']} ({ch['conversation']}) {ch['outcome']}, {ch['brain']} brain, {ch['lead_source']}"
        ev = ', '.join(k for k, v in ch['events'].items() if v) or '-'
        money = fmt_rs(ch['last_quote_rupees']) if ch['outcome'] == 'lost' else ('paid ' + fmt_rs(ch['paid_rupees']))
        out += [head, '', f'Events: {ev}. Quote: {money}.']
        if ch.get('error'):
            out += [f"Not analysed: {ch['error']}", '']
            continue
        if ch['outcome'] == 'lost':
            sec = f" (+ {', '.join(ch['secondary_causes'])})" if ch.get('secondary_causes') else ''
            out.append(f"Lost at **{ch['stage_lost']}**, cause **{ch['primary_cause']}**{sec}, fix {ch['fix_type']}, "
                       f"confidence {ch['confidence']}.")
        out += [f"- {e['who']}: \"{e['quote']}\"" for e in ch.get('evidence', [])]
        if ch.get('should_have'):
            out.append(f"Should have: {ch['should_have']}")
        if ch.get('lesson_hint'):
            out.append(f"Lesson hint: {ch['lesson_hint']}")
        if ch.get('what_worked'):
            out.append(f"What worked: {ch['what_worked']}")
        out.append('')
    u = r['usage']
    out += ['## Usage (Claude subscription; list-price equivalent, not billed)', '',
            f"{u['calls']} calls, {u['seconds']} s of model time."]
    for name, m in u['models'].items():
        out.append(f"- {name}: {m['calls']} calls, input {m['input'] + m['cache_read'] + m['cache_write']:,} tokens "
                   f"(cache read {m['cache_read']:,}), output {m['output']:,}, about ${m['list_usd']:.2f} at list price")
    return '\n'.join(out) + '\n'


def latest_line(r, md_path):
    c = r['counts']
    top = ', '.join(f"{k} {v['total']}" for k, v in list(r['leak_table'].items())[:3]) or 'none'
    stored = sum(1 for x in r['candidates'] if x.get('stored'))
    cand = f"{len(r['candidates'])} candidate(s), {stored} stored" if r['options']['write_candidates'] else \
        f"{len(r['candidates'])} candidate(s), not written"
    stop = f"; STOPPED: {r['stopped'][:60]}" if r['stopped'] else ''
    return (f"{r['date']}: {c['lost_analysed']}/{c['lost_found']} lost chats analysed, {c['controls_analysed']} paid controls; "
            f"top leaks {top}; quote value at stake {fmt_rs(c['rupees_at_stake'])}; {cand}{stop}. {md_path}")


# ---------------------------------------------------------------- candidates (root, via the backend container)

def backend_candidates(cands, conversations, report_id, write, runner=subprocess.run):
    """Run ingest_candidates.py inside the backend container -> list of {'key', 'ok', 'stored', 'reason', 'id'}."""
    payload = {'write': bool(write), 'candidates': cands, 'conversations': conversations, 'report_id': report_id}
    script = f"PAYLOAD = json.loads({json.dumps(json.dumps(payload))})\n"
    script = 'import json\n' + script + (HERE / 'ingest_candidates.py').read_text()
    out = runner(['docker', 'exec', '-i', '-w', '/app', BACKEND, 'python', '-'], input=script, capture_output=True,
                 text=True, timeout=180)
    for line in out.stdout.splitlines():
        if line.startswith('AUTOPSY_RESULT '):
            return json.loads(line[len('AUTOPSY_RESULT '):])
    raise RuntimeError(f'backend candidate step failed (rc {out.returncode}): {out.stderr.strip()[-300:]}')


def prepare_candidates(day, bundle, private, analysis, write, runner=subprocess.run):
    night = analysis.get('night') or {}
    raw = night.get('candidates') or []
    out = []
    for i, c in enumerate(raw[:analyst.MAX_CANDIDATES]):
        cand = {**c, 'key': f'k{i}'}
        reason = analyst.local_candidate_check(c, bundle.get('existing_lessons', []))
        if reason:
            cand['refused'] = reason
        out.append(cand)
    todo = [c for c in out if not c.get('refused')]
    if todo:
        aliases = {a for c in todo for a in c['case_aliases']}
        conversations = {a: private[a]['conversation_id'] for a in aliases if a in private}
        try:
            results = {r['key']: r for r in backend_candidates(todo, conversations, f'autopsy-{day.isoformat()}', write, runner)}
        except Exception as e:
            results = {}
            for c in todo:
                c['refused'] = f'backend step failed: {e}'[:200]
        for c in todo:
            r = results.get(c['key'])
            if r is None:
                continue
            c['backend_ok'] = r['ok']
            c['stored'] = r.get('stored', False)
            if r.get('id'):
                c['id'] = r['id']
            if not r['ok']:
                c['refused'] = r.get('reason') or 'refused'
    for c in out:
        c.pop('key', None)
    return out


# ---------------------------------------------------------------- steps

def step_extract(day, args):
    p = paths(day)
    bundle, private, stats = extract.extract(extract.Db(), day, limit=args.limit, controls=args.controls, repo=REPO)
    gid = pwd.getpwnam(USER).pw_gid if os.geteuid() == 0 else None
    p['run'].mkdir(parents=True, exist_ok=True)
    os.chmod(p['run'], 0o750)
    if gid is not None:
        os.chown(p['run'], pwd.getpwnam(USER).pw_uid, gid)
    write_json(p['bundle'], bundle, 0o640, gid)
    (STATE / 'private').mkdir(mode=0o700, exist_ok=True)
    write_json(p['private'], {'private': private, 'stats': stats}, 0o600)
    return bundle, private, stats


def step_analyse_child(day, workers):
    """Runs as carboncraft-autopsy. Token comes in on stdin (never argv, never a file the child can keep)."""
    p = paths(day)
    token = sys.stdin.readline().strip()
    bundle = json.loads(p['bundle'].read_text())
    result = analyst.analyse(bundle, token, str(p['home']), workers=workers)
    write_json(p['analysis'], result, 0o640)


def step_analyse(day, args):
    pw = pwd.getpwnam(USER)
    token = read_token()
    env = {'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8', 'HOME': str(paths(day)['home']),
           'AUTOPSY_STATE_DIR': str(STATE), 'PYTHONDONTWRITEBYTECODE': '1'}
    out = subprocess.run([sys.executable, '-B', str(HERE / 'autopsy.py'), 'analyse-child', '--date', day.isoformat(),
                          '--workers', str(args.workers)], input=token + '\n', text=True, env=env, cwd=str(paths(day)['home']),
                         user=pw.pw_uid, group=pw.pw_gid, extra_groups=[], timeout=3 * 3600)
    if out.returncode:
        raise SystemExit(f'autopsy: analyse step exited {out.returncode}')
    return json.loads(paths(day)['analysis'].read_text())


def step_publish(day, bundle, private, stats, analysis, args):
    p = paths(day)
    if args.write_candidates and p['json'].exists():
        try:
            if any(c.get('stored') for c in json.loads(p['json'].read_text()).get('candidates', [])):
                print('autopsy: candidates for this date were already stored; this run checks only', file=sys.stderr)
                args.write_candidates = False
        except ValueError:
            pass
    candidates = prepare_candidates(day, bundle, private, analysis, args.write_candidates)
    report = build_report(day, bundle, private, stats, analysis, candidates, args)
    write_json(p['json'], report, 0o640)
    p['md'].write_text(render_md(report))
    os.chmod(p['md'], 0o640)
    line = latest_line(report, p['md'])
    p['latest'].write_text(line + '\n')
    os.chmod(p['latest'], 0o644)
    print(line)
    return report


def prune(now=None):
    now = now or time.time()
    for folder, days in ((STATE / 'runs', KEEP_RUN_DAYS), (STATE / 'private', KEEP_RUN_DAYS), (STATE / 'reports', KEEP_REPORT_DAYS)):
        if not folder.is_dir():
            continue
        for item in folder.iterdir():
            if now - item.stat().st_mtime > days * 86400:
                if item.is_dir():
                    for f in item.iterdir():
                        f.unlink()
                    item.rmdir()
                else:
                    item.unlink()


def run(args):
    if os.geteuid() != 0:
        raise SystemExit('autopsy: run must start as root (it drops to carboncraft-autopsy for the model step)')
    day = date.fromisoformat(args.date) if args.date else (datetime.now(IST).date() - timedelta(days=1))
    STATE.mkdir(parents=True, exist_ok=True)
    with open(STATE / '.lock', 'w') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise SystemExit('autopsy: another run holds the lock')
        prune()
        bundle, private, stats = step_extract(day, args)
        print(f"autopsy {day}: {stats}", file=sys.stderr)
        if args.extract_only:
            print(paths(day)['bundle'])
            return
        analysis = step_analyse(day, args) if bundle['chats'] else {'diagnoses': [], 'night': None, 'stopped': ''}
        step_publish(day, bundle, private, stats, analysis, args)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('run')
    r.add_argument('--date', help='IST day to analyse (default: yesterday)')
    r.add_argument('--limit', type=int, default=30, help='max lost chats (default 30)')
    r.add_argument('--controls', type=int, default=5, help='max paid controls (default 5)')
    r.add_argument('--workers', type=int, default=2, help='parallel claude calls (default 2)')
    r.add_argument('--write-candidates', action='store_true', help='store at most 2 candidate lessons (never live)')
    r.add_argument('--extract-only', action='store_true', help='write the masked bundle and stop (no model calls)')
    c = sub.add_parser('analyse-child')
    c.add_argument('--date', required=True)
    c.add_argument('--workers', type=int, default=2)
    args = ap.parse_args(argv)
    if args.cmd == 'run':
        args.limit = max(0, min(args.limit, 30))
        args.controls = max(0, min(args.controls, 5))
        run(args)
    else:
        step_analyse_child(date.fromisoformat(args.date), args.workers)


if __name__ == '__main__':
    main()
