#!/usr/bin/env python3
"""Run replay jobs on the Codex subscription and record every result. Sends nothing.

Run it as the unprivileged pilot user, from a worktree, so the code under test is
the worktree's worker.py (per-job effort and timeout) and not the installed one:

    runuser -u carboncraft-pilot -- env PYTHONDONTWRITEBYTECODE=1 \
        python3 scripts/mira_replay_run.py --jobs /var/lib/carboncraft-pilot/mira2-replay \
        --out /var/lib/carboncraft-pilot/mira2-replay

It calls worker.infer(cfg, job) only. The backend bridge, the database, WhatsApp and
every payment path are never imported or reached: the process has no bridge client
at all. Safety brakes, all checked before a job is started:
  * at most --concurrency (default 2) model calls at once, so live chats keep their slots;
  * pause while the weekly quota reads over --quota-limit percent (default 70), then stop
    if it has not fallen within --max-pause seconds;
  * stop on the first model_usage_limit (or an out/STOP file, which scripts/mira_replay_guard.sh
    writes when the live worker's journal shows model_usage_limit).
Resumable: ids already in results-<brain>.jsonl are skipped (add --retry-errors to redo failures).
"""
import argparse
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

WORKTREE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WORKTREE / 'customer-pilot'))
sys.dont_write_bytecode = True
import worker  # noqa: E402  (the worktree copy, by design)
from runtime_health import read_quota  # noqa: E402

HEALTH = Path('/var/lib/carboncraft-pilot/subscription-health.json')
METRIC_KEYS = ('input_tokens', 'cached_input_tokens', 'output_tokens', 'reasoning_output_tokens',
               'input_bytes', 'policy_bytes', 'context_bytes', 'schema_bytes', 'failure_category', 'last_event')


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


class Quota:
    """Weekly window percentage, from the live monitor's file or a fresh read (no inference)."""

    def __init__(self, cfg):
        self.cfg, self.value, self.read_at = cfg, None, 0.0

    def weekly_used(self):
        if self.value is not None and time.time() - self.read_at < 60:
            return self.value
        quota = None
        try:
            health = json.loads(HEALTH.read_text())
            if time.time() - health.get('checked_at', 0) < 600:
                quota = health.get('quota')
        except (OSError, ValueError):
            pass
        if not quota:
            try:
                quota = read_quota(self.cfg)
            except Exception as exc:  # unreadable quota must stop the run, never be guessed
                raise SystemExit(f'quota unreadable ({exc}); not running without it')
        windows = [w for w in quota.values() if isinstance(w, dict) and 'used_percent' in w]
        weekly = [w for w in windows if w.get('window_minutes', 0) >= 7 * 24 * 60]
        self.value = max(w['used_percent'] for w in (weekly or windows))
        self.read_at = time.time()
        return self.value


def load_jobs(paths, only):
    jobs = []
    for path in paths:
        with open(path, encoding='utf-8') as handle:
            jobs += [json.loads(line) for line in handle if line.strip()]  # a missing jobs-<brain> file is skipped by the caller
    if only:
        jobs = [j for j in jobs if j['_replay']['moment'] in only]
    # Interleave the brains moment by moment so a mid-run stop leaves paired data.
    order = {}
    for job in jobs:
        order.setdefault(job['_replay']['moment'], []).append(job)
    return [j for moment in order.values() for j in sorted(moment, key=lambda j: j['_replay']['brain'])]


