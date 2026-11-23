"""Offline contract tests; never contact Codex, Meta, or a running backend."""

import contextlib
import io
import json
import os
import re
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

import runtime_health
import worker


class WorkerTests(unittest.TestCase):
    def test_safe_usage_metrics_exclude_model_text(self):
        with tempfile.TemporaryDirectory() as root:
            events, errors = Path(root)/"events", Path(root)/"errors"
            events.write_text('\n'.join([json.dumps({"type":"item.completed","item":{"text":"PRIVATE CUSTOMER TEXT"}}),
                json.dumps({"type":"turn.completed","usage":{"input_tokens":123,"output_tokens":20,"cached_input_tokens":100,"secret":"do not retain"}})]))
            errors.write_text("access token SECRET. WebSocket stream disconnected")
            result=worker.read_metrics(events,errors,worker.time.monotonic(),"private prompt")
            self.assertEqual(result["input_tokens"],123)
            self.assertEqual(result["failure_category"],"connection")
            self.assertNotIn("PRIVATE",json.dumps(result))
            self.assertNotIn("SECRET",json.dumps(result))

    def test_superseded_job_is_distinct_from_bridge_failure(self):
        bridge=worker.Bridge(self.config)
        bridge.opener=Mock()
        bridge.opener.open.side_effect=worker.urllib.error.HTTPError("http://localhost",409,"private",{},None)
        with self.assertRaisesRegex(worker.WorkerError,"^job_superseded$"):
            bridge.post("/claim",{})

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.codex = self.home / ".codex"
        self.codex.mkdir(mode=0o700)
        self.auth = self.codex / "auth.json"
        self.auth.write_text(json.dumps({"auth_mode": "chatgpt", "tokens": {"access_token": "test-only"}}))
        self.auth.chmod(0o600)
        self.token = self.home / "bridge-token"
        self.token.write_text("test-bridge-token")
        self.token.chmod(0o600)
        self.config = worker.Config("http://127.0.0.1:8000", self.token, self.codex,
                                    self.home / "work", Path("/usr/local/bin/carboncraft-codex"), self.home)
        self.job = {"id": "job-123", "lease_token": "lease-123", "model": "gpt-6-astra",
                    "prompt": "Customer input, private.", "schema": {"type": "object"}}

    def test_sol_61_uses_subscription_and_low_effort(self):
        self.job['model'] = 'gpt-6.1-sol'
        with patch.object(worker.subprocess, 'Popen', side_effect=self.fake_process()) as popen:
            result, _ = worker.infer(self.config, self.job)
        command = popen.call_args.args[0]
        self.assertEqual(command[command.index('-m') + 1], 'gpt-6.1-sol')
        self.assertIn('model_reasoning_effort="low"', command)
        self.assertEqual(result, {'reply': 'Hello'})

    def test_engineering_uses_high_without_changing_chat_effort(self):
        self.job.update(model='gpt-6.1-sol', job_kind='engineering')
        with patch.object(worker.subprocess, 'Popen', side_effect=self.fake_process()) as popen:
            worker.infer(self.config, self.job)
        self.assertIn('model_reasoning_effort="high"', popen.call_args.args[0])

    def test_chat_job_may_request_an_allowed_effort_and_otherwise_stays_low(self):
        for requested, expected in [('medium', 'medium'), ('high', 'high'), ('xhigh', 'xhigh'), ('max', 'max'),
                                    ('ultra', 'low'), ('', 'low'), (None, 'low'), (3, 'low'), (['high'], 'low')]:
            command = worker.model_command(self.config, dict(self.job, reasoning_effort=requested), Path('w'), Path('s'), Path('r'))
            self.assertIn(f'model_reasoning_effort="{expected}"', command, requested)

    def test_engineering_keeps_high_whatever_the_job_asks(self):
        job = dict(self.job, job_kind='engineering', reasoning_effort='xhigh', timeout_seconds=40)
        self.assertEqual(worker.requested_effort(job), 'high')
        self.assertEqual(worker.requested_timeout(job, worker.ENGINEERING_TIMEOUT_SECONDS), worker.ENGINEERING_TIMEOUT_SECONDS)

    def test_chat_job_timeout_is_honoured_only_inside_the_lease_safe_range(self):
        for value, expected in [(30, 30), (60, 60), (120, 120), (125, 125), (29, 45), (126, 45), (0, 45), (-5, 45),
                                (True, 45), (90.0, 45), ('90', 45), (None, 45)]:
            process = Mock(returncode=None, pid=12345)
            process.communicate.side_effect = subprocess.TimeoutExpired('codex', expected)
            with patch.object(worker.subprocess, 'Popen', return_value=process), patch.object(worker.os, 'killpg'):
                with self.assertRaisesRegex(worker.WorkerError, 'model_timeout'):
                    worker.infer(self.config, dict(self.job, timeout_seconds=value))
            self.assertEqual(process.communicate.call_args.kwargs['timeout'], expected, value)

    def test_requested_effort_reaches_the_model_process(self):
        job = dict(self.job, model='gpt-6.1-sol', reasoning_effort='xhigh')
        with patch.object(worker.subprocess, 'Popen', side_effect=self.fake_process()) as popen:
            worker.infer(self.config, job)
        self.assertIn('model_reasoning_effort="xhigh"', popen.call_args.args[0])

    def test_policy_up_to_the_raw_cap_is_accepted_and_more_is_not(self):
        self.assertEqual((worker.MAX_POLICY_BYTES, worker.MAX_POLICY_ARGV_BYTES), (125_000, 130_000))
        with patch.object(worker.subprocess, 'Popen', side_effect=self.fake_process()):
            worker.infer(self.config, dict(self.job, developer_instructions='a' * 125_000))
        for policy in ('a' * 125_001, 'é' * 62_501):
            with patch.object(worker.subprocess, 'Popen') as popen, self.assertRaisesRegex(worker.WorkerError, '^policy_invalid$'):
                worker.infer(self.config, dict(self.job, developer_instructions=policy))
            popen.assert_not_called()

    def test_policy_that_would_overflow_one_argv_item_is_rejected_before_launch(self):
        # Escaped quotes and newlines grow the single developer_instructions argument.
        policy = '"\n' * 35_000
        self.assertLessEqual(len(policy.encode()), worker.MAX_POLICY_BYTES)
        with patch.object(worker.subprocess, 'Popen') as popen, self.assertRaisesRegex(worker.WorkerError, '^policy_invalid$'):
            worker.infer(self.config, dict(self.job, developer_instructions=policy))
        popen.assert_not_called()

    def test_the_escaped_argv_item_is_accepted_up_to_exactly_its_limit(self):
        # "developer_instructions=" + a JSON string whose every quote costs two bytes: 25 + 2n bytes in all.
        fits, over = '"' * 64_987, '"' * 64_988
        self.assertEqual(len(('developer_instructions=' + json.dumps(fits)).encode()), worker.MAX_POLICY_ARGV_BYTES - 1)
        self.assertEqual(len(('developer_instructions=' + json.dumps(over)).encode()), worker.MAX_POLICY_ARGV_BYTES + 1)
        with patch.object(worker.subprocess, 'Popen', side_effect=self.fake_process()):
            worker.infer(self.config, dict(self.job, developer_instructions=fits))
        with patch.object(worker.subprocess, 'Popen') as popen, self.assertRaisesRegex(worker.WorkerError, '^policy_invalid$'):
            worker.infer(self.config, dict(self.job, developer_instructions=over))
        popen.assert_not_called()
        # One argv string may not reach 131,072 bytes with its NUL; the cap keeps a margin below that.
        self.assertLess(worker.MAX_POLICY_ARGV_BYTES + 1, 131_072)

    def test_backend_prompt_budget_mirrors_the_worker_caps(self):
        # The backend sizes every policy to these two numbers; they must never drift from the worker's own checks.
        source = (Path(__file__).resolve().parents[1] / 'backend/app/services/customer_pilot_prompt.py').read_text()
        raw, argv = (int(re.search(rf'^{name} = ([\d_]+)', source, re.M).group(1).replace('_', ''))
                     for name in ('DEVELOPER_BYTE_CAP', 'DEVELOPER_ARGV_CAP'))
        self.assertEqual((raw, argv), (worker.MAX_POLICY_BYTES, worker.MAX_POLICY_ARGV_BYTES))

    def test_four_chat_slots_and_the_monitor_thread_run(self):
        executor = Mock()
        executor.__enter__ = Mock(return_value=executor)
        executor.__exit__ = Mock(return_value=False)
        executor.submit.return_value.done.return_value = True
        with patch.object(worker.Config, 'from_env', return_value=self.config), \
             patch.object(worker, 'check_subscription_auth'), patch.object(worker, 'Bridge'), \
             patch.object(worker.Path, 'is_file', return_value=True), patch.object(worker.os, 'access', return_value=True), \
             patch.object(worker, 'read_quota', return_value={}), patch.object(worker, 'ThreadPoolExecutor', return_value=executor) as pool, \
             patch('sys.argv', ['worker']):
            self.assertEqual(worker.main(), 1)
        self.assertEqual(worker.WORKER_SLOTS, 4)
        self.assertEqual(pool.call_args.kwargs['max_workers'], 5)
        targets = [call.args[0] for call in executor.submit.call_args_list]
        self.assertEqual(targets.count(worker.worker_loop), 4)
        self.assertEqual(targets.count(worker.monitor_loop), 1)

    def fake_process(self, result='{"reply": "Hello"}', returncode=0):
        def launch(command, **kwargs):
            Path(command[command.index("--output-last-message") + 1]).write_text(result)
            process = Mock(returncode=returncode, pid=12345)
            process.communicate.return_value = (None, None)
            return process
        return launch

    def test_run_uses_isolated_environment_tools_and_subscription(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "forbidden", "CUSTOMER_PILOT_TOKEN": "secret"}), \
                patch.object(worker.subprocess, "Popen", side_effect=self.fake_process()) as popen:
            proposal, latency = worker.infer(self.config, self.job)
        self.assertEqual(proposal, {"reply": "Hello"})
        self.assertGreaterEqual(latency, 0)
        command = popen.call_args.args[0]
        kwargs = popen.call_args.kwargs
        self.assertEqual(set(kwargs["env"]), {"HOME", "CODEX_HOME", "PATH", "LANG"})
        self.assertEqual(kwargs["env"]["CODEX_HOME"], str(self.codex))
        self.assertNotIn(self.job["prompt"], command)
        self.assertIn('forced_login_method="chatgpt"', command)
        self.assertIn('--ignore-user-config', command)
        self.assertIn('--ignore-rules', command)
        self.assertEqual(command[-1], "-")
        for feature in worker.DISABLED_FEATURES:
            self.assertIn(feature, command)
            self.assertEqual(command[command.index(feature) - 1], "--disable")
        self.assertTrue(kwargs["start_new_session"])
        self.assertEqual(list(self.config.work_dir.iterdir()), [])

    def test_api_key_auth_rejected_before_inference(self):
        self.auth.write_text(json.dumps({"OPENAI_API_KEY": "never-use", "tokens": {"access_token": "x"}}))
        with patch.object(worker.subprocess, "Popen") as popen:
            with self.assertRaisesRegex(worker.WorkerError, "subscription_auth_required"):
                worker.infer(self.config, self.job)
            popen.assert_not_called()

    def test_auth_permissions_rejected(self):
        self.auth.chmod(0o644)
        with self.assertRaisesRegex(worker.WorkerError, "secret_permissions"):
            worker.check_subscription_auth(self.config)

    def test_secret_symlink_rejected(self):
        linked = self.home / "linked"
        linked.symlink_to(self.token)
        with self.assertRaisesRegex(worker.WorkerError, "secret_unavailable"):
            worker.private_read(linked, 100)

    def test_no_external_or_authenticated_bridge_url(self):
        for url in ("https://example.org", "http://127.0.0.1@evil.example", "http://localhost/path", "http://localhost?token=x"):
            bad = worker.Config(url, self.token, self.codex, self.home / "work", self.config.codex_bin, self.home)
            with self.assertRaises(worker.WorkerError):
                bad.validate()

    def test_unknown_model_never_starts(self):
        with patch.object(worker.subprocess, "Popen") as popen:
            with self.assertRaisesRegex(worker.WorkerError, "model_not_allowed"):
                worker.infer(self.config, dict(self.job, model="arbitrary-model"))
            popen.assert_not_called()

    def test_timeout_kills_process_group_and_cleans_files(self):
        process = Mock(returncode=None, pid=12345)
        process.communicate.side_effect = subprocess.TimeoutExpired("codex", 90)
        with patch.object(worker.subprocess, "Popen", return_value=process), patch.object(worker.os, "killpg") as kill:
            with self.assertRaisesRegex(worker.WorkerError, "model_timeout"):
                worker.infer(self.config, self.job)
            kill.assert_called_once_with(12345, worker.signal.SIGKILL)
            process.wait.assert_called_once()
        self.assertEqual(list(self.config.work_dir.iterdir()), [])

    def test_private_tasks_have_bounded_longer_timeout(self):
        for kind, expected in [('staff', 90), ('learning', 90), ('reply', 45)]:
            process = Mock(returncode=None, pid=12345)
            process.communicate.side_effect = subprocess.TimeoutExpired('codex', expected)
            with patch.object(worker.subprocess, 'Popen', return_value=process), patch.object(worker.os, 'killpg'):
                with self.assertRaisesRegex(worker.WorkerError, 'model_timeout'):
                    worker.infer(self.config, dict(self.job, job_kind=kind))
            self.assertEqual(process.communicate.call_args.kwargs['timeout'], expected)

    def test_bad_and_large_results_rejected(self):
        for result, code in (("[]", "model_output_invalid"), ("not json", "model_output_invalid"),
                             ("x" * (worker.MAX_OUTPUT_BYTES + 1), "model_output_too_large")):
            with patch.object(worker.subprocess, "Popen", side_effect=self.fake_process(result)):
                with self.assertRaisesRegex(worker.WorkerError, code):
                    worker.infer(self.config, self.job)

    def test_completion_contract_and_no_prompt_log(self):
        bridge = Mock()
        bridge.post.side_effect = [{"job": self.job}, {"ok": True}]
        output = io.StringIO()
        with patch.object(worker, "infer", return_value=({"reply": "Hi"}, 123)), contextlib.redirect_stdout(output):
            self.assertTrue(worker.process_one(self.config, bridge))
        self.assertEqual(bridge.post.call_args_list[0].args, ("/claim", {}))
        self.assertEqual(bridge.post.call_args_list[1].args, ("/jobs/job-123/complete", {
            "lease_token": "lease-123", "proposal": {"reply": "Hi"}, "model": "gpt-6-astra", "latency_ms": 123}))
        self.assertNotIn("private", output.getvalue())
        self.assertNotIn("lease-123", output.getvalue())

    def test_inference_failure_reported_once_without_retry(self):
        bridge = Mock()
        bridge.post.side_effect = [{"job": self.job}, {}]
        with patch.object(worker, "infer", side_effect=worker.WorkerError("model_timeout")) as infer, \
                contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(worker.WorkerError, "model_timeout"):
                worker.process_one(self.config, bridge)
        infer.assert_called_once()
        self.assertEqual(bridge.post.call_args.args, ("/jobs/job-123/fail", {
            "lease_token": "lease-123", "error_code": "model_timeout"}))

    def failure_category(self, stderr, event=None):
        with tempfile.TemporaryDirectory() as root:
            events, errors = Path(root)/"events", Path(root)/"errors"
            events.write_text(json.dumps(event) if event else "")
            errors.write_text(stderr)
            return worker.read_metrics(events, errors, worker.time.monotonic(), "p").get("failure_category")

    def test_request_ids_and_timestamps_do_not_look_like_status_codes(self):
        for text in ("http error, request id req-9f2e-401-ab12", "status unknown x-request-id: req_4a401b9c",
                "2026-11-02T08:09:26.401Z ERROR codex_core: request failed", "http status at 2026-11-02T08:09:26.429+05:30",
                "status 1401", "status 4010", "http 401.5", "request failed: status 5xx at 08:09:26:401",
                "http error, request id abc-429-def", "2026-11-02T08:09:26.429Z WARN stream closed"):
            self.assertIsNone(self.failure_category(text), text)
        self.assertIsNone(self.failure_category("", {"type": "error", "message": "model failed, request 3f401a9c at 08:09:26.429"}))

    def test_real_authentication_and_rate_limit_text_is_still_recognised(self):
        for text in ("unexpected status 401 Unauthorized", "HTTP 401", "http/1.1 401 error", '{"status":401}', "status code: 401.",
                "Unauthorized", "Your access token has expired", "token expired", "invalid_grant",
                "refresh token was already used", "Not logged in", "please sign in again"):
            self.assertEqual(self.failure_category(text), "authentication", text)
        self.assertEqual(self.failure_category("", {"type": "turn.failed", "error": {"message": "unexpected status 401"}}), "authentication")
        for text in ("HTTP 429", "status code: 429", "http/2 429", "rate limit reached", "Too Many Requests",
                '{"type":"error","code":"rate_limit_exceeded"}'):
            self.assertEqual(self.failure_category(text), "rate_limited", text)  # a throttle, never an outage by itself
        for text in ("usage_limit_reached", "You have hit your usage limit", "HTTP 429 usage limit reached, resets in 3 days"):
            self.assertEqual(self.failure_category(text), "usage_limit", text)  # still only a suspicion until the account agrees
        self.assertEqual(self.failure_category("stream disconnected before completion"), "connection")

    def run_failed_job(self, circuit, error, read):
        bridge = Mock()
        bridge.post.side_effect = [{"job": self.job}, {}, {}]  # claim, fail, and the usage-limit health report
        with patch.object(worker, "infer", side_effect=worker.WorkerError(error)), patch.object(worker, "read_quota", read), \
                contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(worker.WorkerError) as raised:
                worker.process_one(self.config, bridge, circuit)
        return str(raised.exception), bridge.post.call_args_list[1].args[1]["error_code"]

    def test_one_auth_failure_while_the_account_answers_is_transient_and_never_trips_the_circuit(self):
        circuit = worker.Circuit(self.home)
        read = Mock(return_value={"plan_type": "pro"})
        raised, reported = self.run_failed_job(circuit, "model_authentication", read)
        read.assert_called_once()
        self.assertEqual((raised, reported), ("model_connection", "model_connection"))  # the code the backend retries once
        self.assertTrue(circuit.ready())
        self.assertEqual(circuit.update()["state"], "ready")
        # The worker loop also feeds the raised error to the circuit; that must not trip it either.
        circuit.update(error=raised)
        self.assertTrue(circuit.ready())

    def test_auth_failure_trips_the_circuit_when_the_account_read_fails(self):
        for failure in (ValueError("quota_read_timeout"), OSError("codex missing"), {}):
            circuit = worker.Circuit(tempfile.mkdtemp(dir=self.home))
            read = Mock(side_effect=failure) if isinstance(failure, Exception) else Mock(return_value=failure)
            raised, reported = self.run_failed_job(circuit, "model_authentication", read)
            self.assertEqual((raised, reported), ("model_authentication",) * 2)
            self.assertFalse(circuit.ready())
            self.assertEqual(circuit.update()["state"], "authentication")

    def test_only_auth_and_limit_failures_read_the_account(self):
        circuit = worker.Circuit(self.home)
        read = Mock(return_value={"plan_type": "pro"})
        self.assertEqual(self.run_failed_job(circuit, "model_timeout", read), ("model_timeout",) * 2)
        read.assert_not_called()
        self.assertTrue(circuit.ready())

    def quota(self, used, resets_at=None):
        return {"primary": {"used_percent": used, "window_minutes": 10080,
                            "resets_at": resets_at or int(worker.time.time()) + 3 * 86400}}

    def test_a_429_while_the_account_reads_86_percent_is_a_throttle_not_an_outage(self):
        # 2026-11-23 13:23: one 429 at 86% tripped usage_limit and moved 1,082 chats to the old bot.
        for error in ("model_rate_limited", "model_usage_limit"):
            circuit = worker.Circuit(tempfile.mkdtemp(dir=self.home))
            read = Mock(return_value=self.quota(86))
            raised, reported = self.run_failed_job(circuit, error, read)
            read.assert_called_once()
            self.assertEqual((raised, reported), ("model_rate_limited",) * 2)
            state = circuit.update()
            self.assertEqual(state["state"], "rate_limited")
            self.assertLessEqual(state["cooldown_until"] - int(worker.time.time()), runtime_health.RATE_LIMIT_COOLDOWN)
            self.assertFalse(circuit.ready())  # claims pause for about a minute, then resume by themselves
            with patch.object(runtime_health.time, "time", return_value=worker.time.time() + 61):
                self.assertTrue(circuit.ready())

    def test_a_limit_error_with_the_account_at_its_limit_trips_until_the_reset(self):
        circuit = worker.Circuit(self.home)
        reset = int(worker.time.time()) + 2 * 86400
        bridge = Mock()
        bridge.post.side_effect = [{"job": self.job}, {}, {}]
        with patch.object(worker, "infer", side_effect=worker.WorkerError("model_rate_limited")), \
                patch.object(worker, "read_quota", Mock(return_value=self.quota(99.4, reset))), \
                contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(worker.WorkerError, "^model_usage_limit$"):
                worker.process_one(self.config, bridge, circuit)
        self.assertEqual(bridge.post.call_args_list[1].args[1]["error_code"], "model_usage_limit")
        path, payload = bridge.post.call_args_list[2].args
        self.assertEqual((path, payload["state"], payload["cooldown_until"]), ("/runtime-health", "usage_limit", reset))
        # A later read after the window reset clears it; the clock alone never does.
        circuit.update(quota=self.quota(3, reset + 7 * 86400))
        self.assertTrue(circuit.ready())

    def test_repeated_limit_errors_over_two_minutes_trip_even_without_an_account_read(self):
        circuit = worker.Circuit(self.home)
        start = int(worker.time.time())
        outcomes = []
        with patch.object(worker, "read_quota", Mock(side_effect=ValueError("quota_read_timeout"))), \
                contextlib.redirect_stdout(io.StringIO()):
            for offset in (0, 10, 65, 130):  # the 10 s one is a parallel slot: it counts once with the first
                with patch.object(runtime_health.time, "time", return_value=start + offset):
                    outcomes.append(worker.limit_outcome(self.config, circuit))
        self.assertEqual(outcomes, ["model_rate_limited"] * 3 + ["model_usage_limit"])
        with patch.object(runtime_health.time, "time", return_value=start + 131):
            self.assertEqual(circuit.update()["cooldown_until"], start + 130 + 300)

    def test_a_completed_inference_resets_the_run_of_limit_errors(self):
        circuit = worker.Circuit(self.home)
        start = int(worker.time.time())
        with patch.object(worker, "read_quota", Mock(side_effect=ValueError("quota_read_timeout"))), \
                contextlib.redirect_stdout(io.StringIO()):
            for offset in (0, 65):
                with patch.object(runtime_health.time, "time", return_value=start + offset):
                    worker.limit_outcome(self.config, circuit)
            with patch.object(runtime_health.time, "time", return_value=start + 126):
                circuit.update(success=True)
            with patch.object(runtime_health.time, "time", return_value=start + 130):
                self.assertEqual(worker.limit_outcome(self.config, circuit), "model_rate_limited")

    def test_the_worker_loop_does_not_count_a_limit_error_twice(self):
        circuit, stop = Mock(), Mock()
        circuit.ready.return_value = True
        stop.is_set.side_effect = [False, True]
        config = Mock(poll_seconds=3)
        for code, fed in (("model_rate_limited", False), ("model_usage_limit", False), ("model_timeout", True)):
            circuit.update.reset_mock()
            stop.is_set.side_effect = [False, True]
            with patch.object(worker, "Bridge"), patch.object(worker, "process_one", side_effect=worker.WorkerError(code)), \
                    contextlib.redirect_stdout(io.StringIO()):
                worker.worker_loop(config, circuit, stop)
            self.assertEqual(circuit.update.called, fed, code)

    def test_the_account_read_holds_no_circuit_lock_and_leaves_other_threads_running(self):
        circuit = worker.Circuit(self.home)
        seen = []
        def read(config):
            probe = threading.Thread(target=lambda: seen.append(worker.Circuit(self.home).ready()), daemon=True)
            probe.start()
            probe.join(3)
            seen.append(probe.is_alive())
            return {"plan_type": "pro"}
        self.run_failed_job(circuit, "model_authentication", read)
        self.assertEqual(seen, [True, False])  # another worker thread read the circuit while the read ran

    def test_ambiguous_completion_never_reports_fail_or_retries_model(self):
        bridge = Mock()
        bridge.post.side_effect = [{"job": self.job}, worker.WorkerError("bridge_request_failed")]
        with patch.object(worker, "infer", return_value=({"reply": "Hi"}, 1)) as infer:
            with self.assertRaisesRegex(worker.WorkerError, "bridge_request_failed"):
                worker.process_one(self.config, bridge)
        infer.assert_called_once()
        self.assertEqual(bridge.post.call_count, 2)
        self.assertTrue(bridge.post.call_args.args[0].endswith("/complete"))

    def test_no_job_does_not_invoke_model(self):
        bridge = Mock()
        bridge.post.return_value = {"job": None}
        with patch.object(worker, "infer") as infer:
            self.assertFalse(worker.process_one(self.config, bridge))
            infer.assert_not_called()

    def test_policy_is_separate_from_private_customer_stdin(self):
        job = dict(self.job, developer_instructions='Approved policy only')
        with patch.object(worker.subprocess, 'Popen', side_effect=self.fake_process()) as popen:
            worker.infer(self.config, job)
        command = popen.call_args.args[0]
        self.assertIn('developer_instructions="Approved policy only"', command)
        self.assertNotIn(job['prompt'], ' '.join(command))
        self.assertEqual(job['_metrics']['policy_bytes'], len('Approved policy only'))

    def test_usage_persisted_before_superseded_completion_without_rerun(self):
        job = dict(self.job, attempt_id='12345678-1234-1234-1234-123456789abc', attempt_token='a'*64,
            _metrics={'input_tokens':123, 'output_tokens':12, 'private_text':'do not retain'})
        bridge=Mock()
        bridge.post.side_effect=[{'job':job}, {'recorded':True}, worker.WorkerError('job_superseded')]
        with patch.object(worker, 'infer', return_value=({'reply':'Hi'},1)) as infer:
            with self.assertRaisesRegex(worker.WorkerError, 'job_superseded'):
                worker.process_one(self.config, bridge)
        infer.assert_called_once()
        usage=bridge.post.call_args_list[1].args
        self.assertTrue(usage[0].endswith('/usage'))
        self.assertEqual(usage[1]['metrics'], {'input_tokens':123,'output_tokens':12})
        self.assertEqual(list((self.home/'usage-receipts').glob('*.json')), [])

    def test_private_staff_job_uses_separate_completion_route(self):
        job = dict(self.job, job_kind='staff')
        bridge = Mock()
        bridge.post.side_effect = [{'job': job}, {'status': 'ready'}]
        with patch.object(worker, 'infer', return_value=({'answer': 'Private', 'draft': '', 'next_actions': []}, 30)):
            self.assertTrue(worker.process_one(self.config, bridge))
        self.assertEqual(bridge.post.call_args_list[-1].args[0], '/staff/job-123/complete')

    def test_receipt_evidence_uses_separate_completion_route(self):
        job = dict(self.job, job_kind='payment_proof')
        bridge = Mock()
        bridge.post.side_effect = [{'job': job}, {'status': 'ready'}]
        with patch.object(worker, 'infer', return_value=({'answer': 'Private', 'draft': '', 'next_actions': []}, 30)):
            self.assertTrue(worker.process_one(self.config, bridge))
        self.assertEqual(bridge.post.call_args_list[-1].args[0], '/payment-proofs/job-123/complete')

    def test_learning_review_has_no_customer_completion_or_usage_identity(self):
        job = dict(self.job, job_kind='learning', _metrics={'input_tokens': 1200, 'output_tokens': 180})
        bridge = Mock()
        bridge.post.side_effect = [{'job': job}, {'status': 'ready'}]
        proposal = {'summary': 'Review only', 'findings': [], 'lesson_candidates': [], 'questions': [], 'limitations': []}
        with patch.object(worker, 'infer', return_value=(proposal, 30)), contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(worker.process_one(self.config, bridge))
        self.assertEqual([call.args[0] for call in bridge.post.call_args_list], ['/claim', '/learning/job-123/complete'])
        self.assertEqual(bridge.post.call_args_list[-1].args[1]['metrics'], job['_metrics'])

    def test_failed_learning_review_reports_failure_without_customer_action(self):
        job = dict(self.job, job_kind='learning', _metrics={'input_tokens': 900})
        bridge = Mock()
        bridge.post.side_effect = [{'job': job}, {'status': 'retry_wait'}]
        with patch.object(worker, 'infer', side_effect=worker.WorkerError('model_timeout')), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(worker.WorkerError, 'model_timeout'):
                worker.process_one(self.config, bridge)
        self.assertEqual([call.args[0] for call in bridge.post.call_args_list], ['/claim', '/learning/job-123/fail'])
        self.assertEqual(bridge.post.call_args_list[-1].args[1]['metrics'], {'input_tokens': 900})

    def test_failed_usage_transport_is_spooled_and_retried_without_model(self):
        job=dict(self.job, attempt_id='12345678-1234-1234-1234-123456789abc', attempt_token='b'*64,
            _metrics={'input_tokens':123})
        bridge=Mock()
        bridge.post.side_effect=worker.WorkerError('bridge_request_failed')
        worker.record_usage(self.config, bridge, job, 'completed')
        paths=list((self.home/'usage-receipts').glob('*.json'))
        self.assertEqual(len(paths),1)
        self.assertEqual(paths[0].stat().st_mode & 0o777,0o600)
        self.assertNotIn('Customer',paths[0].read_text())
        bridge.post.side_effect=None
        worker.flush_usage(self.config, bridge)
        self.assertFalse(paths[0].exists())

    def test_superseded_before_launch_does_not_start_model(self):
        with patch.object(worker.subprocess, 'Popen') as popen:
            with self.assertRaisesRegex(worker.WorkerError,'model_superseded'):
                worker.infer(self.config,self.job,should_continue=lambda:False)
        popen.assert_not_called()

    def test_corrupt_usage_receipts_do_not_starve_later_reports(self):
        folder=self.home/'usage-receipts';folder.mkdir(mode=0o700)
        for n in range(6):
            path=folder/(f'00000000-0000-0000-0000-{n:012d}.json')
            path.write_text('{broken');path.chmod(0o600)
        good=folder/'ffffffff-ffff-ffff-ffff-ffffffffffff.json'
        good.write_text(json.dumps({'attempt_token':'f'*64,'outcome':'completed','metrics':{'input_tokens':8}}))
        good.chmod(0o600)
        bridge=Mock()
        worker.flush_usage(self.config,bridge)
        bridge.post.assert_called_once()
        self.assertFalse(good.exists())
        self.assertEqual(len(list(folder.glob('*.invalid'))),6)

    def test_superseded_running_model_is_killed_with_metrics(self):
        process=Mock(returncode=None,pid=12345)
        process.communicate.side_effect=subprocess.TimeoutExpired('codex',3)
        checks=iter([True,False])
        with patch.object(worker.subprocess,'Popen',return_value=process), patch.object(worker.os,'killpg') as kill:
            with self.assertRaisesRegex(worker.WorkerError,'model_superseded'):
                worker.infer(self.config,self.job,should_continue=lambda:next(checks))
        kill.assert_called_once()
        self.assertIn('elapsed_ms', self.job['_metrics'])
        self.assertEqual(list(self.config.work_dir.iterdir()),[])

    def test_parallel_inference_keeps_conversation_outputs_isolated(self):
        from concurrent.futures import ThreadPoolExecutor
        import threading
        barrier, workspaces = threading.Barrier(2), []
        def launch(command, **kwargs):
            workspaces.append(kwargs["cwd"])
            result = Path(command[command.index("--output-last-message") + 1])
            process = Mock(returncode=0, pid=12345)
            def communicate(input, timeout):
                barrier.wait(timeout=3)
                result.write_text(json.dumps({"reply": input.decode()}))
            process.communicate.side_effect = communicate
            return process
        jobs = [dict(self.job, prompt="customer-one"), dict(self.job, prompt="customer-two")]
        with patch.object(worker.subprocess, "Popen", side_effect=launch), ThreadPoolExecutor(max_workers=2) as pool:
            replies = list(pool.map(lambda job: worker.infer(self.config, job)[0]["reply"], jobs))
        self.assertEqual(replies, ["customer-one", "customer-two"])
        self.assertEqual(len(set(workspaces)), 2)
        self.assertEqual(list(self.config.work_dir.iterdir()), [])

    def test_malformed_claim_fails_closed(self):
        bridge = Mock()
        bridge.post.return_value = {}
        with self.assertRaisesRegex(worker.WorkerError, "claim_response_invalid"):
            worker.process_one(self.config, bridge)
        with self.assertRaisesRegex(worker.WorkerError, "job_identity_invalid"):
            worker.job_identity(dict(self.job, id="../other"))

    def test_bridge_uses_bearer_and_does_not_log_error_body(self):
        bridge = worker.Bridge(self.config)
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.read.return_value = b'{"job":null}'
        bridge.opener = Mock()
        bridge.opener.open.return_value = response
        self.assertEqual(bridge.post("/claim", {}), {"job": None})
        request = bridge.opener.open.call_args.args[0]
        self.assertEqual(request.headers["Authorization"], "Bearer test-bridge-token")
        bridge.opener.open.side_effect = OSError("PRIVATE SERVER MESSAGE")
        with self.assertRaisesRegex(worker.WorkerError, "^bridge_request_failed$"):
            bridge.post("/claim", {})

    def test_bridge_redirect_rejected(self):
        with self.assertRaisesRegex(worker.WorkerError, "bridge_redirect_rejected"):
            worker.NoRedirect().redirect_request(None, None, 302, "", {}, "http://evil.example")


