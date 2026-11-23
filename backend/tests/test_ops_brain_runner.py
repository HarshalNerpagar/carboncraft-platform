"""ops/brain-runner/runner.py (host worker, stdlib) with subprocess and the bridge mocked: no claude call, no HTTP.
Covers the CLI command (tools off, schema, no API key, token only in env), output validation, usage-limit and auth
circuits, the daily cap, the no-retry contract, job bounds, the loopback-only bridge and the env-file checks."""
import importlib.util
import json
import os
import subprocess
import sys
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.services.ops.brain import prompts

_PATH = Path(__file__).resolve().parents[2] / "ops/brain-runner/runner.py"
_spec = importlib.util.spec_from_file_location("ops_brain_runner", _PATH)
R = importlib.util.module_from_spec(_spec)
sys.modules["ops_brain_runner"] = R
_spec.loader.exec_module(R)

GOOD = {"kind": "made", "order_ref": "5678", "amount": 0, "service": "none", "confidence": "high", "lang": "mr"}
TOKEN = "sk-ant-oat-FAKE-not-a-real-token"


def cfg(tmp_path, **env):
    base = {"OPS_BRAIN_STATE_DIR": str(tmp_path), "OPS_BRAIN_CLAUDE_BIN": "/bin/claude-fake", "OPS_BRAIN_DAILY_CAP": "3"}
    base.update(env)
    c = R.Config(base).validate()
    c.home.mkdir(parents=True, exist_ok=True)
    return c


class Proc:
    def __init__(self, stdout="", stderr="", returncode=0):
        self.stdout, self.stderr, self.returncode = stdout, stderr, returncode


def fake_cli(payload=None, *, rc=0, stderr="", raise_timeout=False, calls=None):
    def run(cmd, **kw):
        if calls is not None:
            calls.append((cmd, kw))
        if raise_timeout:
            raise subprocess.TimeoutExpired(cmd, kw.get("timeout"))
        return Proc(json.dumps(payload) if payload is not None else "", stderr, rc)
    return run


def ok_payload(result=GOOD):
    return {"type": "result", "subtype": "success", "is_error": False, "structured_output": result,
            "total_cost_usd": 0.0031, "duration_ms": 1800, "duration_api_ms": 1500, "num_turns": 1,
            "modelUsage": {"claude-haiku-x": {"inputTokens": 900, "outputTokens": 40, "costUSD": 0.0031, "note": "x"}},
            "result": "SECRET MODEL TEXT"}


def job(**over):
    j = {"id": "11111111-1111-1111-1111-111111111111", "kind": "intent", "model": "haiku",
         "schema": prompts.SCHEMAS["ops_intent_v1"], "system_prompt": prompts.INTENT_PROMPT,
         "prompt": json.dumps({"message": "[phone …5678] remaining payment"}), "timeout_s": 60, "budget_usd": 0.25,
         "lease_token": "a" * 48}
    j.update(over)
    return j


class FakeBridge:
    def __init__(self, claims=()):
        self.posts, self.claims = [], list(claims)

    def call(self, method, path, payload=None, timeout=15):
        self.posts.append((method, path, payload))
        if path.endswith("/claim"):
            return {"job": self.claims.pop(0) if self.claims else None}
        return {"ok": True}


