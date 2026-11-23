#!/usr/bin/env python3
"""Bounded subscription-only bridge workers. Never log customer/model data."""

import argparse
import base64
import binascii
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import stat
import subprocess
import tempfile
import time
import threading
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from concurrent.futures import ThreadPoolExecutor

from runtime_health import Circuit, read_quota


MAX_INPUT_BYTES = 1_000_000
MAX_BRIDGE_BYTES = 9_000_000  # Three bounded high-resolution design references.
MAX_IMAGE_BYTES = 400_000
MAX_IMAGES = 4
MAX_OUTPUT_BYTES = 64_000
ENGINEERING_TIMEOUT_SECONDS = 180  # Renewed engineering lease; separate from customer latency.
MODEL_TIMEOUT_SECONDS = 45
# A chat job may ask for deeper thinking and a longer budget. The backend lease for a chat turn
# is 150 seconds, so 125 is the ceiling that still leaves time to post the answer.
EFFORTS = frozenset({"low", "medium", "high", "xhigh", "max"})
CHAT_TIMEOUT_RANGE = (30, 125)
# The policy is one argv item, "developer_instructions=" + its JSON string. Linux limits a single argv string to
# 131,072 bytes including the NUL (32 pages), so the escaped form is the binding limit; 130,000 leaves a margin.
# The backend (customer_pilot_prompt.py DEVELOPER_BYTE_CAP / DEVELOPER_ARGV_CAP) mirrors these two numbers.
MAX_POLICY_BYTES = 125_000
MAX_POLICY_ARGV_BYTES = 130_000
WORKER_SLOTS = 4
STAFF_TIMEOUT_SECONDS = 90  # Private review remains within the 150-second backend lease.
LEARNING_TIMEOUT_SECONDS = 90  # Read-only background review, within its 120-second lease.
DISABLED_FEATURES = (
    "shell_tool", "unified_exec", "apps", "plugins", "multi_agent",
    "computer_use", "browser_use", "image_generation", "view_image", "hooks",
    "skill_search", "goals", "sleep_tool",
)
ALLOWED_MODELS = frozenset({"gpt-6-astra", "gpt-6.1-sol", "gpt-6-luna", "gpt-5.6-terra", "gpt-5.6-luna"})


class WorkerError(Exception):
    """An explicitly safe error code, never an upstream exception message."""


def log(code, **metrics):
    print(json.dumps({"event": code, **metrics}), flush=True)