if __name__ == "__main__":
    unittest.main()

class StudioCheckTests(unittest.TestCase):
    """Startup check of the real-photo lane: informative, never fatal."""

    def layout(self, root, hash_ok=True, python=True):
        models = Path(root) / "models"
        models.mkdir()
        (models / "u2net_human_seg.onnx").write_bytes(b"weights")
        digest = __import__("hashlib").sha256(b"weights").hexdigest() if hash_ok else "0" * 64
        studio = Path(worker.__file__).resolve().parent / "studio"
        manifest = json.dumps({"models": [{"file": "u2net_human_seg.onnx", "sha256": digest}]})
        interpreter = Path(root) / "python"
        if python:
            interpreter.write_text("#!/bin/sh\n")
            interpreter.chmod(0o755)
        return models, interpreter, studio, manifest

    def run_check(self, env, manifest=None, studio_exists=True):
        original = Path.read_bytes
        real_is_file = Path.is_file

        def fake_read(path):
            if path.name == "MODELS.json" and manifest is not None:
                return manifest.encode()
            return original(path)

        def fake_is_file(path):
            if path.name == "__init__.py" and path.parent.name == "studio":
                return studio_exists
            return real_is_file(path)
        with patch.dict(os.environ, env, clear=False), patch.object(Path, "read_bytes", fake_read), \
             patch.object(Path, "is_file", fake_is_file), patch.object(worker, "log") as log:
            result = worker.studio_check()
        return result, [c.args + (c.kwargs,) for c in log.call_args_list]

    def test_not_configured_is_silent(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("STUDIO_PYTHON", None)
            with patch.object(worker, "log") as log:
                self.assertTrue(worker.studio_check())
            log.assert_not_called()

    def test_healthy_studio_is_silent(self):
        with tempfile.TemporaryDirectory() as root:
            models, python, _, manifest = self.layout(root)
            result, logs = self.run_check({"STUDIO_PYTHON": str(python), "STUDIO_MODELS": str(models)}, manifest)
        self.assertTrue(result)
        self.assertEqual(logs, [])

    def test_each_problem_is_logged_once_as_studio_unavailable_and_never_raises(self):
        with tempfile.TemporaryDirectory() as root:
            models, python, _, manifest = self.layout(root)
            bad_manifest = self.layout(tempfile.mkdtemp(dir=root), hash_ok=False)[3]
            cases = {
                "python_missing": ({"STUDIO_PYTHON": str(Path(root) / "nope"), "STUDIO_MODELS": str(models)}, manifest, True),
                "package_missing": ({"STUDIO_PYTHON": str(python), "STUDIO_MODELS": str(models)}, manifest, False),
                "model_missing": ({"STUDIO_PYTHON": str(python), "STUDIO_MODELS": str(Path(root) / "empty")}, manifest, True),
                "model_hash_mismatch": ({"STUDIO_PYTHON": str(python), "STUDIO_MODELS": str(models)}, bad_manifest, True),
                "check_failed": ({"STUDIO_PYTHON": str(python), "STUDIO_MODELS": str(models)}, "not json", True),
            }
            for reason, (env, man, exists) in cases.items():
                with self.subTest(reason=reason):
                    result, logs = self.run_check(env, man, exists)
                    self.assertFalse(result)
                    self.assertEqual(logs, [("studio_unavailable", {"reason": reason})])


class ImageInputTests(unittest.TestCase):
    setUp = WorkerTests.setUp
    fake_process = WorkerTests.fake_process
    def attachment(self):
        import base64, hashlib
        raw=b'\xff\xd8\xffsynthetic-jpeg-for-boundary-test\xff\xd9'
        return {'label':'image_1','mime_type':'image/jpeg','base64':base64.b64encode(raw).decode(),
            'sha256':hashlib.sha256(raw).hexdigest(),'message_id':'test-message'}

    def test_image_is_attached_to_cli_and_removed_after_inference(self):
        self.job['images']=[self.attachment()]
        launch=self.fake_process()
        def inspect(command,**kwargs):
            path=Path(command[command.index('--image')+1])
            self.assertTrue(path.is_file())
            self.assertEqual(path.stat().st_mode & 0o777,0o600)
            self.assertEqual(path.name,'image_1.jpg')
            return launch(command,**kwargs)
        with patch.object(worker.subprocess,'Popen',side_effect=inspect):
            worker.infer(self.config,self.job)
        self.assertEqual(list(self.config.work_dir.iterdir()),[])

    def test_untrusted_or_oversized_images_never_start_model(self):
        for change in ({'sha256':'wrong'},{'base64':'not base64'},{'label':'../../secret'},
                       {'mime_type':'image/svg+xml'},{'base64':'a'*600000}):
            self.job['images']=[self.attachment()|change]
            with patch.object(worker.subprocess,'Popen') as popen:
                with self.assertRaises(worker.WorkerError): worker.infer(self.config,self.job)
                popen.assert_not_called()
        self.job['images']=[self.attachment()]*5
        with self.assertRaises(worker.WorkerError): worker.infer(self.config,self.job)