# ---------------------------------------------------------------- the CLI call
def test_command_is_tool_free_schema_bound_and_subscription_only(tmp_path):
    c = cfg(tmp_path)
    calls = []
    result, usage, err = R.call_claude(c, TOKEN, "haiku", prompts.INTENT_PROMPT, prompts.SCHEMAS["ops_intent_v1"],
                                       "{}", 60, 0.25, fake_cli(ok_payload(), calls=calls))
    assert result == GOOD and err == ""
    cmd, kw = calls[0]
    assert cmd[:3] == ["/bin/claude-fake", "-p", "--model"] and cmd[3] == "haiku"
    i = cmd.index("--tools")
    assert cmd[i + 1] == ""
    for flag in ("--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence", "--json-schema",
                 "--system-prompt", "--max-budget-usd"):
        assert flag in cmd
    assert cmd[cmd.index("--setting-sources") + 1] == ""
    assert cmd[cmd.index("--output-format") + 1] == "json"
    assert TOKEN not in " ".join(cmd)                               # never in argv
    assert kw["env"]["CLAUDE_CODE_OAUTH_TOKEN"] == TOKEN and "ANTHROPIC_API_KEY" not in kw["env"]
    assert kw["env"]["HOME"] == str(c.home) and kw["input"] == "{}" and kw["timeout"] == 60
    assert usage["cost_usd"] == 0.0031 and usage["model_usage"]["claude-haiku-x"] == {"inputTokens": 900,
                                                                                    "outputTokens": 40, "costUSD": 0.0031}
    assert "SECRET" not in json.dumps(usage)


@pytest.mark.parametrize("payload,rc,stderr,err", [
    ({**ok_payload(), "structured_output": {"kind": "made"}}, 0, "", "invalid_output"),
    ({**ok_payload(), "structured_output": None}, 0, "", "invalid_output"),
    (None, 1, "boom", "cli_error"),
    ({"is_error": True, "subtype": "error_max_budget_usd", "result": "budget exceeded"}, 1, "", "budget"),
])
def test_bad_outputs_fail_without_retry(tmp_path, payload, rc, stderr, err):
    calls = []
    out = R.call_claude(cfg(tmp_path), TOKEN, "haiku", "x" * 30, prompts.SCHEMAS["ops_intent_v1"], "{}", 60, 0.25,
                        fake_cli(payload, rc=rc, stderr=stderr, calls=calls))
    assert out[0] is None and out[2] == err and len(calls) == 1


def test_timeout_usage_limit_and_auth(tmp_path):
    c = cfg(tmp_path)
    s = prompts.SCHEMAS["ops_intent_v1"]
    assert R.call_claude(c, TOKEN, "haiku", "x" * 30, s, "{}", 5, 0.25, fake_cli(raise_timeout=True))[2] == "timeout"
    with pytest.raises(R.UsageLimit):
        R.call_claude(c, TOKEN, "haiku", "x" * 30, s, "{}", 5, 0.25,
                      fake_cli({"is_error": True, "result": "Claude AI usage limit reached|1764000000"}, rc=1))
    with pytest.raises(R.AuthFailure):
        R.call_claude(c, TOKEN, "haiku", "x" * 30, s, "{}", 5, 0.25, fake_cli(None, rc=1, stderr="Invalid API key · Please run /login"))


# ---------------------------------------------------------------- jobs end to end (fake CLI, fake bridge)
def test_run_job_completes_once(tmp_path):
    c, b = cfg(tmp_path), FakeBridge()
    st = R.State(c)
    assert R.run_job(job(), c, {"oauth": TOKEN}, b, st, fake_cli(ok_payload())) == "done"
    (_, path, body), = b.posts
    assert path.endswith("/jobs/11111111-1111-1111-1111-111111111111/complete") and body["result"] == GOOD
    assert body["lease_token"] == "a" * 48 and body["usage"]["cost_usd"] == 0.0031
    assert st.snapshot()["calls_today"] == 1 and st.snapshot()["running"] == 0


def test_usage_limit_opens_the_circuit_and_reports(tmp_path):
    c, b = cfg(tmp_path, OPS_BRAIN_USAGE_COOLDOWN_S="600"), FakeBridge()
    st = R.State(c)
    out = R.run_job(job(), c, {"oauth": TOKEN}, b, st, fake_cli({"is_error": True, "result": "rate limit"}, rc=1))
    assert out == "usage_limit" and b.posts[-1][2]["error_code"] == "usage_limit"
    snap = st.snapshot()
    assert snap["state"] == "usage_limit" and snap["cooldown_until"] > datetime.now(timezone.utc).timestamp() + 500
    assert st.paused_for() > 500
    assert R.State(c).snapshot()["state"] == "usage_limit"         # survives a restart
    calls = []
    assert R.run_job(job(), c, {"oauth": TOKEN}, b, st, fake_cli(ok_payload(), calls=calls)) == "daily_cap"
    assert not calls                                               # no model call while the circuit is open


