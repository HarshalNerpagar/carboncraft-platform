#!/usr/bin/env python3
"""CarbonCraft ops-brain worker: runs the backend's queued model calls on the founder's Claude subscription.

Same model path as the nightly autopsy (docs/council/autopsy.md): the official Claude Code CLI, headless, with
ALL tools off, a strict JSON schema and a fixed system prompt, `ANTHROPIC_API_KEY` never set. Stdlib only.

    backend (Docker) --ops_brain_jobs--> POST /internal/ops/brain/claim (long-poll, loopback only)
    this worker --> claude -p --model <m> --output-format json --json-schema <schema> --tools "" ... (prompt on stdin)
    this worker --> POST /internal/ops/brain/jobs/<id>/complete | /fail ; /heartbeat every 30 s

Privileges: started by systemd as root ONLY to read /etc/carboncraft/claude-ops.env (root 0600: the Claude OAuth
token and the bridge bearer token); it then drops to the unprivileged carboncraft-ops-brain user (no supplementary
groups, so no docker socket and no DB) before any network or model call. The OAuth token reaches only the `claude`
child env (CLAUDE_CODE_OAUTH_TOKEN); it is never in argv, logs or files. HOME is the worker's own state dir.

Limits: concurrency 1-2; a daily call cap (IST day); a usage/rate-limit answer opens the circuit (no claims until the
cooldown ends), an authentication failure pauses 15 minutes; no retry loops (one CLI call per job; a failed completion
POST is not retried or re-run). State is reported through /heartbeat (and `GET /internal/ops/brain/status`).

    runner.py            the service loop
    runner.py --check    config/permission check, no HTTP, no model call
    runner.py --smoke    ONE tiny `claude -p` call through this exact path (no backend); prints the result + usage
    runner.py --once     claim and run at most one job (real model call if a job is queued)
"""
import argparse
import json
import os
import pwd
import re
import signal
import stat
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

VERSION = 'ops-brain-runner/1'
IST = timezone(timedelta(hours=5, minutes=30))
KINDS = ('intent', 'answer', 'digest', 'rule_extract')
_MODEL = re.compile(r'^(?:haiku|sonnet|opus|claude-[a-z0-9.\-]{3,40})$')
_LIMIT = re.compile(r'usage limit|rate limit|limit reached|out of extra usage|quota|too many requests|overloaded', re.I)
_AUTH = re.compile(r'invalid api key|authentication|unauthori[sz]ed|oauth token|please run /login|not logged in|401', re.I)
MAX_PROMPT, MAX_SYSTEM, MAX_SCHEMA = 60_000, 20_000, 20_000
HEARTBEAT_S = 30
AUTH_PAUSE_S = 900
BRIDGE_PAUSE_S = 30

SMOKE_SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['ok', 'echo'],
                'properties': {'ok': {'type': 'boolean'}, 'echo': {'type': 'string', 'maxLength': 20}}}
SMOKE_SYSTEM = 'You are a health check for an automated worker. Return only the structured output.'
SMOKE_PROMPT = 'Return ok=true and echo="pong".'


def log(code, **fields):
    """Codes and numbers only: never prompts, answers or tokens."""
    safe = {k: v for k, v in fields.items() if isinstance(v, (int, float, bool)) or (isinstance(v, str) and len(v) <= 80)}
    print(json.dumps({'t': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), 'event': code, **safe}),
          file=sys.stderr, flush=True)


