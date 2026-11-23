#!/usr/bin/env python3
"""CarbonCraft sentinels: deterministic jam watchers (no LLM), run on the host every 5 minutes.

    python3 ops/sentinels/sentinels.py --once                  # what the systemd timer runs
    python3 ops/sentinels/sentinels.py --once --dry-run        # print what it would send; state untouched
    python3 ops/sentinels/sentinels.py --once --dry-run --fresh --digest --scoreboard   # everything, as a first run
    python3 ops/sentinels/sentinels.py --list                  # probes, thresholds, queries

Database: SELECT only, inside BEGIN READ ONLY, with default_transaction_read_only=on and a statement
timeout, through `docker exec carboncraft_postgres psql` (the same path as /root/mira2-alarms.sh and
scripts/mira_weekly_review.py). Host commands are read-only (git with --no-optional-locks, systemctl
is-active, docker logs/exec of a hash script, df, a log tail).

State: <state dir>/state.json (flock'd; saved before anything is sent, so at most once).
Notifier: telegram when SENTINELS_TELEGRAM_BOT_TOKEN and SENTINELS_TELEGRAM_CHAT_ID are set, else
file (<state dir>/outbox.log); a telegram failure falls back to the file. Env: /etc/carboncraft/sentinels.env.
Optional SENTINELS_TELEGRAM_THREAD_ID posts into one forum topic (the ops hub's escalations topic).
"""
import argparse
import fcntl
import json
import os
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine  # noqa: E402
import probes as probes_mod  # noqa: E402
import scoreboard  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
ENV_FILE = '/etc/carboncraft/sentinels.env'
DIGEST_AT = (8, 30)      # daily digest, IST
SCOREBOARD_AT = (0, (9, 0))  # Monday 09:00 IST
TG_LIMIT = 3900


def load_env(path=ENV_FILE):
    env = dict(os.environ)
    try:
        for line in Path(path).read_text().splitlines():
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                k, v = line.split('=', 1)
                env.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    except OSError:
        pass
    return env


class Db:
    """Read-only psql in the postgres container. rows(sql) -> list of dicts (same shape as mira_weekly_review.PsqlDb)."""

    def __init__(self, container='carboncraft_postgres', user='carboncraft', dbname='carboncraft_db', timeout_s=25):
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
        text = out.stdout
        start = text.find('[')  # json_agg puts newlines between elements; -q hides BEGIN/SET/ROLLBACK tags
        if start < 0:
            raise RuntimeError('query returned no json')
        return json.loads(text[start:])


class Ctx:
    def __init__(self, db, env, repo, now):
        self.db, self.env, self.repo, self.now = db, env, repo, now

    def sh(self, cmd, stdin=None, merge=False, check=True):
        out = subprocess.run(cmd, input=stdin, capture_output=True, text=True, timeout=60)
        if check and out.returncode:
            raise RuntimeError(f'{cmd[0]} exited {out.returncode}: {out.stderr.strip()[:200]}')
        return out.stdout + (out.stderr if merge else '')


# ---------------------------------------------------------------- notifiers

class FileNotifier:
    name = 'file'

    def __init__(self, path):
        self.path = Path(path)

    def send(self, text):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, 'a') as f:
            f.write(f"----- {datetime.now(IST):%Y-%m-%d %H:%M:%S} IST\n{text}\n")


class StdoutNotifier:
    name = 'dry-run'

    def send(self, text):
        print('=' * 72 + '\n' + text + '\n')


class TelegramNotifier:
    name = 'telegram'

    def __init__(self, token, chat_id, fallback, thread_id=''):
        self.token, self.chat_id, self.fallback = token, chat_id, fallback
        self.thread_id = thread_id  # forum topic (the ops hub's escalations topic); empty = the chat's General

    def send(self, text):
        chunks = [text[i:i + TG_LIMIT] for i in range(0, len(text), TG_LIMIT)] or ['']
        try:
            for chunk in chunks:
                fields = {'chat_id': self.chat_id, 'text': chunk, 'disable_web_page_preview': 'true'}
                if self.thread_id:
                    fields['message_thread_id'] = self.thread_id
                data = urllib.parse.urlencode(fields).encode()
                req = urllib.request.Request(f'https://api.telegram.org/bot{self.token}/sendMessage', data=data)
                with urllib.request.urlopen(req, timeout=15) as resp:
                    if resp.status != 200:
                        raise RuntimeError(f'http {resp.status}')
        except Exception as e:  # never print the token: the URL is not in the message
            print(f'sentinels: telegram send failed ({type(e).__name__}); writing to file', file=sys.stderr)
            self.fallback.send('[telegram failed] ' + text)