def test_daily_cap_until_ist_midnight(tmp_path):
    c, b = cfg(tmp_path, OPS_BRAIN_DAILY_CAP="2"), FakeBridge()
    now = [datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc).timestamp()]
    st = R.State(c, clock=lambda: now[0])
    for _ in range(2):
        assert R.run_job(job(), c, {"oauth": TOKEN}, b, st, fake_cli(ok_payload())) == "done"
    assert R.run_job(job(), c, {"oauth": TOKEN}, b, st, fake_cli(ok_payload())) == "daily_cap"
    assert st.snapshot()["state"] == "daily_cap"
    midnight_ist = datetime(2026, 11, 24, 18, 30, tzinfo=timezone.utc).timestamp()
    assert st.cooldown_until == midnight_ist
    now[0] = midnight_ist + 60
    assert st.paused_for() == 0 and st.snapshot()["calls_today"] == 0


@pytest.mark.parametrize("over", [
    {"kind": "shell"}, {"model": "gpt-6"}, {"model": "haiku; rm -rf /"}, {"schema": "x"}, {"system_prompt": "short"},
    {"prompt": "x" * 70_000}, {"lease_token": None},
])
def test_out_of_bounds_jobs_are_refused_without_a_model_call(tmp_path, over):
    c, b, calls = cfg(tmp_path), FakeBridge(), []
    assert R.run_job(job(**over), c, {"oauth": TOKEN}, b, R.State(c), fake_cli(ok_payload(), calls=calls)) == "rejected"
    assert not calls and b.posts[-1][1].endswith("/fail")


def test_job_limits_are_capped_by_the_worker(tmp_path):
    c, calls = cfg(tmp_path, OPS_BRAIN_MAX_TIMEOUT_S="90", OPS_BRAIN_MAX_BUDGET_USD="0.5"), []
    R.run_job(job(timeout_s=10_000, budget_usd=99), c, {"oauth": TOKEN}, FakeBridge(), R.State(c),
              fake_cli(ok_payload(), calls=calls))
    cmd, kw = calls[0]
    assert kw["timeout"] == 90 and cmd[cmd.index("--max-budget-usd") + 1] == "0.50"


def test_a_lost_completion_is_not_retried(tmp_path):
    class Down(FakeBridge):
        def call(self, method, path, payload=None, timeout=15):
            self.posts.append(path)
            raise R.BridgeError("http 502")
    c, b, calls = cfg(tmp_path), Down(), []
    assert R.run_job(job(), c, {"oauth": TOKEN}, b, R.State(c), fake_cli(ok_payload(), calls=calls)) == "done"
    assert len(calls) == 1 and len(b.posts) == 1


def test_worker_loop_claims_runs_and_stops(tmp_path):
    c = cfg(tmp_path)
    stop = threading.Event()

    class B(FakeBridge):
        def call(self, method, path, payload=None, timeout=15):
            out = super().call(method, path, payload, timeout)
            if path.endswith("/complete"):
                stop.set()
            return out
    b = B(claims=[job()])
    R.worker_loop(c, {"oauth": TOKEN}, b, R.State(c), stop, fake_cli(ok_payload()))
    assert [p for _, p, _ in b.posts] == ["/internal/ops/brain/claim",
                                          "/internal/ops/brain/jobs/11111111-1111-1111-1111-111111111111/complete"]
    assert b.posts[0][2] == {"wait_s": 25}


def test_smoke(tmp_path, capsys):
    c = cfg(tmp_path)
    assert R.smoke(c, {"oauth": TOKEN}, fake_cli(ok_payload({"ok": True, "echo": "pong"}))) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] and out["usage"]["cost_usd"] == 0.0031 and TOKEN not in json.dumps(out)
    assert R.smoke(c, {"oauth": TOKEN}, fake_cli({"is_error": True, "result": "usage limit"}, rc=1)) == 2