class Config:
    def __init__(self, env=None):
        env = os.environ if env is None else env
        self.base_url = env.get('OPS_BRAIN_BASE_URL', 'http://127.0.0.1:8001').rstrip('/')
        self.env_file = Path(env.get('OPS_BRAIN_ENV_FILE', '/etc/carboncraft/claude-ops.env'))
        self.user = env.get('OPS_BRAIN_USER', 'carboncraft-ops-brain')
        self.state_dir = Path(env.get('OPS_BRAIN_STATE_DIR', '/var/lib/carboncraft-ops-brain'))
        self.claude = env.get('OPS_BRAIN_CLAUDE_BIN', '/opt/carboncraft-autopsy/claude-code/node_modules/.bin/claude')
        self.concurrency = max(1, min(2, int(env.get('OPS_BRAIN_CONCURRENCY', '1'))))
        self.daily_cap = max(1, int(env.get('OPS_BRAIN_DAILY_CAP', '300')))
        self.cooldown_s = max(60, int(env.get('OPS_BRAIN_USAGE_COOLDOWN_S', '1800')))
        self.max_timeout_s = max(10, min(300, int(env.get('OPS_BRAIN_MAX_TIMEOUT_S', '180'))))
        self.max_budget_usd = max(0.05, min(5.0, float(env.get('OPS_BRAIN_MAX_BUDGET_USD', '1.0'))))

    @property
    def home(self):
        return self.state_dir / 'home'

    def validate(self):
        u = urllib.parse.urlsplit(self.base_url)
        if u.scheme != 'http' or u.hostname not in ('127.0.0.1', 'localhost', '::1') or u.path not in ('', '/'):
            raise SystemExit('ops-brain: OPS_BRAIN_BASE_URL must be http on loopback')
        return self


