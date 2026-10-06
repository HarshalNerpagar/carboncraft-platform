#!/usr/bin/env python3
"""Unprivileged, tool-free inference subprocess. No engineering/production token."""
import json
import sys
from pathlib import Path
from worker import Config, infer, numeric_usage


def main():
    job = json.loads(sys.stdin.buffer.read(900000))
    home = Path('/var/lib/carboncraft-pilot')
    cfg = Config(base_url='http://127.0.0.1:8001', token_file=home/'unused',
        codex_home=home/'.codex', work_dir=home/'work',
        codex_bin=Path('/usr/local/bin/carboncraft-codex'), home=home)
    job['job_kind'] = 'engineering'
    try:
        result, latency = infer(cfg, job)
        print(json.dumps({'result': result, 'latency_ms': latency, 'usage': numeric_usage(job)}))
    except Exception:
        print(json.dumps({'error': 'engineering_inference_failed', 'usage': numeric_usage(job)}))
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
