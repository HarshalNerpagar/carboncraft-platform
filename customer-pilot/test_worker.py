"""Offline contract tests; never contact Codex, Meta, or a running backend."""

import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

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
