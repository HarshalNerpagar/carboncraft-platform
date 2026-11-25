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


# A limit error is evidence of exhaustion only when the account agrees. A 429 or a "rate limit"
# string with the window below this is a throttle: claims pause briefly and the turn is retried.
CONFIRMED_PERCENT = 99
QUOTA_FRESH_SECONDS = 600       # a stored account read this recent can confirm a limit error
RATE_LIMIT_COOLDOWN = 60        # claims pause this long after an unconfirmed limit error
SUSPECT_TRIP_COUNT = 3          # this many distinct unconfirmed limit errors in a row ...
SUSPECT_TRIP_SPAN = 120         # ... spread over at least this many seconds also trip the circuit
SUSPECT_WINDOW = 600            # older suspects are forgotten
SUSPECT_SPACING = 30            # errors closer than this (parallel slots, a re-fed error) count once


def limit_error(error):
    return "usage_limit" in error or "rate_limited" in error or error == "model_limit_suspect"


def windows(quota):
    return [w for name in ("primary", "secondary") if isinstance(w := (quota or {}).get(name), dict)]


class Circuit:
    """Private locked state shared by chat threads and the separate image service."""
    def __init__(self, home):
        self.path = Path(home) / "subscription-health.json"

    def update(self, *, quota=None, error=None, success=False):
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
            if success:
                # A completed inference proves the account serves: limit errors are no longer consecutive.
                value.pop("limit_suspects", None)
            if quota is not None:
                previously_exhausted = any(w.get("used_percent", 0) >= CONFIRMED_PERCENT for w in windows(value.get("quota")))
                value.update(quota=quota, checked_at=current)
                exhausted = [w["resets_at"] for name in ("primary", "secondary")
                    if (w := quota.get(name)) and w["used_percent"] >= 100 and w["resets_at"] > current]
                if exhausted:
                    value.update(state="usage_limit", cooldown_until=max(exhausted))
                elif (value.get("state") == "usage_limit" and windows(quota)
                    and all(w["used_percent"] < CONFIRMED_PERCENT for w in windows(quota))
                    and (previously_exhausted or (value.get("cooldown_until") or 0) <= current)):
                    # Only a fresh account read can confirm recovery. A clock
                    # passing the expected reset is not evidence of quota access.
                    value.update(state="ready", cooldown_until=None)
            if error:
                if limit_error(error):
                    self._limit_error(value, current)
                elif "authentication" in error or error.startswith("subscription_auth") or error.startswith("secret_"):
                    value.update(state="authentication", cooldown_until=current+300)
                elif error.startswith("bridge_") and value.get("state") == "ready":
                    value.update(state="bridge_unavailable", cooldown_until=max(current+30, value.get("cooldown_until") or 0))
            handle.seek(0)
            json.dump(value, handle)
            handle.truncate()
            handle.flush()
            return value

    @staticmethod
    def _limit_error(value, current):
        """Trip usage_limit only on evidence: a recent account read at the limit, or a run of limit errors.

        One 429 or "rate limit" string at 86% once moved 1,082 chats to the old bot (2026-11-23). Anything short of
        evidence is a throttle: a 60 s claim pause, never an outage. Mirrors the auth path's account re-read.
        A fresh account read with every window below the limit outranks a run of limit errors: on 2026-11-24 and -25
        a burst of 429s at 23% used tripped usage_limit and sent 24 chats to the old menu bot. The run of errors
        counts only when no fresh read says the account has room (the read failed or is older than QUOTA_FRESH_SECONDS).
        """
        suspects = sorted(t for t in value.get("limit_suspects", []) if type(t) is int and current - SUSPECT_WINDOW < t <= current)
        if not suspects or current - suspects[-1] >= SUSPECT_SPACING:
            suspects.append(current)
        full = [w for w in windows(value.get("quota")) if w["used_percent"] >= CONFIRMED_PERCENT]
        fresh = current - (value.get("checked_at") or 0) <= QUOTA_FRESH_SECONDS
        has_room = fresh and bool(windows(value.get("quota"))) and not full
        if (full and fresh) or (not has_room and len(suspects) >= SUSPECT_TRIP_COUNT
                                and suspects[-1] - suspects[0] >= SUSPECT_TRIP_SPAN):
            reset = max([current+300] + [w["resets_at"] for w in full])
            if value.get("state") == "usage_limit":
                reset = max(reset, value.get("cooldown_until") or 0)
            value.update(state="usage_limit", cooldown_until=reset, limit_suspects=[])
        elif value.get("state") in {"ready", "rate_limited", "bridge_unavailable"}:
            value.update(state="rate_limited", limit_suspects=suspects,
                cooldown_until=max(current+RATE_LIMIT_COOLDOWN, value.get("cooldown_until") or 0))
        else:
            value["limit_suspects"] = suspects

    def ready(self):
        return self.update().get("state") == "ready"

    def report(self, bridge):
        value = self.update()
        payload = {key: value[key] for key in ("state", "cooldown_until", "quota") if key in value}
        bridge.post("/runtime-health", payload)
