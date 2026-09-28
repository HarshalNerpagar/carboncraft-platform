"""Bounded, read-only subscription monitoring and a cross-worker circuit breaker."""
import fcntl
import json
import math
import os
from pathlib import Path
import select
import signal
import subprocess
import time


def sanitize_quota(result):
    raw = result.get("rateLimits") or {}
    quota = {}
    if raw.get("planType") in {"free", "go", "plus", "pro", "team", "business", "enterprise", "edu"}:
        quota["plan_type"] = raw["planType"]
    for name in ("primary", "secondary"):
        window = raw.get(name)
        if not isinstance(window, dict):
            continue
        used, duration, reset = (window.get(k) for k in ("usedPercent", "windowDurationMins", "resetsAt"))
        if (type(used) not in (int, float) or not math.isfinite(used) or not 0 <= used <= 100
                or type(duration) is not int or not 0 < duration <= 525600
                or type(reset) is not int or reset < 0):
            continue
        quota[name] = {"used_percent": used, "window_minutes": duration, "resets_at": reset}
    return quota


def read_quota(config, timeout=20):
    """No inference, token refresh request, credit purchase or account identifiers."""
    process = subprocess.Popen([str(config.codex_bin), "app-server", "--stdio"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        env={"HOME": str(config.home), "CODEX_HOME": str(config.codex_home),
             "PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8"}, start_new_session=True)
    def send(message):
        process.stdin.write((json.dumps(message) + "\n").encode())
        process.stdin.flush()
    try:
        send({"id": 1, "method": "initialize", "params": {"clientInfo": {
            "name": "carboncraft_subscription_health", "version": "1.0"}}})
        deadline, buffer, total = time.monotonic() + timeout, b"", 0
        while time.monotonic() < deadline:
            if not select.select([process.stdout], [], [], min(1, max(0, deadline-time.monotonic())))[0]:
                continue
            chunk = os.read(process.stdout.fileno(), 65536)
            if not chunk:
                break
            total += len(chunk)
            if total > 1_000_000:
                break
            buffer += chunk
            while b"\n" in buffer:
                line, buffer = buffer.split(b"\n", 1)
                message = json.loads(line)
                if message.get("id") == 1:
                    if "error" in message:
                        raise ValueError("quota_initialization_failed")
                    send({"method": "initialized", "params": {}})
                    send({"id": 2, "method": "account/rateLimits/read"})
                elif message.get("id") == 2:
                    quota = sanitize_quota(message.get("result") or {})
                    if not quota:
                        raise ValueError("quota_unavailable")
                    return quota
        raise ValueError("quota_read_timeout")
    finally:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait()


class Circuit:
    """Private locked state shared by chat threads and the separate image service."""
    def __init__(self, home):
        self.path = Path(home) / "subscription-health.json"

    def update(self, *, quota=None, error=None):
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "r+") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            try:
                value = json.loads(handle.read(16000) or "{}")
            except ValueError:
                value = {}
            current = int(time.time())
            if (value.get("cooldown_until") or 0) <= current and value.get("state") != "usage_limit":
                value.update(state="ready", cooldown_until=None)
            if quota is not None:
                previously_exhausted = any(w.get("used_percent", 0) >= 100
                    for name in ("primary", "secondary") if (w := value.get("quota", {}).get(name)))
                value.update(quota=quota, checked_at=current)
                exhausted = [w["resets_at"] for name in ("primary", "secondary")
                    if (w := quota.get(name)) and w["used_percent"] >= 100 and w["resets_at"] > current]
                if exhausted:
                    value.update(state="usage_limit", cooldown_until=max(exhausted))
                elif (value.get("state") == "usage_limit" and any(name in quota for name in ("primary", "secondary"))
                    and all(w["used_percent"] < 100 for name in ("primary", "secondary") if (w := quota.get(name)))
                    and (previously_exhausted or (value.get("cooldown_until") or 0) <= current)):
                    # Only a fresh account read can confirm recovery. A clock
                    # passing the expected reset is not evidence of quota access.
                    value.update(state="ready", cooldown_until=None)
            if error:
                if "usage_limit" in error:
                    reset = max([current+300] + [w["resets_at"] for name in ("primary", "secondary")
                        if (w := value.get("quota", {}).get(name)) and w["used_percent"] >= 100])
                    value.update(state="usage_limit", cooldown_until=reset)
                elif "authentication" in error or error.startswith("subscription_auth") or error.startswith("secret_"):
                    value.update(state="authentication", cooldown_until=current+300)
                elif error.startswith("bridge_") and value.get("state") == "ready":
                    value.update(state="bridge_unavailable", cooldown_until=max(current+30, value.get("cooldown_until") or 0))
            handle.seek(0)
            json.dump(value, handle)
            handle.truncate()
            handle.flush()
            return value

    def ready(self):
        return self.update().get("state") == "ready"

    def report(self, bridge):
        value = self.update()
        payload = {key: value[key] for key in ("state", "cooldown_until", "quota") if key in value}
        bridge.post("/runtime-health", payload)