def notifier_for(env, kind, state_dir):
    outbox = FileNotifier(Path(state_dir) / 'outbox.log')
    if kind == 'dry-run':
        return StdoutNotifier()
    token, chat = env.get('SENTINELS_TELEGRAM_BOT_TOKEN', ''), env.get('SENTINELS_TELEGRAM_CHAT_ID', '')
    if kind in ('auto', 'telegram') and token and chat:
        return TelegramNotifier(token, chat, outbox, env.get('SENTINELS_TELEGRAM_THREAD_ID', '').strip())
    if kind == 'telegram':
        print('sentinels: telegram not configured; using file', file=sys.stderr)
    return outbox


# ---------------------------------------------------------------- state

def load_state(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return {'probes': {}}


def save_state(path, state):
    tmp = Path(str(path) + '.tmp')
    tmp.write_text(json.dumps(state, indent=1, sort_keys=True, default=str))
    os.replace(tmp, path)


# ---------------------------------------------------------------- messages

HEAD = {'page': '[PAGE]', 'repage': '[STILL OPEN 24h]', 'resolved': '[RESOLVED]', 'error': '[SENTINEL BROKEN]'}


def render(probe, action, st, now):
    if action == 'resolved':
        return (f"{HEAD['resolved']} {probe.id}: cleared after {engine.age(now - (st.get('first_seen') or now))} open"
                f" -- was: {(st.get('last_text') or '')[:160]}")
    if action == 'error':
        return f"{HEAD['error']} {probe.id}: failing for {engine.ERROR_PAGE_AFTER} runs: {st.get('last_error', '')[:200]}"
    since = engine.age(now - (st.get('first_seen') or now))
    return (f"{HEAD[action]} {probe.id} [{st.get('level') or 'firing'}] open {since}\n{st.get('last_text', '')}\n"
            f"Action ({probe.owner}): {probe.runbook}")


AUTOPSY_LATEST = Path('/var/lib/carboncraft-autopsy/latest.txt')  # ops/autopsy writes it nightly at about 02:35 IST


def autopsy_line(now, path=None):
    """The nightly lost-sale autopsy's one-line summary, when it is fresh (36 h). Never raises."""
    path = path or AUTOPSY_LATEST
    try:
        if now - path.stat().st_mtime > 36 * 3600:
            return None
        text = path.read_text().strip().splitlines()
    except OSError:
        return None
    return f'Lost-sale autopsy {text[0][:400]}' if text else None


def digest(state, by_id, now):
    lines = [f"CarbonCraft sentinels daily digest {datetime.fromtimestamp(now, IST):%a %d %b %H:%M} IST"]
    rows = sorted(((pid, s) for pid, s in state['probes'].items() if s.get('firing')),
                  key=lambda kv: (kv[1].get('severity') != 'page', kv[1].get('first_seen') or 0))
    pages = [(p, s) for p, s in rows if s.get('severity') == 'page']
    rest = [(p, s) for p, s in rows if s.get('severity') != 'page']
    lines.append(f'Open issues ({len(pages)}):' if pages else 'Open issues: none')
    for pid, s in pages:
        held = ' (changed since last page)' if s.get('held') else ''
        lines.append(f"- {pid} ({engine.age(now - (s.get('first_seen') or now))}){held}: {s.get('last_text', '')[:220]}")
    lines.append(f'Digest items ({len(rest)}):' if rest else 'Digest items: none')
    for pid, s in rest:
        lines.append(f"- {pid}: {s.get('last_text', '')[:300]}")
        if pid in by_id:
            lines.append(f'  -> {by_id[pid].runbook}')
    broken = [(pid, s) for pid, s in state['probes'].items() if s.get('errors')]
    for pid, s in broken:
        lines.append(f"! {pid} probe failing ({s['errors']} runs): {s.get('last_error', '')[:160]}")
    autopsy = autopsy_line(now)
    if autopsy:
        lines.append(autopsy)
    return '\n'.join(lines)


# ---------------------------------------------------------------- run

def run(args, env):
    state_dir = Path(args.state_dir)
    if not args.dry_run:
        state_dir.mkdir(parents=True, exist_ok=True)
    lock = None
    if not args.dry_run:
        lock = open(state_dir / 'lock', 'w')
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print('sentinels: previous run still active; skipping', file=sys.stderr)
            return 0
    state_path = state_dir / 'state.json'
    state = {'probes': {}} if args.fresh else load_state(state_path)
    state.setdefault('probes', {})
    now_dt = datetime.now(timezone.utc)
    now = now_dt.timestamp()
    ctx = Ctx(Db(), env, args.repo, now_dt)
    notifier = notifier_for(env, 'dry-run' if args.dry_run else args.notifier, state_dir)
    selected = [p for p in probes_mod.PROBES if not args.probe or p.id in args.probe]
    by_id = {p.id: p for p in probes_mod.PROBES}
    out = []
    for p in selected:
        prev = state['probes'].get(p.id, {})
        if not (args.dry_run or args.probe) and now - (prev.get('last_eval_at') or 0) < p.every_min * 60 - 30:
            continue
        t0 = time.monotonic()
        try:
            result = p.run(ctx)
        except Exception as e:
            action, st = engine.record_error(prev, now, f'{type(e).__name__}: {e}')
            st['last_eval_at'] = now
            state['probes'][p.id] = st
            print(f'sentinels: probe {p.id} failed: {type(e).__name__}: {str(e)[:200]}', file=sys.stderr)
            if action:
                out.append(render(p, 'error', st, now))
            continue
        action, st = engine.decide(prev, result, now, severity=p.severity, levels=p.levels, repage_hours=p.repage_hours)
        state['probes'][p.id] = st
        if args.verbose:
            print(f"  {p.id:<18} {'FIRING' if result.firing else 'ok':<6} {action or '-':<8} {time.monotonic() - t0:5.1f}s "
                  f"{result.text[:150] if result.firing else ''}", file=sys.stderr)
        if action in ('page', 'repage', 'resolved'):
            out.append(render(p, action, st, now))
    now_ist = now_dt.astimezone(IST)
    send_digest, dkey = engine.due_daily(now_ist, DIGEST_AT, state.get('digest_key'))
    send_board, wkey = engine.due_weekly(now_ist, SCOREBOARD_AT[0], SCOREBOARD_AT[1], state.get('scoreboard_key'))
    extra = []
    if send_digest or args.digest:
        state['digest_key'] = dkey
        extra.append(digest(state, by_id, now))
    if send_board or args.scoreboard:
        state['scoreboard_key'] = wkey
        try:
            extra.append(scoreboard.build(ctx.db, args.repo, state, now_dt))
        except Exception as e:
            extra.append(f'Weekly scoreboard failed: {type(e).__name__}: {str(e)[:200]}')
    state['last_run_at'] = now
    if not args.dry_run:
        save_state(state_path, state)  # advance before send: at most once
    if out:
        notifier.send('\n\n'.join(out))
    for text in extra:
        notifier.send(text)
    if args.dry_run and not (out or extra):
        print('(nothing would be sent)')
    return 0


def list_probes():
    for p in probes_mod.PROBES:
        print(f"{p.id}  [{p.severity}, every {p.every_min} min, owner {p.owner}]\n  threshold: {p.threshold}\n"
              f"  runbook: {p.runbook}\n  source: {' '.join(p.source.split())[:400]}\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--once', action='store_true', help='run one cycle (the default; kept for the unit file)')
    ap.add_argument('--dry-run', action='store_true', help='print what would be sent; do not write state')
    ap.add_argument('--fresh', action='store_true', help='with --dry-run: ignore stored state (as if this were the first run)')
    ap.add_argument('--digest', action='store_true', help='also build the daily digest now')
    ap.add_argument('--scoreboard', action='store_true', help='also build the weekly scoreboard now')
    ap.add_argument('--probe', action='append', help='run only this probe (repeatable); ignores cadence')
    ap.add_argument('--notifier', choices=('auto', 'telegram', 'file'), default=None)
    ap.add_argument('--state-dir', default=None)
    ap.add_argument('--repo', default=None)
    ap.add_argument('--list', action='store_true')
    ap.add_argument('-v', '--verbose', action='store_true')
    args = ap.parse_args(argv)
    if args.list:
        list_probes()
        return 0
    if args.fresh and not args.dry_run:
        ap.error('--fresh only with --dry-run (it would wipe the dedupe state and re-page everything)')
    env = load_env(os.environ.get('SENTINELS_ENV_FILE', ENV_FILE))
    args.notifier = args.notifier or env.get('SENTINELS_NOTIFIER', 'auto')
    args.state_dir = args.state_dir or env.get('SENTINELS_STATE_DIR', '/var/lib/carboncraft-sentinels')
    args.repo = args.repo or env.get('SENTINELS_REPO', '/opt/carboncraft')
    return run(args, env)


if __name__ == '__main__':
    sys.exit(main())
