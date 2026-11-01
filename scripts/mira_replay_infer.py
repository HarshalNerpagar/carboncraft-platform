#!/usr/bin/env python3
"""One replay model call as the unprivileged pilot user. Sends nothing; calls worker.infer only.

    runuser -u carboncraft-pilot -- env PYTHONDONTWRITEBYTECODE=1 python3 scripts/mira_replay_infer.py \
        --job job.json --out row.json --work /var/lib/carboncraft-pilot/mira2-replay2 [--quota-limit 70]

Writes the result row (same shape as mira_replay_run.py) to --out, or {"paused": <weekly percent>} when the
weekly quota is over the limit so the caller waits instead of spending it.
"""
import argparse
import json
from pathlib import Path

import mira_replay_run as run


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--job', required=True)
    parser.add_argument('--out', required=True)
    parser.add_argument('--work', required=True)
    parser.add_argument('--quota-limit', type=float, default=70.0)
    args = parser.parse_args()
    home = Path('/var/lib/carboncraft-pilot')
    cfg = run.worker.Config(base_url='http://127.0.0.1:8001', token_file=home / 'bridge-token', codex_home=home / '.codex',
                            work_dir=Path(args.work) / 'work', codex_bin=Path('/usr/local/bin/carboncraft-codex'), home=home)
    used = run.Quota(cfg).weekly_used()
    if used > args.quota_limit:
        Path(args.out).write_text(json.dumps({'paused': used}), encoding='utf-8')
        return
    job = json.loads(Path(args.job).read_text(encoding='utf-8'))
    Path(args.out).write_text(json.dumps(run.run_one(cfg, job), ensure_ascii=False), encoding='utf-8')


if __name__ == '__main__':
    main()
