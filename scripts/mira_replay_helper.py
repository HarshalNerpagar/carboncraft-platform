#!/usr/bin/env python3
"""Long-lived in-image helper for multi-turn replays: build one owner job, or validate and render one proposal.

Reads one JSON request per line on stdin and answers one line prefixed with '@@' on stdout (the app's own log
lines also reach stdout, so the driver ignores anything without the prefix). No database, no network, no send.

  {"op": "build", "moment": {...}, "effort": null, "variant": null}   ->  {"ok": true, "job": {...}}
  {"op": "finish", "meta": {...}, "proposal": {...}}                    ->  {"ok": true, "validation": {...}}
"""
import json
import sys

import mira_replay_build as build
import mira_replay_validate as check


def answer(request):
    if request['op'] == 'build':
        return {'job': build.build_job(request['moment'], 'owner', build.DEFAULTS,
                                       effort_override=request.get('effort'), variant=request.get('variant'))}
    if request['op'] == 'finish':
        return {'validation': check.validate(request['meta'], 'owner', request['proposal'])}
    raise ValueError('unknown op')


def main():
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            response = {'ok': True, **answer(json.loads(line))}
        except Exception as exc:  # one bad request must not end the helper
            response = {'ok': False, 'error': type(exc).__name__ + ': ' + str(exc)[:300]}
        sys.stdout.write('@@' + json.dumps(response, ensure_ascii=False) + '\n')
        sys.stdout.flush()


if __name__ == '__main__':
    main()