# ---------------------------------------------------------------- secrets and privileges
def read_env_file(path):
    """KEY=VALUE lines (optionally `export`, quoted). The file must be a regular root-owned file, no group/other bits."""
    p = Path(path)
    try:
        st = os.lstat(p)
    except OSError:
        raise SystemExit(f'ops-brain: {p} is missing') from None
    if not stat.S_ISREG(st.st_mode):
        raise SystemExit(f'ops-brain: {p} is not a regular file')
    if st.st_uid != 0 or st.st_mode & 0o077:
        raise SystemExit(f'ops-brain: {p} must be root-owned with mode 0600')
    out = {}
    for line in p.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        if line.startswith('export '):
            line = line[7:]
        if '=' in line:
            k, v = line.split('=', 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def load_secrets(cfg):
    if os.geteuid() != 0:
        raise SystemExit('ops-brain: start as root (systemd); it reads the env file, then drops privileges')
    env = read_env_file(cfg.env_file)
    oauth, bridge = env.get('CLAUDE_CODE_OAUTH_TOKEN', ''), env.get('OPS_BRAIN_BRIDGE_TOKEN', '')
    if not oauth or not bridge:
        raise SystemExit(f'ops-brain: {cfg.env_file} needs CLAUDE_CODE_OAUTH_TOKEN and OPS_BRAIN_BRIDGE_TOKEN')
    if env.get('ANTHROPIC_API_KEY'):
        raise SystemExit('ops-brain: ANTHROPIC_API_KEY must not be set (subscription only)')
    return {'oauth': oauth, 'bridge': bridge}


def drop_privileges(user):
    pw = pwd.getpwnam(user)
    if pw.pw_uid == 0:
        raise SystemExit('ops-brain: refusing to run as uid 0')
    os.setgroups([])
    os.setgid(pw.pw_gid)
    os.setuid(pw.pw_uid)
    try:
        os.setuid(0)
    except PermissionError:
        pass
    else:
        raise SystemExit('ops-brain: privilege drop failed')
    os.umask(0o077)
    return pw


# ---------------------------------------------------------------- schema check (same subset as backend prompts.py)
def schema_errors(value, schema, path='$'):
    errs = []
    kind = schema.get('type')
    checks = {'object': dict, 'array': list, 'string': str, 'boolean': bool}
    if kind in checks and not isinstance(value, checks[kind]):
        return [f'{path}: expected {kind}']
    if kind == 'integer' and (not isinstance(value, int) or isinstance(value, bool)):
        return [f'{path}: expected integer']
    if 'enum' in schema and value not in schema['enum']:
        errs.append(f'{path}: not in enum')
    if kind == 'integer' and (value < schema.get('minimum', -10 ** 18) or value > schema.get('maximum', 10 ** 18)):
        errs.append(f'{path}: out of range')
    if kind == 'string':
        if len(value) > schema.get('maxLength', 10 ** 9):
            errs.append(f'{path}: too long')
        if len(value) < schema.get('minLength', 0):
            errs.append(f'{path}: too short')
    if kind == 'array':
        if len(value) > schema.get('maxItems', 10 ** 9) or len(value) < schema.get('minItems', 0):
            errs.append(f'{path}: item count')
        for i, item in enumerate(value):
            errs += schema_errors(item, schema.get('items', {}), f'{path}[{i}]')
    if kind == 'object':
        props = schema.get('properties', {})
        errs += [f'{path}: missing {k}' for k in schema.get('required', []) if k not in value]
        if schema.get('additionalProperties') is False:
            errs += [f'{path}: unexpected key' for k in value if k not in props]
        for k, sub in props.items():
            if k in value:
                errs += schema_errors(value[k], sub, f'{path}.{k}')
    return errs


# ---------------------------------------------------------------- claude -p
class UsageLimit(RuntimeError):
    pass


class AuthFailure(RuntimeError):
    pass


def claude_env(oauth, home):
    return {'HOME': str(home), 'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8', 'CLAUDE_CODE_OAUTH_TOKEN': oauth,
            'DISABLE_AUTOUPDATER': '1', 'DISABLE_TELEMETRY': '1', 'DISABLE_ERROR_REPORTING': '1',
            'CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC': '1', 'CLAUDE_CODE_DISABLE_TERMINAL_TITLE': '1'}


def claude_cmd(binary, model, system_prompt, schema, budget_usd):
    return [binary, '-p', '--model', model, '--output-format', 'json', '--json-schema', json.dumps(schema),
            '--tools', '', '--strict-mcp-config', '--setting-sources', '', '--disable-slash-commands',
            '--no-session-persistence', '--system-prompt', system_prompt, '--max-budget-usd', f'{budget_usd:.2f}']


def _usage(data):
    mu = {}
    for m, u in list((data.get('modelUsage') or {}).items())[:4]:
        if isinstance(u, dict):
            mu[str(m)[:48]] = {k: v for k, v in u.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
    out = {'cost_usd': data.get('total_cost_usd'), 'duration_ms': data.get('duration_ms'),
           'duration_api_ms': data.get('duration_api_ms'), 'num_turns': data.get('num_turns'), 'model_usage': mu}
    return {k: v for k, v in out.items() if v not in (None, {})}


def call_claude(cfg, oauth, model, system_prompt, schema, prompt, timeout_s, budget_usd, runner=subprocess.run):
    """-> (structured_output | None, usage, error_code). Raises UsageLimit / AuthFailure."""
    cmd = claude_cmd(cfg.claude, model, system_prompt, schema, budget_usd)
    try:
        out = runner(cmd, input=prompt, capture_output=True, text=True, env=claude_env(oauth, cfg.home),
                     cwd=str(cfg.home), timeout=timeout_s)
    except subprocess.TimeoutExpired:
        return None, {}, 'timeout'
    try:
        data = json.loads(out.stdout or '{}')
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    usage = _usage(data)
    failed = bool(out.returncode or data.get('is_error'))
    text = f"{data.get('result') or ''} {(out.stderr or '')[-500:]}"
    if failed and _LIMIT.search(text):
        raise UsageLimit('usage limit')
    if failed and _AUTH.search(text):
        raise AuthFailure('authentication')
    if failed:
        return None, usage, 'budget' if 'budget' in str(data.get('subtype') or '') else 'cli_error'
    result = data.get('structured_output')
    if not isinstance(result, dict) or schema_errors(result, schema):
        return None, usage, 'invalid_output'
    return result, usage, ''


# ---------------------------------------------------------------- bridge
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class BridgeError(RuntimeError):
    pass


class Bridge:
    def __init__(self, cfg, token, opener=None):
        self.cfg, self.token = cfg, token
        self.opener = opener or urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def call(self, method, path, payload=None, timeout=15):
        req = urllib.request.Request(self.cfg.base_url + path, method=method,
                                     data=json.dumps(payload).encode() if payload is not None else None,
                                     headers={'Authorization': 'Bearer ' + self.token, 'Content-Type': 'application/json'})
        try:
            with self.opener.open(req, timeout=timeout) as resp:
                body = resp.read(512 * 1024)
                return json.loads(body or b'{}')
        except urllib.error.HTTPError as e:
            raise BridgeError(f'http {e.code}') from None
        except (OSError, ValueError, urllib.error.URLError) as e:
            raise BridgeError(type(e).__name__) from None


# ---------------------------------------------------------------- state: daily cap + circuit
def ist_today(now=None):
    return (now or datetime.now(timezone.utc)).astimezone(IST).date().isoformat()


def next_ist_midnight(now=None):
    n = (now or datetime.now(timezone.utc)).astimezone(IST)
    return (n.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)).timestamp()


class State:
    """Shared by the worker threads; persisted (0600) so a restart keeps the day's count and an open circuit."""

    def __init__(self, cfg, path=None, clock=time.time):
        self.cfg, self.clock, self.lock = cfg, clock, threading.Lock()
        self.path = Path(path) if path else cfg.state_dir / 'state.json'
        self.day = ist_today(datetime.fromtimestamp(self.clock(), timezone.utc))
        self.calls, self.state, self.cooldown_until, self.running = 0, 'ready', None, 0
        try:
            saved = json.loads(self.path.read_text())
            if saved.get('day') == self.day:
                self.calls = int(saved.get('calls') or 0)
            if saved.get('cooldown_until') and float(saved['cooldown_until']) > self.clock():
                self.state, self.cooldown_until = saved.get('state') or 'usage_limit', float(saved['cooldown_until'])
        except (OSError, ValueError):
            pass

    def _save(self):
        try:
            tmp = self.path.with_suffix('.tmp')
            tmp.write_text(json.dumps({'day': self.day, 'calls': self.calls, 'state': self.state,
                                       'cooldown_until': self.cooldown_until}))
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
        except OSError:
            pass

    def _roll(self):
        today = ist_today(datetime.fromtimestamp(self.clock(), timezone.utc))
        if today != self.day:
            self.day, self.calls = today, 0
            if self.state == 'daily_cap':
                self.state, self.cooldown_until = 'ready', None
        if self.cooldown_until and self.cooldown_until <= self.clock():
            self.state, self.cooldown_until = 'ready', None

    def paused_for(self):
        """Seconds until claims may resume (0 = ready)."""
        with self.lock:
            self._roll()
            if self.state == 'ready':
                return 0.0
            return max(1.0, (self.cooldown_until or self.clock() + 60) - self.clock())

    def take_call(self):
        """Reserve one model call against the daily cap. False = cap reached (circuit opens until IST midnight)."""
        with self.lock:
            self._roll()
            if self.state != 'ready':
                return False
            if self.calls >= self.cfg.daily_cap:
                self.state = 'daily_cap'
                self.cooldown_until = next_ist_midnight(datetime.fromtimestamp(self.clock(), timezone.utc))
                self._save()
                log('daily_cap', calls=self.calls)
                return False
            self.calls += 1
            self.running += 1
            self._save()
            return True

    def done_call(self):
        with self.lock:
            self.running = max(0, self.running - 1)

    def trip(self, state, seconds):
        with self.lock:
            self.state, self.cooldown_until = state, self.clock() + seconds
            self._save()
        log('circuit_open', state=state, seconds=int(seconds))

    def snapshot(self):
        with self.lock:
            self._roll()
            return {'state': self.state, 'cooldown_until': self.cooldown_until, 'calls_today': self.calls,
                    'running': self.running, 'concurrency': self.cfg.concurrency, 'version': VERSION}


# ---------------------------------------------------------------- one job
def check_job(job, cfg):
    """The job as the backend sent it, bounded. Returns (ok, reason)."""
    if not isinstance(job, dict):
        return False, 'not an object'
    if job.get('kind') not in KINDS or not _MODEL.match(str(job.get('model') or '')):
        return False, 'kind or model'
    if not isinstance(job.get('schema'), dict) or len(json.dumps(job['schema'])) > MAX_SCHEMA:
        return False, 'schema'
    if not isinstance(job.get('system_prompt'), str) or not 20 <= len(job['system_prompt']) <= MAX_SYSTEM:
        return False, 'system prompt'
    if not isinstance(job.get('prompt'), str) or len(job['prompt']) > MAX_PROMPT:
        return False, 'prompt'
    if not isinstance(job.get('lease_token'), str) or not job.get('id'):
        return False, 'identity'
    return True, ''


def run_job(job, cfg, secrets, bridge, state, runner=subprocess.run):
    """Run one claimed job and post the outcome. Returns the outcome code."""
    jid, lease = str(job.get('id')), job.get('lease_token')
    ok, why = check_job(job, cfg)
    if not ok:
        log('job_rejected', reason=why)
        _post_outcome(bridge, jid, {'lease_token': lease, 'error_code': 'invalid_output'}, 'fail')
        return 'rejected'
    timeout = min(cfg.max_timeout_s, max(10, int(job.get('timeout_s') or 60)))
    budget = min(cfg.max_budget_usd, max(0.05, float(job.get('budget_usd') or 0.25)))
    if not state.take_call():
        _post_outcome(bridge, jid, {'lease_token': lease, 'error_code': 'daily_cap'}, 'fail')
        return 'daily_cap'
    started = time.monotonic()
    try:
        result, usage, err = call_claude(cfg, secrets['oauth'], job['model'], job['system_prompt'], job['schema'],
                                         job['prompt'], timeout, budget, runner)
    except UsageLimit:
        state.trip('usage_limit', cfg.cooldown_s)
        _post_outcome(bridge, jid, {'lease_token': lease, 'error_code': 'usage_limit'}, 'fail')
        return 'usage_limit'
    except AuthFailure:
        state.trip('authentication', AUTH_PAUSE_S)
        _post_outcome(bridge, jid, {'lease_token': lease, 'error_code': 'authentication'}, 'fail')
        return 'authentication'
    finally:
        state.done_call()
    log('job_ran', kind=job['kind'], model=job['model'], ms=int((time.monotonic() - started) * 1000),
        ok=not err, error=err or '', cost=float(usage.get('cost_usd') or 0))
    if err:
        _post_outcome(bridge, jid, {'lease_token': lease, 'error_code': err, 'usage': usage}, 'fail')
        return err
    _post_outcome(bridge, jid, {'lease_token': lease, 'result': result, 'usage': usage}, 'complete')
    return 'done'


def _post_outcome(bridge, jid, body, what):
    """One POST, never retried: the backend's lease expiry handles a lost completion (no duplicate model runs)."""
    try:
        bridge.call('POST', f'/internal/ops/brain/jobs/{urllib.parse.quote(jid)}/{what}', body, timeout=30)
    except BridgeError as e:
        log('outcome_post_failed', what=what, error=str(e))


# ---------------------------------------------------------------- loops
def worker_loop(cfg, secrets, bridge, state, stop, runner=subprocess.run):
    while not stop.is_set():
        wait = state.paused_for()
        if wait:
            stop.wait(min(wait, 60))
            continue
        try:
            resp = bridge.call('POST', '/internal/ops/brain/claim', {'wait_s': 25}, timeout=40)
        except BridgeError as e:
            log('claim_failed', error=str(e))
            stop.wait(BRIDGE_PAUSE_S)
            continue
        if not isinstance(resp, dict) or 'job' not in resp:
            log('claim_malformed')
            stop.wait(BRIDGE_PAUSE_S)
            continue
        if resp['job'] is None:
            continue
        run_job(resp['job'], cfg, secrets, bridge, state, runner)


def heartbeat_loop(bridge, state, stop):
    while not stop.is_set():
        try:
            bridge.call('POST', '/internal/ops/brain/heartbeat', state.snapshot(), timeout=10)
        except BridgeError as e:
            log('heartbeat_failed', error=str(e))
        stop.wait(HEARTBEAT_S)


def check(cfg):
    """No HTTP, no model call: the binary, the user, the env file shape (never printed), the state dir."""
    problems = []
    if not os.access(cfg.claude, os.X_OK):
        problems.append(f'claude binary not executable: {cfg.claude}')
    try:
        pw = pwd.getpwnam(cfg.user)
        if pw.pw_uid == 0:
            problems.append('service user is root')
    except KeyError:
        problems.append(f'no user {cfg.user}')
    if os.geteuid() == 0:
        try:
            load_secrets(cfg)
        except SystemExit as e:
            problems.append(str(e))
    if not cfg.home.is_dir():
        problems.append(f'missing HOME {cfg.home}')
    for p in problems:
        log('check_failed', problem=p[:80])
    if problems:
        return 1
    log('check_ok', concurrency=cfg.concurrency, daily_cap=cfg.daily_cap)
    return 0


def smoke(cfg, secrets, runner=subprocess.run):
    """One tiny real call through exactly the job path (haiku, tools off, schema, budget cap). No backend."""
    try:
        result, usage, err = call_claude(cfg, secrets['oauth'], 'haiku', SMOKE_SYSTEM, SMOKE_SCHEMA, SMOKE_PROMPT,
                                         90, 0.10, runner)
    except (UsageLimit, AuthFailure) as e:
        print(json.dumps({'ok': False, 'error': type(e).__name__}))
        return 2
    ok = bool(result and result.get('ok') is True and result.get('echo') == 'pong')
    print(json.dumps({'ok': ok, 'result': result, 'error': err, 'usage': usage}))
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description='CarbonCraft ops-brain worker')
    g = ap.add_mutually_exclusive_group()
    g.add_argument('--check', action='store_true')
    g.add_argument('--smoke', action='store_true')
    g.add_argument('--once', action='store_true')
    args = ap.parse_args(argv)
    cfg = Config().validate()
    if args.check:
        return check(cfg)
    secrets = load_secrets(cfg)
    drop_privileges(cfg.user)
    cfg.home.mkdir(parents=True, exist_ok=True)
    if args.smoke:
        return smoke(cfg, secrets)
    bridge, state, stop = Bridge(cfg, secrets['bridge']), State(cfg), threading.Event()
    if args.once:
        resp = bridge.call('POST', '/internal/ops/brain/claim', {'wait_s': 5}, timeout=20)
        job = resp.get('job') if isinstance(resp, dict) else None
        print(json.dumps({'claimed': bool(job), 'outcome': run_job(job, cfg, secrets, bridge, state) if job else None}))
        return 0
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    log('start', concurrency=cfg.concurrency, daily_cap=cfg.daily_cap, version=VERSION)
    threads = [threading.Thread(target=heartbeat_loop, args=(bridge, state, stop), daemon=True)]
    threads += [threading.Thread(target=worker_loop, args=(cfg, secrets, bridge, state, stop), daemon=True)
                for _ in range(cfg.concurrency)]
    for t in threads:
        t.start()
    while not stop.is_set():
        stop.wait(1)
    try:
        bridge.call('POST', '/internal/ops/brain/heartbeat', {**state.snapshot(), 'state': 'stopped'}, timeout=5)
    except BridgeError:
        pass
    log('stop')
    return 0


if __name__ == '__main__':
    sys.exit(main())