def run_one(cfg, job):
    meta = job['_replay']
    row = {'id': job['id'], 'moment': meta['moment'], 'brain': meta['brain'], 'effort': meta['effort'],
           'timeout_s': job.get('timeout_seconds', 45), 'started_at': now()}
    started = time.monotonic()
    try:
        proposal, elapsed = worker.infer(cfg, job)
        row.update(proposal=proposal, elapsed_ms=elapsed, error=None)
    except worker.WorkerError as exc:
        row.update(proposal=None, elapsed_ms=round((time.monotonic() - started) * 1000), error=str(exc))
    except Exception as exc:  # keep one bad job from ending the batch
        row.update(proposal=None, elapsed_ms=round((time.monotonic() - started) * 1000), error='runner_' + type(exc).__name__)
    metrics = job.get('_metrics') or {}
    row['metrics'] = {k: metrics[k] for k in METRIC_KEYS if k in metrics}
    row['finished_at'] = now()
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--jobs', required=True, help='directory holding jobs-base.jsonl and jobs-owner.jsonl')
    parser.add_argument('--out', required=True)
    parser.add_argument('--concurrency', type=int, default=2)
    parser.add_argument('--quota-limit', type=float, default=70.0)
    parser.add_argument('--max-pause', type=int, default=1800)
    parser.add_argument('--only', help='comma-separated moment ids')
    parser.add_argument('--retry-errors', action='store_true')
    parser.add_argument('--codex-home', default='/var/lib/carboncraft-pilot/.codex',
                        help="the Codex login to spend; point it at a dedicated account's home, not the live one")
    args = parser.parse_args()
    if not 1 <= args.concurrency <= 2:
        raise SystemExit('concurrency is capped at 2 so live chats keep their slots')
    out = Path(args.out)
    home = Path('/var/lib/carboncraft-pilot')
    if not Path(args.codex_home, 'auth.json').is_file():
        raise SystemExit(f'no Codex login at {args.codex_home}')
    cfg = worker.Config(base_url='http://127.0.0.1:8001', token_file=home / 'bridge-token', codex_home=Path(args.codex_home),
                        work_dir=out / 'work', codex_bin=Path('/usr/local/bin/carboncraft-codex'), home=home)
    jobs = load_jobs([p for p in (Path(args.jobs) / 'jobs-base.jsonl', Path(args.jobs) / 'jobs-owner.jsonl') if p.exists()],
                     set(args.only.split(',')) if args.only else None)
    done = {}
    for brain in ('base', 'owner'):
        path = out / f'results-{brain}.jsonl'
        if path.exists():
            for line in path.read_text(encoding='utf-8').splitlines():
                row = json.loads(line)
                done[row['id']] = row
    todo = [j for j in jobs if j['id'] not in done or (args.retry_errors and done[j['id']].get('error'))]
    if args.retry_errors:  # drop the failed rows being redone so each id stays unique
        for brain in ('base', 'owner'):
            path = out / f'results-{brain}.jsonl'
            if path.exists():
                keep = [l for l in path.read_text(encoding='utf-8').splitlines()
                        if not (json.loads(l).get('error') and json.loads(l)['id'] in {j['id'] for j in todo})]
                path.write_text('\n'.join(keep) + ('\n' if keep else ''), encoding='utf-8')
    print(f'{now()} {len(todo)} jobs to run, {len(jobs) - len(todo)} already done', flush=True)
    quota, lock, stop = Quota(cfg), threading.Lock(), threading.Event()
    counters = {'ok': 0, 'failed': 0}

    def task(job):
        row = run_one(cfg, job)
        with lock:
            with open(out / f"results-{row['brain']}.jsonl", 'a', encoding='utf-8') as handle:
                handle.write(json.dumps(row, ensure_ascii=False) + '\n')
            counters['failed' if row['error'] else 'ok'] += 1
            print(f"{now()} {row['id']} {row['effort']} {row['elapsed_ms']}ms {row['error'] or 'ok'} "
                  f"in={row['metrics'].get('input_tokens')} cached={row['metrics'].get('cached_input_tokens')} "
                  f"out={row['metrics'].get('output_tokens')} reasoning={row['metrics'].get('reasoning_output_tokens')}", flush=True)
        if row['error'] in {'model_usage_limit', 'model_authentication', 'subscription_auth_required', 'subscription_auth_invalid'}:
            stop.set()

    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        slots = threading.Semaphore(args.concurrency)
        futures = []
        for job in todo:
            slots.acquire()
            paused_since = None
            while True:
                if stop.is_set() or (out / 'STOP').exists():
                    stop.set()
                    break
                used = quota.weekly_used()
                if used <= args.quota_limit:
                    break
                paused_since = paused_since or time.time()
                print(f'{now()} paused: weekly quota {used}% > {args.quota_limit}%', flush=True)
                if time.time() - paused_since > args.max_pause:
                    stop.set()
                    break
                time.sleep(60)
                quota.read_at = 0
            if stop.is_set():
                slots.release()
                print(f'{now()} stopping: usage limit, STOP file or quota; remaining jobs not started', flush=True)
                break
            future = pool.submit(task, job)
            future.add_done_callback(lambda _f: slots.release())
            futures.append(future)
        for future in futures:
            future.result()
    print(f"{now()} finished ok={counters['ok']} failed={counters['failed']} stopped_early={stop.is_set()}", flush=True)


if __name__ == '__main__':
    main()