def private_read(path, limit):
    # Do not follow links or accept an accidentally world-readable secret.
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as handle:
            info = os.fstat(handle.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
                raise WorkerError("secret_permissions")
            if info.st_uid != os.getuid():
                raise WorkerError("secret_owner")
            data = handle.read(limit + 1)
    except (OSError, ValueError):
        raise WorkerError("secret_unavailable") from None
    if len(data) > limit:
        raise WorkerError("secret_too_large")
    return data


@dataclass(frozen=True)
class Config:
    base_url: str
    token_file: Path
    codex_home: Path
    work_dir: Path
    codex_bin: Path
    home: Path
    poll_seconds: float = 3.0

    @classmethod
    def from_env(cls):
        home = Path(os.environ.get("HOME", "/var/lib/carboncraft-pilot"))
        try:
            config = cls(
                base_url=os.environ.get("CUSTOMER_PILOT_BASE_URL", "http://127.0.0.1:8000").rstrip("/"),
                token_file=Path(os.environ["CUSTOMER_PILOT_TOKEN_FILE"]),
                codex_home=Path(os.environ["CUSTOMER_PILOT_CODEX_HOME"]),
                work_dir=Path(os.environ.get("CUSTOMER_PILOT_WORK_DIR", str(home / "work"))),
                codex_bin=Path(os.environ.get("CUSTOMER_PILOT_CODEX_BIN", "/usr/local/bin/carboncraft-codex")),
                home=home,
                poll_seconds=float(os.environ.get("CUSTOMER_PILOT_POLL_SECONDS", "3")),
            )
        except (KeyError, ValueError):
            raise WorkerError("configuration_invalid") from None
        config.validate()
        return config

    def validate(self):
        try:
            parsed = urllib.parse.urlsplit(self.base_url)
            # Bridge authentication is only sent over host loopback. No proxy use.
            if (parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
                    or parsed.username or parsed.password or parsed.query or parsed.fragment
                    or parsed.path not in {"", "/"}):
                raise WorkerError("bridge_url_invalid")
            if not 1 <= self.poll_seconds <= 60:
                raise WorkerError("poll_interval_invalid")
            if any(not path.is_absolute() for path in
                   (self.home, self.token_file, self.codex_home, self.work_dir, self.codex_bin)):
                raise WorkerError("configuration_paths_invalid")
            if self.home == Path("/root") or self.codex_home == Path("/root/.codex"):
                raise WorkerError("dedicated_home_required")
        except ValueError:
            raise WorkerError("bridge_url_invalid") from None


def check_subscription_auth(config):
    try:
        auth = json.loads(private_read(config.codex_home / "auth.json", 1_000_000))
        if not isinstance(auth, dict):
            raise WorkerError("subscription_auth_required")
        if auth.get("OPENAI_API_KEY") or auth.get("auth_mode") not in {None, "chatgpt"}:
            raise WorkerError("subscription_auth_required")
        tokens = auth.get("tokens")
        if not isinstance(tokens, dict) or not isinstance(tokens.get("access_token"), str) or not tokens["access_token"]:
            raise WorkerError("subscription_auth_required")
    except (ValueError, TypeError):
        raise WorkerError("subscription_auth_invalid") from None


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise WorkerError("bridge_redirect_rejected")


class Bridge:
    def __init__(self, config):
        self.base = config.base_url + "/internal/customer-pilot"
        try:
            self.token = private_read(config.token_file, 4096).decode("ascii").strip()
        except UnicodeError:
            raise WorkerError("bridge_token_invalid") from None
        if not self.token or any(char.isspace() for char in self.token):
            raise WorkerError("bridge_token_invalid")
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def post(self, path, payload, timeout=15):
        request = urllib.request.Request(
            self.base + path, data=json.dumps(payload).encode("utf-8"), method="POST",
            headers={"Authorization": "Bearer " + self.token, "Content-Type": "application/json"},
        )
        try:
            with self.opener.open(request, timeout=timeout) as response:
                raw = response.read(MAX_BRIDGE_BYTES + 1)
            if len(raw) > MAX_BRIDGE_BYTES:
                raise WorkerError("bridge_response_too_large")
            result = json.loads(raw) if raw else {}
            if not isinstance(result, dict):
                raise WorkerError("bridge_response_invalid")
            return result
        except WorkerError:
            raise
        except urllib.error.HTTPError as error:
            # A superseded lease is expected during message bursts, not a network timeout.
            if error.code == 409:
                raise WorkerError("job_superseded") from None
            raise WorkerError("bridge_http_" + str(error.code)) from None
        except (OSError, ValueError, urllib.error.URLError):
            raise WorkerError("bridge_request_failed") from None


def job_identity(job):
    if not isinstance(job, dict):
        raise WorkerError("job_invalid")
    identifier, lease = job.get("id"), job.get("lease_token")
    # IDs form a URL path segment, never arbitrary paths.
    if not isinstance(identifier, str) or not identifier or len(identifier) > 128 or any(
        char not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_" for char in identifier
    ):
        raise WorkerError("job_identity_invalid")
    if not isinstance(lease, str) or not lease or len(lease) > 1024:
        raise WorkerError("job_identity_invalid")
    return identifier, lease


def requested_effort(job):
    """Engineering keeps high. A chat job may name an allowed effort; anything else stays low."""
    if job.get('job_kind') == 'engineering':
        return 'high'
    value = job.get('reasoning_effort')
    return value if isinstance(value, str) and value in EFFORTS else 'low'


def requested_timeout(job, default):
    """A chat job may ask for 30 to 125 seconds; engineering and anything invalid keep the default."""
    value = job.get('timeout_seconds')
    low, high = CHAT_TIMEOUT_RANGE
    if job.get('job_kind') == 'engineering' or type(value) is not int or not low <= value <= high:
        return default
    return value


def model_command(config, job, workspace, schema_path, result_path, image_paths=()):
    command = [str(config.codex_bin), "exec", "--ignore-user-config", "--ignore-rules",
               "--ephemeral", "--skip-git-repo-check", "--sandbox", "read-only",
               "--output-schema", str(schema_path), "--output-last-message", str(result_path),
               "--json", "--color", "never", "-C", str(workspace), "-m", job["model"]]
    for feature in DISABLED_FEATURES:
        command.extend(["--disable", feature])
    effort = requested_effort(job)
    for setting in ('forced_login_method="chatgpt"', 'web_search="disabled"',
                    f'model_reasoning_effort="{effort}"', 'approval_policy="never"'):
        command.extend(["-c", setting])
    if job.get("developer_instructions"):
        # Reviewed policy only; customer text stays in stdin. JSON string syntax
        # is valid TOML basic-string syntax here; no shell interpolation is used.
        command.extend(["-c", "developer_instructions=" + json.dumps(job["developer_instructions"], ensure_ascii=False)])
    for path in image_paths:
        command.extend(["--image", str(path)])
    return command + ["-"]


def studio_check():
    """Startup check of the real-photo lane, only where STUDIO_PYTHON is configured. Never fatal: a missing or damaged
    studio is logged once as studio_unavailable and generated jobs keep running; real-photo jobs then fail as
    design_studio_failed. Returns True when the lane looks usable (or is not configured)."""
    python = os.environ.get("STUDIO_PYTHON")
    if not python:
        return True
    reason = None
    try:
        package = Path(__file__).resolve().parent / "studio"
        if not Path(python).is_file() or not os.access(python, os.X_OK):
            reason = "python_missing"
        elif not (package / "__init__.py").is_file():
            reason = "package_missing"
        else:
            models = Path(os.environ.get("STUDIO_MODELS") or "/usr/local/lib/carboncraft-pilot/studio-models")
            for entry in json.loads((package / "MODELS.json").read_bytes())["models"]:
                path = models / entry["file"]
                if path.is_symlink() or not path.is_file():
                    reason = "model_missing"
                    break
                digest = hashlib.sha256()
                with path.open("rb") as handle:
                    for chunk in iter(lambda: handle.read(1 << 20), b""):
                        digest.update(chunk)
                if digest.hexdigest() != entry["sha256"]:
                    reason = "model_hash_mismatch"
                    break
    except (OSError, ValueError, KeyError, TypeError):
        reason = "check_failed"
    if reason:
        log("studio_unavailable", reason=reason)
    return reason is None


def kill_process_group(process):
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    process.wait()


def _status_number(code):
    """A bare status number counts only beside HTTP/status wording and as its own token.

    A request id (req-9f-401-ab), a fraction of a second (08:09:26.429) or a longer number never counts.
    """
    return re.compile(r"\b(?:http(?:/\d(?:\.\d)?)?|status(?:[_ ]?code)?)\b[^\d\n]{0,20}"
        r"(?<![\w/-])(?<!\d[.:])" + code + r"(?![\w/-])(?![.:]\d)")


STATUS_401, STATUS_429 = _status_number("401"), _status_number("429")
AUTH_WORDS = re.compile(r"unauthori[sz]ed|token (?:has |was |is )?expired|expired (?:access |refresh )?token|invalid[_ ]grant"
    r"|refresh[_ ]token|not logged in|please (?:log|sign) ?in|(?:log|sign)(?:ged|ed)? ?in again"
    r"|authentication (?:failed|required|error)|invalid (?:api key|credentials?)")
# Exhaustion wording is only a suspicion until the account read agrees (limit_outcome); throttle wording never trips.
USAGE_LIMIT_WORDS = re.compile(r"usage limit|usage_limit_reached|usage_limit_exceeded|quota exceeded|insufficient_quota")
RATE_LIMIT_WORDS = re.compile(r"rate limit|rate_limit|too many requests")
LIMIT_CODES = frozenset({"model_usage_limit", "model_rate_limited"})


def read_metrics(events_path, errors_path, started, prompt):
    """Keep numeric usage and fixed event/error categories, never response text."""
    metrics = {"input_bytes": len(prompt.encode("utf-8")), "elapsed_ms": round((time.monotonic() - started) * 1000)}
    raw = events_path.read_bytes()[:2_000_000]
    failure_text = errors_path.read_bytes()[:64000].decode("utf-8", "replace").casefold()
    types = {"thread.started", "turn.started", "turn.completed", "turn.failed", "item.started", "item.completed", "error"}
    for line in raw.splitlines():
        try:
            event = json.loads(line)
            if not isinstance(event, dict):
                continue
            if event.get("type") in types:
                metrics["last_event"] = event["type"]
            if event.get("type") in {"turn.failed", "error"}:
                failure_text += json.dumps(event).casefold()
            if event.get("type") == "turn.completed":
                for key in ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens"):
                    value = (event.get("usage") or {}).get(key)
                    if type(value) is int and 0 <= value < 1_000_000_000:
                        metrics[key] = value
        except (ValueError, TypeError, AttributeError):
            continue
    if USAGE_LIMIT_WORDS.search(failure_text):
        metrics["failure_category"] = "usage_limit"
    elif RATE_LIMIT_WORDS.search(failure_text) or STATUS_429.search(failure_text):
        metrics["failure_category"] = "rate_limited"
    elif AUTH_WORDS.search(failure_text) or STATUS_401.search(failure_text):
        metrics["failure_category"] = "authentication"
    elif "websocket" in failure_text or "stream disconnected" in failure_text or "connection" in failure_text:
        metrics["failure_category"] = "connection"
    return metrics


def prepare_images(job, workspace):
    """Accept bounded gateway bytes, never a model/customer-supplied path or URL."""
    images = job.get('images', [])
    if not isinstance(images, list) or len(images) > MAX_IMAGES:
        raise WorkerError('images_invalid')
    paths = []
    for index, item in enumerate(images, 1):
        if (not isinstance(item, dict) or item.get('label') != f'image_{index}'
            or item.get('mime_type') != 'image/jpeg' or not isinstance(item.get('base64'), str)
            or len(item['base64']) > ((MAX_IMAGE_BYTES + 2) // 3) * 4):
            raise WorkerError('image_invalid')
        try:
            raw = base64.b64decode(item['base64'], validate=True)
        except (ValueError, binascii.Error):
            raise WorkerError('image_invalid') from None
        if (not 0 < len(raw) <= MAX_IMAGE_BYTES or not raw.startswith(b'\xff\xd8\xff')
            or not raw.endswith(b'\xff\xd9') or hashlib.sha256(raw).hexdigest() != item.get('sha256')):
            raise WorkerError('image_invalid')
        path = workspace / f'image_{index}.jpg'
        path.write_bytes(raw)
        path.chmod(0o600)
        paths.append(path)
    return paths


def validate_policy(policy):
    """Reject a policy before launch: raw bytes, and the escaped argv item Codex would be started with."""
    if (not isinstance(policy, str) or len(policy.encode("utf-8")) > MAX_POLICY_BYTES
        or len(("developer_instructions=" + json.dumps(policy, ensure_ascii=False)).encode("utf-8")) > MAX_POLICY_ARGV_BYTES):
        raise WorkerError("policy_invalid")


def infer(config, job, should_continue=None):
    timeout = requested_timeout(job, ENGINEERING_TIMEOUT_SECONDS if job.get("job_kind") == "engineering" else
        LEARNING_TIMEOUT_SECONDS if job.get("job_kind") == "learning" else
        STAFF_TIMEOUT_SECONDS if job.get("job_kind") == "staff" else MODEL_TIMEOUT_SECONDS)
    if job.get("model") not in ALLOWED_MODELS:
        raise WorkerError("model_not_allowed")
    prompt, schema = job.get("prompt"), job.get("schema")
    if not isinstance(prompt, str) or not prompt or len(prompt.encode("utf-8")) > MAX_INPUT_BYTES:
        raise WorkerError("prompt_invalid")
    if not isinstance(schema, dict) or len(json.dumps(schema).encode("utf-8")) > MAX_OUTPUT_BYTES:
        raise WorkerError("schema_invalid")
    validate_policy(job.get("developer_instructions", ""))
    if should_continue and not should_continue():
        raise WorkerError('model_superseded')
    check_subscription_auth(config)
    config.work_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="turn-", dir=config.work_dir) as directory:
        temp = Path(directory)
        workspace = temp / "workspace"
        workspace.mkdir(mode=0o700)
        image_paths = prepare_images(job, workspace)
        schema_path, result_path = temp / "schema.json", temp / "result.json"
        events_path, errors_path = temp / "events.jsonl", temp / "stderr.txt"
        schema_path.write_text(json.dumps(schema, separators=(",", ":")), encoding="utf-8")
        # No bridge credentials, production secrets, API keys, proxy vars, or user
        # configuration reach the model process. Auth comes from dedicated HOME.
        environment = {"HOME": str(config.home), "CODEX_HOME": str(config.codex_home),
                       "PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8"}
        started = time.monotonic()
        with events_path.open("wb") as events, errors_path.open("wb") as errors:
            try:
                process = subprocess.Popen(
                    model_command(config, job, workspace, schema_path, result_path, image_paths),
                    stdin=subprocess.PIPE, stdout=events, stderr=errors,
                    cwd=workspace, env=environment, start_new_session=True,
                )
            except OSError:
                raise WorkerError("model_start_failed") from None
            try:
                if should_continue is None:
                    process.communicate(input=prompt.encode("utf-8"), timeout=timeout)
                else:
                    pending_input = prompt.encode('utf-8')
                    deadline = started + timeout
                    while True:
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            raise subprocess.TimeoutExpired('codex', timeout)
                        try:
                            process.communicate(input=pending_input, timeout=min(3, remaining))
                            break
                        except subprocess.TimeoutExpired:
                            pending_input = None  # communicate resumes its own buffered stdin.
                            if not should_continue():
                                kill_process_group(process)
                                events.flush(); errors.flush()
                                job['_metrics'] = inference_metrics(job, events_path, errors_path, started)
                                raise WorkerError('model_superseded') from None
            except subprocess.TimeoutExpired:
                kill_process_group(process)
                events.flush(); errors.flush()
                job["_metrics"] = inference_metrics(job, events_path, errors_path, started)
                raise WorkerError("model_timeout") from None
            except WorkerError:
                raise
            except BaseException:
                kill_process_group(process)
                raise
        job["_metrics"] = inference_metrics(job, events_path, errors_path, started)
        latency = round((time.monotonic() - started) * 1000)
        if process.returncode != 0:
            raise WorkerError("model_" + job["_metrics"].get("failure_category", "failed"))
        try:
            with result_path.open("rb") as handle:
                raw = handle.read(MAX_OUTPUT_BYTES + 1)
            if len(raw) > MAX_OUTPUT_BYTES:
                raise WorkerError("model_output_too_large")
            proposal = json.loads(raw)
            if not isinstance(proposal, dict):
                raise WorkerError("model_output_invalid")
        except (OSError, ValueError):
            raise WorkerError("model_output_invalid") from None
        return proposal, latency


def inference_metrics(job, events_path, errors_path, started):
    prompt, policy = job["prompt"], job.get("developer_instructions", "")
    metrics = read_metrics(events_path, errors_path, started, policy + prompt)
    metrics.update(policy_bytes=len(policy.encode("utf-8")), context_bytes=len(prompt.encode("utf-8")),
        schema_bytes=len(json.dumps(job["schema"], separators=(",", ":")).encode("utf-8")),
        image_count=len(job.get("images", [])))
    return metrics


USAGE_COUNTERS = ("input_bytes", "elapsed_ms", "input_tokens", "cached_input_tokens", "output_tokens",
    "reasoning_output_tokens", "image_count", "policy_bytes", "context_bytes", "schema_bytes")


def numeric_usage(job):
    return {k: v for k, v in job.get('_metrics', {}).items()
        if k in USAGE_COUNTERS and type(v) is int and 0 <= v < 1_000_000_000}


def record_usage(config, bridge, job, outcome):
    try:
        _record_usage(config, bridge, job, outcome)
    except (OSError, WorkerError):
        # Disk/telemetry trouble must not cause a duplicate commercial attempt.
        log('usage_record_unavailable')


def _record_usage(config, bridge, job, outcome):
    """Accounting cannot authorize actions. Retain a private retryable receipt."""
    identifier, token = job.get("attempt_id"), job.get("attempt_token")
    if not identifier or not token:
        return  # Backward-compatible jobs/isolated no-send evaluations.
    if (not isinstance(identifier, str) or len(identifier) != 36
        or any(c not in "0123456789abcdef-" for c in identifier)
        or not isinstance(token, str) or len(token) != 64
        or any(c not in "0123456789abcdef" for c in token)):
        raise WorkerError("attempt_identity_invalid")
    metrics = numeric_usage(job)
    payload = {"attempt_token": token, "outcome": outcome, "metrics": metrics}
    folder = config.home / "usage-receipts"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder / (identifier + ".json")
    # Persist before transport. Failed receipts contain numeric metrics and the
    # narrow accounting token only, never customer/model text or bridge secrets.
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', dir=folder, prefix='.pending-', delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(payload, handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)
    try:
        bridge.post("/attempts/" + identifier + "/usage", payload, timeout=5)
    except WorkerError:
        log("usage_report_pending", attempt_id=identifier)
    else:
        path.unlink(missing_ok=True)


def flush_usage(config, bridge):
    folder = config.home / "usage-receipts"
    if not folder.exists():
        return
    for path in sorted(folder.glob("*.json"))[:20]:
        identifier = path.stem
        if len(identifier) != 36 or any(c not in "0123456789abcdef-" for c in identifier):
            continue
        try:
            payload = json.loads(private_read(path, 8192))
            if (not isinstance(payload, dict) or set(payload) != {'attempt_token', 'outcome', 'metrics'}
                or payload['outcome'] not in {'completed', 'failed'} or not isinstance(payload['metrics'], dict)):
                raise ValueError('invalid_usage_receipt')
        except (WorkerError, ValueError):
            # A truncated legacy receipt must not indefinitely block the queue.
            path.replace(path.with_suffix('.invalid'))
            log('usage_receipt_invalid', attempt_id=identifier)
            continue
        try:
            bridge.post("/attempts/" + identifier + "/usage", payload, timeout=5)
            path.unlink(missing_ok=True)
        except WorkerError as exc:
            if str(exc) in {'bridge_http_404', 'bridge_http_413', 'bridge_http_422'}:
                path.replace(path.with_suffix('.invalid'))
            log("usage_report_pending", attempt_id=identifier)
            break  # Avoid extending a service outage with repeated requests.


def account_answers(config):
    """One bounded account read, no inference. The caller holds no lock while it runs."""
    try:
        return bool(read_quota(config))
    except Exception:
        return False


def limit_outcome(config, circuit):
    """One bounded account read decides what a limit error means, like the auth path below.

    The circuit trips usage_limit only on evidence (a read at the limit, or a run of limit errors over minutes).
    Anything else is a throttle: model_rate_limited, which pauses claims briefly and is retried by the backend.
    """
    try:
        quota = read_quota(config)
    except Exception:
        quota = None
        log("quota_read_unavailable")
    value = circuit.update(quota=quota, error="model_limit_suspect")
    return "model_usage_limit" if value.get("state") == "usage_limit" else "model_rate_limited"


def process_one(config, bridge, circuit=None):
    # Claim may now execute one deterministic payment/guide provider send.
    response = bridge.post("/claim", {}, timeout=180)
    if "job" not in response:
        raise WorkerError("claim_response_invalid")
    job = response["job"]
    if job is None:
        return False
    identifier, lease = job_identity(job)
    completion_path = {'staff': '/staff/', 'learning': '/learning/', 'payment_proof': '/payment-proofs/'}.get(job.get('job_kind'), '/jobs/')
    def current():
        try:
            status = bridge.post('/attempts/' + job['attempt_id'] + '/status',
                {'attempt_token': job['attempt_token']}, timeout=2)
            return status.get('active') is not False
        except WorkerError:
            # A transient status outage must not discard a valid answer. Final
            # completion/dispatch guards remain authoritative about delivery.
            return True
    try:
        if job.get('attempt_id'):
            proposal, latency = infer(config, job, should_continue=current)
        else:
            proposal, latency = infer(config, job)
    except WorkerError as error:
        code, failure = str(error), error
        if code == "model_authentication" and circuit and account_answers(config):
            # One sign-in error while the account still answers is a blip, not an outage. Do not trip the
            # circuit; report the code the backend already retries once.
            log("auth_failure_transient", job_id=identifier)
            code, failure = "model_connection", WorkerError("model_connection")
        if code in LIMIT_CODES and circuit:
            code = limit_outcome(config, circuit)  # records the suspect itself
            failure = WorkerError(code)
        elif circuit:
            circuit.update(error=code)
        log("inference_failed", job_id=identifier, model=job["model"], error_code=code, **numeric_usage(job))
        record_usage(config, bridge, job, "failed")
        if code == 'model_superseded':
            return True
        # One inference attempt only. Backend decides whether a later, explicitly
        # requested retry is appropriate. No automatic inference fallback.
        body = {"lease_token": lease, "error_code": code}
        if job.get("_metrics"):
            body["metrics"] = job["_metrics"]
        bridge.post(completion_path + identifier + "/fail", body)
        if circuit and code in LIMIT_CODES:
            # Publish the account transition immediately, not at the next poll. The backend holds the
            # failed turn in its queue (never the old menu bot) and answers it when the circuit clears.
            circuit.report(bridge)
        raise failure
    if circuit:
        circuit.update(success=True)
    # A transport error here has ambiguous delivery. Do not retry inference or
    # mark failure: backend lease/outbox recovery owns this reconciliation.
    completion = {
        "lease_token": lease, "proposal": proposal, "model": job["model"], "latency_ms": latency,
    }
    if job.get("_metrics"):
        completion["metrics"] = job["_metrics"]
    # Record completed model work even if a newer inbound invalidates delivery.
    log("inference_completed", job_id=identifier, model=job["model"], **numeric_usage(job))
    record_usage(config, bridge, job, "completed")
    result = bridge.post(completion_path + identifier + "/complete", completion, timeout=180)
    log("job_completed", job_id=identifier, model=job["model"], status=result.get("status"), latency_ms=latency, **numeric_usage(job))
    return True


def worker_loop(config, circuit, stop):
    # Each thread owns its HTTP opener and ephemeral model directory.
    bridge = Bridge(config)
    while not stop.is_set():
        try:
            if circuit.ready():
                process_one(config, bridge, circuit)
        except WorkerError as error:
            if str(error) not in LIMIT_CODES:  # process_one already recorded a limit error once
                circuit.update(error=str(error))
            log(str(error))
        except Exception:
            log("worker_unexpected_error")
            circuit.update(error="bridge_unavailable")
        stop.wait(config.poll_seconds)


def monitor_loop(config, circuit, stop):
    bridge = Bridge(config)
    next_read = 0
    while not stop.is_set():
        if time.monotonic() >= next_read:
            try:
                state = circuit.update(quota=read_quota(config)).get("state")
            except Exception:
                state = None
                log("quota_read_unavailable")
            # While limited, read every minute so a reset (or a false trip) clears promptly.
            next_read = time.monotonic() + (60 if state in {"usage_limit", "rate_limited"} else 300)
        try:
            circuit.report(bridge)
            flush_usage(config, bridge)
        except WorkerError:
            log("runtime_health_report_unavailable")
        stop.wait(30)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="Claim and process at most one job, then exit")
    parser.add_argument("--check", action="store_true", help="Check local configuration/auth only; no model or HTTP calls")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        config = Config.from_env()
        check_subscription_auth(config)
        bridge = Bridge(config)
        if not config.codex_bin.is_file() or not os.access(config.codex_bin, os.X_OK):
            raise WorkerError("codex_binary_unavailable")
        if args.check:
            try:
                studio_check()
            except Exception:
                log("studio_unavailable", reason="check_failed")  # never stops the service
            log("configuration_valid")
            return 0
        circuit = Circuit(config.home)
        if args.once:
            try:
                if circuit.ready():
                    process_one(config, bridge, circuit)
            except WorkerError as error:
                log(str(error))
                return 1
            return 0
        # Check before claiming work so an exhausted account stays queued on restart.
        try:
            circuit.update(quota=read_quota(config))
        except Exception:
            log("quota_read_unavailable")
        stop = threading.Event()
        with ThreadPoolExecutor(max_workers=WORKER_SLOTS + 1, thread_name_prefix="carboncraft") as executor:
            futures = [executor.submit(worker_loop, config, circuit, stop) for _ in range(WORKER_SLOTS)]
            futures.append(executor.submit(monitor_loop, config, circuit, stop))
            try:
                while not stop.wait(1):
                    if any(f.done() for f in futures):
                        raise WorkerError("worker_loop_stopped")
            finally:
                stop.set()
    except WorkerError as error:
        log(str(error))
        return 1
    except KeyboardInterrupt:
        return 0
    except Exception:
        # Tracebacks can contain customer text/HTTP response bodies; never emit.
        log("worker_unexpected_error")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
