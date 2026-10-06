"""Offline effect-safety checks for the owner-only research probe."""
import argparse
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.fernet import Fernet

import shiprocket_dashboard_probe as probe


class ProbeSafetyTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name)
        key = Fernet.generate_key()
        (self.path / "owner-session.key").write_bytes(key)
        session = {"company_id": 42, "headers": {"Authorization": "Bearer synthetic"}}
        (self.path / "owner-session.enc").write_bytes(Fernet(key).encrypt(json.dumps(session).encode()))
        self.account = (200, {"company_id": 42, "mobile": "9876543210"})

    def run_action(self, action):
        return probe.run(argparse.Namespace(action=action, session_dir=self.path))

    def test_company_mismatch_cannot_send(self):
        with patch.object(probe, "request", return_value=(200, {"company_id": 99})) as request:
            self.assertEqual(self.run_action("request-courier-otp")["state"], "login_required")
            self.assertEqual(request.call_count, 1)

    def test_request_uses_owner_phone_and_repeated_action_does_not_resend(self):
        with patch.object(probe, "request", side_effect=[self.account, (200, {"verified": False}), self.account]) as request:
            self.assertEqual(self.run_action("request-courier-otp")["state"], "awaiting_code")
            self.assertTrue(self.run_action("request-courier-otp")["request_reused"])
            mutations = [call for call in request.call_args_list if call.args[1] == "POST"]
            self.assertEqual(len(mutations), 1)
            self.assertEqual(mutations[0].args[3]["phone"], "9876543210")

    def test_empty_success_and_server_error_remain_unknown(self):
        for status, response in ((200, {}), (503, {"error": "synthetic failure"})):
            with self.subTest(status=status):
                (self.path / "courier-otp-trial.json").unlink(missing_ok=True)
                with patch.object(probe, "request", side_effect=[self.account, (status, response), self.account]) as request:
                    self.assertEqual(self.run_action("request-courier-otp")["state"], "request_unknown")
                    self.assertTrue(self.run_action("request-courier-otp")["request_reused"])
                    self.assertEqual(sum(call.args[1] == "POST" for call in request.call_args_list), 1)

    def test_timeout_retains_prewrite_and_cannot_send_again(self):
        with patch.object(probe, "request", side_effect=[self.account, TimeoutError(), self.account]) as request:
            with self.assertRaises(TimeoutError):
                self.run_action("request-courier-otp")
            self.assertEqual(self.run_action("request-courier-otp")["state"], "request_unknown")
            self.assertEqual(sum(call.args[1] == "POST" for call in request.call_args_list), 1)

    def test_confirmation_requires_positive_evidence_and_never_persists_code(self):
        for status, response, expected in ((200, {}, "verification_unknown"),
                (200, {"error": "invalid code"}, "verification_rejected"),
                (503, {}, "verification_unknown"),
                (200, {"verified": True}, "code_accepted")):
            with self.subTest(status=status, response=response):
                (self.path / "courier-otp-trial.json").unlink(missing_ok=True)
                with patch.object(probe, "request", side_effect=[self.account, (200, {"verified": False}), self.account, (status, response)]), \
                        patch.object(probe.sys, "stdin", io.StringIO("123456\n")):
                    self.run_action("request-courier-otp")
                    result = self.run_action("verify-courier-otp")
                    self.assertEqual(result["state"], expected)
                    self.assertFalse(result["pickup_location_modified"])
                self.assertNotIn("123456", (self.path / "courier-otp-trial.json").read_text())

    def test_arbitrary_provider_echo_is_not_in_output(self):
        safe = probe.result(200, {"verified": "123456", "status": {"otp": "123456"}, "status_code": 123456})
        self.assertNotIn("123456", json.dumps(safe))


if __name__ == "__main__":
    unittest.main()
