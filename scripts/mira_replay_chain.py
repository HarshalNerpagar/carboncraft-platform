#!/usr/bin/env python3
"""Multi-turn replay with a scripted customer. Sends nothing.

A chain is a fixed list of customer lines. After each line the owner brain answers for real; her reply (rendered the
way a customer would see it), her memory_summary and her quote are carried into the next turn, so repetition and
whether she closes become visible. Runs as root on the host:

  * the in-image helper (docker, --network none, mira_replay_helper.py) builds each job with the real prompt code and
    validates and renders each proposal, so no app code is copied;
  * the model call is made by mira_replay_infer.py as the unprivileged pilot user (runuser), worker.infer only.

    python3 scripts/mira_replay_chain.py --chains chains.jsonl --out /var/lib/carboncraft-pilot/mira2-replay2

Brakes, as in mira_replay_run.py: at most --concurrency (max 2) chains at once, pause while the weekly quota is over
--quota-limit, stop on model_usage_limit or an OUT/STOP file. Resumable per chain: chains with a final row are skipped (rows of an unfinished chain stay in the file; the report keeps the last).
A chain ends early when a QR would have been sent (the close), or when a turn fails a gateway check.
"""
import argparse
import json
import os
import re
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

WORKTREE = Path(__file__).resolve().parent.parent
GUIDE = '\U0001F3A5 *How to order your card*\n\nWatch our founder explain the process:\nhttps://youtube.com/watch'
DISCLOSED = re.compile(r'(?:₹|\binr|\brs\.?)\s*(\d[\d,]*)', re.I)
STOP_ERRORS = {'model_usage_limit', 'model_authentication', 'subscription_auth_required', 'subscription_auth_invalid'}


class Helper:
    def __init__(self):
        image = subprocess.check_output(['docker', 'inspect', 'carboncraft_backend', '--format', '{{.Image}}']).decode().strip()
        self.lock = threading.Lock()
        self.proc = subprocess.Popen(
            ['docker', 'run', '-i', '--rm', '--network', 'none', '-v', f'{WORKTREE}/backend:/src:ro', '-v', f'{WORKTREE}/scripts:/scripts:ro',
             '-w', '/src', '-e', 'PYTHONPATH=/src:/scripts', '-e', 'ENVIRONMENT=development',
             '-e', 'DATABASE_URL=postgresql+asyncpg://nobody:nobody@127.0.0.1:5432/replay_unused',
             '-e', 'SECRET_KEY=testing-not-a-real-key-0123456789abcdef', '-e', 'REDIS_URL=redis://127.0.0.1:6379/15',
             '--entrypoint', 'python', image, '/scripts/mira_replay_helper.py'],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1)

    def call(self, request):
        with self.lock:
            self.proc.stdin.write(json.dumps(request, ensure_ascii=False) + '\n')
            self.proc.stdin.flush()
            while True:
                line = self.proc.stdout.readline()
                if not line:
                    raise RuntimeError('helper exited')
                if line.startswith('@@'):
                    response = json.loads(line[2:])
                    if not response.get('ok'):
                        raise RuntimeError(response.get('error'))
                    return response

    def close(self):
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=20)
        except Exception:
            self.proc.kill()


def infer(job, out, tag, quota_limit, max_pause):
    """One model call as the pilot user; waits while the weekly quota is over the limit."""
    work = out / 'chain-tmp'
    work.mkdir(exist_ok=True)
    os.chmod(work, 0o777)  # the pilot user writes the result row here
    job_file, row_file = work / f'{tag}.job.json', work / f'{tag}.row.json'
    job_file.write_text(json.dumps(job, ensure_ascii=False), encoding='utf-8')
    os.chmod(job_file, 0o644)
    waited = 0
    while True:
        if (out / 'STOP').exists():
            return {'error': 'stopped'}
        row_file.unlink(missing_ok=True)
        subprocess.run(['runuser', '-u', 'carboncraft-pilot', '--', 'env', 'PYTHONDONTWRITEBYTECODE=1', 'python3',
                        str(WORKTREE / 'scripts' / 'mira_replay_infer.py'), '--job', str(job_file), '--out', str(row_file),
                        '--work', str(out), '--quota-limit', str(quota_limit)], check=False, timeout=job.get('timeout_seconds', 90) + 90)
        row = json.loads(row_file.read_text(encoding='utf-8'))
        if 'paused' not in row:
            return row
        print(f'paused: weekly quota {row["paused"]}% > {quota_limit}%', flush=True)
        waited += 60
        if waited > max_pause:
            (out / 'STOP').touch()
            return {'error': 'quota_pause_exceeded'}
        time.sleep(60)


def at(start, seconds):
    return (datetime.fromisoformat(start) + timedelta(seconds=seconds)).isoformat()


