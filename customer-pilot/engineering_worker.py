#!/usr/bin/env python3
"""Trusted supervisor for Mira's isolated coding / test / release loop.

The model receives text, proposes structured file operations and has no shell,
Docker socket, production data, bridge credential or deployment capability.
Only this installed, root-owned supervisor can publish tested artifacts.
"""
import argparse
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time
import urllib.request
import urllib.error
from uuid import UUID

from engineering_policy import POLICY, REVIEW_POLICY, REVIEW_SCHEMA, MANDATORY_TESTS, MAX_PATCH, readable, writable, release_risk, schema
from engineering_sandbox import Sandbox


def run(*args, **kw):
    return subprocess.run(list(args), check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kw).stdout.decode().strip()


class Engine:
    def __init__(self, config):
        self.cfg = config
        self.repo = Path(config['repository'])
        self.state = Path(config['state_dir'])
        self.state.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.sandbox = Sandbox(config['sandbox_image'])
        self.job = None
        self.phase = 'investigating'
        self.summary = 'Inspecting the missing capability and current implementation.'
        self.lost = False
        self.stop = threading.Event()

    def api(self, path, payload):
        token = Path(self.cfg['token_file']).read_text().strip()
        request = urllib.request.Request('http://127.0.0.1:8001/internal/customer-pilot/engineering/'+path,
            data=json.dumps(payload).encode(), headers={'Authorization': 'Bearer '+token, 'Content-Type': 'application/json'})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(request, timeout=15) as response:
            return json.load(response)

    def progress(self, phase=None, summary=None, **details):
        if self.lost:
            raise RuntimeError('engineering_lease_lost')
        if phase:
            self.phase = phase
        if summary:
            self.summary = summary[:1800]
        return self.api(self.job['id']+'/progress', {'lease_token': self.job['lease_token'],
            'phase': self.phase, 'summary': self.summary, **details})

    def heartbeat(self):
        failures = 0
        while not self.stop.wait(40):
            try:
                self.progress()
                failures = 0
            except Exception as error:
                failures += 1
                # Brief API downtime is expected during a controlled release.
                # Explicit lease revocation stops immediately; transport gets
                # bounded retries within the five-minute lease.
                if (isinstance(error, urllib.error.HTTPError) and error.code in {401, 409}) or failures >= 3:
                    self.lost = True
                    return

    def infer(self, policy, prompt, output_schema):
        if self.lost:
            raise RuntimeError('engineering_lease_lost')
        if time.monotonic() > self.deadline:
            raise RuntimeError('engineering_time_budget_reached')
        payload = {'model': self.job['model'], 'prompt': json.dumps(prompt, ensure_ascii=False),
            'developer_instructions': policy, 'schema': output_schema}
        r = subprocess.run(['runuser', '-u', 'carboncraft-pilot', '--', 'python3',
            self.cfg['infer_script']], input=json.dumps(payload).encode(), stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, timeout=115)
        try:
            reply = json.loads(r.stdout)
        except ValueError:
            raise RuntimeError('engineering_inference_failed') from None
        with (self.directory/'usage.jsonl').open('a') as log:
            log.write(json.dumps(reply.get('usage', {}))+'\n')
        if r.returncode or reply.get('error'):
            raise RuntimeError('engineering_inference_failed')
        return reply['result']

    def snapshot(self):
        base = run('git', '-c', 'safe.directory='+str(self.repo.resolve()), '-C', str(self.repo), 'rev-parse', 'HEAD')
        baseline = self.directory/'baseline'
        baseline.mkdir()
        names = run('git', '-c', 'safe.directory='+str(self.repo.resolve()), '-C', str(self.repo), 'ls-tree', '-r', '--name-only', base).splitlines()
        for name in names:
            if not readable(name):
                continue
            data = subprocess.check_output(['git', '-c', 'safe.directory='+str(self.repo.resolve()), '-C', str(self.repo), 'show', base+':'+name])
            if len(data) > 400000:
                continue
            target = baseline/name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        source = self.directory/'source'
        shutil.copytree(baseline, source)
        images = {s: run('docker', 'inspect', '--format', '{{.Image}}', 'carboncraft_'+s.replace('-', '_'))
            for s in ('backend', 'queue-worker', 'scheduler')}
        return base, images, baseline, source

    def source_action(self, step, source, baseline):
        path, action = step.get('path', ''), step['action']
        if action == 'search':
            needle = step['text'].casefold()
            if len(needle) < 3:
                return 'Search for at least three characters.'
            matches = []
            for file in sorted(source.rglob('*')):
                if file.is_file() and not file.is_symlink() and readable(file.relative_to(source).as_posix()):
                    for i, line in enumerate(file.read_text(errors='replace').splitlines(), 1):
                        if needle in line.casefold():
                            matches.append(f'{file.relative_to(source)}:{i}: {line[:500]}')
                            if len(matches) >= 50:
                                return '\n'.join(matches)
            return '\n'.join(matches) or 'No matches.'
        if action == 'test':
            self.progress('testing', 'Running the proposed regression tests in disposable containers.')
            result = self.sandbox.test(source, baseline, step['tests'])
            return json.dumps(result)
        if not readable(path):
            raise ValueError('source_path_unavailable')
        file = source/path
        if source.resolve() not in file.resolve().parents or file.is_symlink():
            raise ValueError('source_path_invalid')
        if action == 'read':
            lines = file.read_text().splitlines()
            start = int(step.get('text') or '1')
            return '\n'.join(f'{i+1}: {v}' for i, v in enumerate(lines) if start-1 <= i < start+159)[:22000]
        if not writable(path):
            return 'This file can be inspected but requires a separate infrastructure or frontend implementation.'
        if action == 'replace':
            content = file.read_text()
            if not step['text'] or content.count(step['text']) != 1:
                return 'Replacement must match exactly one existing block. Read the file again.'
            content = content.replace(step['text'], step['replacement'], 1)
        elif action == 'create':
            if file.exists():
                return 'File already exists; use an exact replacement.'
            content = step['replacement']
        else:
            raise ValueError('source_action_invalid')
        if len(content.encode()) > 400000:
            raise ValueError('source_file_too_large')
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content)
        return 'Saved in the isolated source copy. Not deployed.'

    def patch(self, source, baseline):
        before, after, changes = {}, {}, []
        for file in sorted(source.rglob('*.py')):
            path = file.relative_to(source).as_posix()
            original = baseline/path
            content = file.read_text()
            old = original.read_text() if original.exists() else ''
            if content != old:
                if not writable(path):
                    raise ValueError('protected_file_changed')
                changes.append(path)
                if original.exists():
                    before[path] = old
                after[path] = content
        patch = ''.join(''.join(difflib.unified_diff(before.get(p, '').splitlines(keepends=True), after[p].splitlines(keepends=True),
            fromfile='a/'+p if p in before else '/dev/null', tofile='b/'+p)) for p in changes)
        if not patch or len(patch.encode()) > MAX_PATCH:
            raise ValueError('empty_or_oversized_patch')
        risk, reason = release_risk(changes, before, after)
        return patch, changes, risk, reason

    def build(self, correction=0, feedback=None):
        if correction:
            base, images, baseline, source = self.build_snapshot
        else:
            base, images, baseline, source = self.snapshot()
            self.build_snapshot = base, images, baseline, source
        paths = [str(p.relative_to(source)) for p in source.rglob('*') if p.is_file() and ('customer_pilot' in p.name or p.name in {'COMMERCIAL-RULES.md', 'MEMORY.md'})]
        history = [{'review_feedback': feedback}] if feedback else []
        finish = None
        for iteration in range(self.cfg.get('max_steps', 24)):
            self.progress('building', f'Investigating and implementing the capability (step {iteration+1}).')
            prompt = {'instruction': self.job['instruction'], 'reported_issue': self.job.get('issue'),
                'available_files': sorted(paths), 'history': history[-10:]}
            step = self.infer(POLICY, prompt, schema())
            with (self.directory/'steps.jsonl').open('a') as log:
                log.write(json.dumps(step)+'\n')
            if step['action'] == 'finish':
                finish = step
                break
            try:
                output = self.source_action(step, source, baseline)
            except (ValueError, OSError) as error:
                code = str(error) if isinstance(error, ValueError) and re.fullmatch('[a-z_]{1,80}', str(error)) else type(error).__name__
                output = 'Source operation could not finish: '+code+'. Tests accept existing backend/tests/test_customer_pilot*.py paths or their filenames. Re-read the path and choose a supported operation.'
            history.append({'action': step, 'result': output})
        if not finish:
            raise RuntimeError('engineering_step_budget_reached')
        summary = finish['summary'][:1800]
        if finish['outcome'] != 'candidate':
            phase = {'no_change': 'no_change', 'needs_information': 'needs_information'}.get(finish['outcome'], 'failed')
            self.terminal(phase, summary)
            return
        patch, changed, risk, reason = self.patch(source, baseline)
        self.progress('testing', 'Running the unchanged payment, ownership and conversation regression suite.', changed_files=changed)
        canonical = self.sandbox.test(source, baseline, list(MANDATORY_TESTS), canonical=True)
        selected = self.sandbox.test(source, baseline, finish['tests'])
        (self.directory/'tests.json').write_text(json.dumps({'canonical': canonical, 'selected': selected}, indent=2))
        if not canonical['passed'] or not selected['passed']:
            if correction == 0:
                return self.build(1, {'message': 'Correct this failed independent regression and rerun tests before finishing.',
                    'canonical': canonical['output'][-10000:], 'selected': selected['output'][-6000:]})
            self.terminal('failed', 'The candidate did not pass the independent regression tests. Its patch and test evidence are retained; production is unchanged.', tests=(canonical['output']+'\n'+selected['output'])[-2400:])
            return
        self.progress('reviewing', 'Tests passed. A separate model review is checking the exact patch.')
        review = self.infer(REVIEW_POLICY, {'instruction': self.job['instruction'], 'patch': patch,
            'baseline_risk': risk, 'tests': {'canonical': canonical['output'][-3000:], 'selected': selected['output'][-3000:]}}, REVIEW_SCHEMA)
        (self.directory/'review.json').write_text(json.dumps(review, indent=2))
        if not review['approved']:
            if correction == 0:
                return self.build(1, {'message': 'Correct these independent review findings before finishing.', 'review': review})
            self.terminal('failed', 'Independent review found unresolved issues: '+review['summary'][:1400])
            return
        if review['risk'] == 'critical':
            risk, reason = 'review', (reason+'; '+review['summary'])[:1000]
        package_id = hashlib.sha256(patch.encode()).hexdigest()
        (self.directory/'change.patch').write_text(patch)
        package = {'package_id': package_id, 'base_commit': base, 'images': images, 'changed_files': changed,
            'summary': summary, 'risk': risk, 'review_reason': reason,
            'tests': (canonical['output']+'\n'+selected['output'])[-2400:], 'directory': str(self.directory)}
        (self.directory/'package.json').write_text(json.dumps(package, indent=2))
        if risk == 'routine' and self.cfg.get('auto_release'):
            self.release(package)
        else:
            self.terminal('release_review', summary, patch=patch, **{k: package[k] for k in
                ('package_id', 'base_commit', 'changed_files', 'risk', 'tests', 'review_reason')})

    def terminal(self, phase, summary, **details):
        # Retain the actual outcome before reporting it. In particular a
        # transport failure after deployment must never be rewritten as a
        # failed build by process()'s exception handler.
        report = {'phase': phase, 'summary': summary, **details}
        try:
            (self.directory/'terminal.json').write_text(json.dumps(report))
        except OSError:
            pass
        self.stop.set()
        if getattr(self, 'heartbeat_thread', None) and self.heartbeat_thread.ident is not None:
            self.heartbeat_thread.join(timeout=16)
        for attempt in range(3):
            try:
                self.progress(phase, summary, **details)
                return True
            except Exception as error:
                if isinstance(error, urllib.error.HTTPError):
                    retryable = error.code == 429 or error.code >= 500
                    if error.code in {401, 409}:
                        self.lost = True
                else:
                    retryable = isinstance(error, (urllib.error.URLError, TimeoutError, OSError))
                if not retryable or attempt == 2:
                    print(json.dumps({'event': 'engineering_terminal_report_unavailable',
                        'job_id': self.job['id'], 'phase': phase,
                        'error': type(error).__name__}), flush=True)
                    return False
                time.sleep(attempt + 1)

    def release(self, package):
        from engineering_release import release
        self.progress('deploying', 'Publishing the tested change with a recorded rollback point.')
        result = release(self, package)
        self.terminal('deployed', package['summary'], release_commit=result,
            changed_files=package['changed_files'], tests=package['tests'], package_id=package['package_id'],
            auto_release=self.job['mode'] == 'build')

    def process(self, job):
        self.job = job
        self.deadline = time.monotonic() + self.cfg.get('max_seconds', 2400)
        UUID(job['id'])
        self.directory = self.state/job['id']
        self.lost, self.stop = False, threading.Event()
        self.heartbeat_thread = None
        self.phase, self.summary = 'investigating', 'Preparing the isolated engineering workspace.'
        stage = 'setup'
        try:
            self.directory.mkdir(mode=0o700, exist_ok=True)
            if job['mode'] == 'build' and any(self.directory.iterdir()):
                self.directory = self.directory/str(time.time_ns())
                self.directory.mkdir(mode=0o700)
            self.heartbeat_thread = threading.Thread(target=self.heartbeat, daemon=True)
            self.heartbeat_thread.start()
            stage = 'release' if job['mode'] == 'release' else 'build'
            if job['mode'] == 'release':
                packages = sorted((self.state/job['id']).rglob('package.json'))
                selected = [json.loads(p.read_text()) for p in packages if json.loads(p.read_text())['package_id'] == job['package_id']]
                if len(selected) != 1:
                    raise RuntimeError('release_package_unavailable')
                self.directory = Path(selected[0]['directory'])
                self.release(selected[0])
            else:
                self.build()
        except Exception as error:
            # Private diagnostics retain fixed categories, not arbitrary exception
            # messages that might contain credentials or provider payloads.
            code = str(error) if isinstance(error, (RuntimeError, ValueError)) and re.fullmatch('[a-z_]{1,80}', str(error)) else type(error).__name__
            print(json.dumps({'event': 'engineering_job_failed', 'job_id': job['id'], 'stage': stage, 'error': code}), flush=True)
            try:
                (self.directory/'failure.json').write_text(json.dumps({'error': code, 'stage': stage, 'returncode': getattr(error, 'returncode', None)}))
            except (OSError, TypeError, ValueError):
                pass  # A failed local journal must not prevent reporting the job outcome.
            if not self.lost:
                try:
                    self.terminal('failed', 'Engineering could not complete this repair ('+stage+': '+code+'). The original request and error category are retained; no customer action was replayed.')
                except Exception:
                    print(json.dumps({'event': 'engineering_failure_report_unavailable', 'job_id': job['id']}), flush=True)
        finally:
            self.stop.set()
            if self.heartbeat_thread and self.heartbeat_thread.ident is not None:
                self.heartbeat_thread.join(timeout=16)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', default='/etc/carboncraft/mira-engineering.json')
    parser.add_argument('--once', action='store_true')
    args = parser.parse_args()
    os.umask(0o077)
    engine = Engine(json.loads(Path(args.config).read_text()))
    last_cleanup = 0
    while True:
        try:
            if time.monotonic() - last_cleanup > 600:
                engine.sandbox.cleanup()
                last_cleanup = time.monotonic()
            job = engine.api('claim', {})['job']
            if job:
                engine.process(job)
        except Exception as error:
            print(json.dumps({'event': 'engineering_poll_failed', 'error': type(error).__name__}), flush=True)
        if args.once:
            return
        time.sleep(20)


if __name__ == '__main__':
    main()