# ---------------------------------------------------------------- config, bridge, secrets
@pytest.mark.parametrize("url,ok", [
    ("http://127.0.0.1:8001", True), ("http://localhost:8001", True), ("https://127.0.0.1:8001", False),
    ("http://api-dashboard.carboncraft.in", False), ("http://127.0.0.1:8001/x", False),
])
def test_bridge_must_be_loopback_http(tmp_path, url, ok):
    c = R.Config({"OPS_BRAIN_BASE_URL": url, "OPS_BRAIN_STATE_DIR": str(tmp_path)})
    if ok:
        c.validate()
    else:
        with pytest.raises(SystemExit):
            c.validate()


def test_concurrency_is_one_or_two(tmp_path):
    assert R.Config({"OPS_BRAIN_CONCURRENCY": "8"}).concurrency == 2
    assert R.Config({"OPS_BRAIN_CONCURRENCY": "0"}).concurrency == 1


def test_bridge_sends_bearer_and_maps_errors(tmp_path):
    import io
    import urllib.error
    seen = []

    class Opener:
        def __init__(self, fail=None):
            self.fail = fail

        def open(self, req, timeout=None):
            seen.append(req)
            if self.fail:
                raise self.fail
            return io.BytesIO(b'{"job": null}')
    c = cfg(tmp_path)
    assert R.Bridge(c, "bridge-tok", Opener()).call("POST", "/internal/ops/brain/claim", {"wait_s": 25}) == {"job": None}
    assert seen[0].get_header("Authorization") == "Bearer bridge-tok" and seen[0].full_url.startswith("http://127.0.0.1")
    with pytest.raises(R.BridgeError):
        R.Bridge(c, "t", Opener(urllib.error.HTTPError("u", 401, "no", {}, None))).call("POST", "/x", {})
    with pytest.raises(R.BridgeError):
        R.Bridge(c, "t", Opener(OSError("refused"))).call("POST", "/x", {})


def test_env_file_checks(tmp_path):
    p = tmp_path / "claude-ops.env"
    p.write_text("export CLAUDE_CODE_OAUTH_TOKEN='abc'\nOPS_BRAIN_BRIDGE_TOKEN=\"def\"\n# comment\n")
    os.chmod(p, 0o644)
    with pytest.raises(SystemExit):
        R.read_env_file(p)                                         # group/other readable
    os.chmod(p, 0o600)
    if os.geteuid() == 0 and p.stat().st_uid == 0:
        assert R.read_env_file(p) == {"CLAUDE_CODE_OAUTH_TOKEN": "abc", "OPS_BRAIN_BRIDGE_TOKEN": "def"}
    else:
        with pytest.raises(SystemExit):
            R.read_env_file(p)                                     # not root-owned
    link = tmp_path / "link.env"
    link.symlink_to(p)
    with pytest.raises(SystemExit):
        R.read_env_file(link)


def test_runner_schema_check_matches_the_backend():
    for name, schema in prompts.SCHEMAS.items():
        for value in ({}, {"kind": 1}, GOOD, {"answer": "x", "order_numbers": [], "unknown": False, "confidence": "low"}):
            assert bool(R.schema_errors(value, schema)) == bool(prompts.schema_errors(value, schema)), (name, value)


def test_logs_carry_no_text(capsys):
    R.log("job_ran", kind="intent", error="x" * 200, prompt={"secret": 1})
    line = json.loads(capsys.readouterr().err)
    assert "prompt" not in line and "error" not in line and line["kind"] == "intent"


def test_ist_helpers():
    t = datetime(2026, 11, 24, 19, 0, tzinfo=timezone.utc)          # 00:30 IST on the 25th
    assert R.ist_today(t) == "2026-11-25"
    assert R.next_ist_midnight(t) == (datetime(2026, 11, 25, 18, 30, tzinfo=timezone.utc)).timestamp()
    assert timedelta(hours=5, minutes=30) == R.IST.utcoffset(None)