def run_chain(chain, helper, out, results, lock, args):
    turns, memory, last_quote, checkout, sent_resources = [], '', None, None, []
    clock = 0

    def add(speaker, text, kind='text'):
        turns.append({'speaker': speaker, 'text': text, 'type': kind, 'sent_at': at(chain['start'], clock), 'sequence': len(turns) + 1,
                      **({'delivery_status': 'read'} if speaker != 'customer' else {}), **({'media_status': 'not_attached'} if kind != 'text' else {})})

    def record(row):
        with lock:
            results.write(json.dumps(row, ensure_ascii=False) + '\n')
            results.flush()

    for number, line in enumerate(chain['lines'], 1):
        clock += 75
        add('customer', line['text'])
        first_reply = not any(t['speaker'] == 'ai' for t in turns)
        moment = {'id': f"{chain['id']}-t{number}", 'label': chain['label'], 'turns': list(turns), 'memory': memory,
                  'last_quote_spec': last_quote, 'facts': {'resources_sent': sorted(sent_resources), 'design_previews': [],
                  'is_first_reply': first_reply, 'source': 'chain'},
                  **({'checkout': checkout} if checkout else {}), **{k: line[k] for k in ('checks', 'choice_known', 'first_want', 'asked_qr', 'prior_discount') if k in line}}
        row = {'chain': chain['id'], 'turn': number, 'of': len(chain['lines']), 'customer': line['text'], 'final': number == len(chain['lines']),
               'memory_in': memory, 'last_quote_in': last_quote, 'checkout_open': bool(checkout)}
        job = helper.call({'op': 'build', 'moment': moment})['job']
        meta = job['_replay']
        got = infer(job, out, moment['id'], args.quota_limit, args.max_pause)
        proposal = got.get('proposal')
        row.update(effort=meta['effort'], elapsed_ms=got.get('elapsed_ms'), metrics=got.get('metrics'), error=got.get('error'), proposal=proposal)
        if got.get('error') in STOP_ERRORS:
            (out / 'STOP').touch()
        if got.get('error') or not proposal:
            record({**row, 'ended': 'model_error', 'final': True})
            return
        verdict = helper.call({'op': 'finish', 'meta': meta, 'proposal': proposal})['validation']
        row['validation'] = verdict
        memory = proposal.get('memory_summary') or memory
        clock += 30
        if verdict.get('gateway_reason') or not verdict.get('schema_ok', True):
            record({**row, 'ended': 'gateway_refused', 'final': True})
            return
        shown = verdict.get('sent_as') or ''
        if shown:
            if first_reply:  # complete() puts the order guide in front of a first reply
                add('ai', GUIDE, 'image')
                sent_resources.append('order_guide')
            for message in verdict.get('messages') or [{'kind': 'text', 'text': shown}]:  # one turn per message, in send order
                add('ai', '[QR image]' if message['kind'] == 'qr_image' else message['text'], 'image' if message['kind'] == 'qr_image' else 'text')
            sent_resources.extend(r for r in proposal.get('resource_ids') or [] if r not in sent_resources)
            if proposal.get('quote'):
                last_quote = proposal['quote']
                checkout = {'spec': last_quote, 'quote_turn': len(turns) - 1,
                            'formal': bool(proposal.get('payment_offer') and not proposal.get('payment_decision'))}
        if proposal.get('payment_decision') and verdict.get('qr_sent'):
            record({**row, 'ended': 'closed_qr_sent', 'final': True})
            return
        record(row)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--chains', required=True)
    parser.add_argument('--out', required=True)
    parser.add_argument('--concurrency', type=int, default=2)
    parser.add_argument('--quota-limit', type=float, default=70.0)
    parser.add_argument('--max-pause', type=int, default=1800)
    parser.add_argument('--only')
    args = parser.parse_args()
    if not 1 <= args.concurrency <= 2:
        raise SystemExit('concurrency is capped at 2 so live chats keep their slots')
    out = Path(args.out)
    chains = [json.loads(line) for line in open(args.chains, encoding='utf-8') if line.strip()]
    if args.only:
        chains = [c for c in chains if c['id'] in set(args.only.split(','))]
    path = out / 'results-chains.jsonl'
    finished = {r['chain'] for r in (json.loads(l) for l in path.read_text(encoding='utf-8').splitlines() if l.strip()) if r.get('final')} if path.exists() else set()
    todo = [c for c in chains if c['id'] not in finished]
    results, lock = open(path, 'a', encoding='utf-8'), threading.Lock()

    def worker(chain):
        helper = Helper()
        try:
            run_chain(chain, helper, out, results, lock, args)
        finally:
            helper.close()

    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        list(pool.map(worker, todo))
    print(f'finished {len(todo)} chains', flush=True)


if __name__ == '__main__':
    main()
