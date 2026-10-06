import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from cryptography.fernet import Fernet

from renew import renew_session


class RenewalTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        key = Fernet.generate_key()
        self.cipher = Fernet(key)
        (self.directory / "owner-session.key").write_bytes(key)
        self.session = {"company_id": 42, "headers": {"Authorization": "Bearer original"}}
        self.write("owner-session.enc", self.session)
        self.write("owner-login.enc", {"company_id": 42, "email": "seller@example.test", "password": "synthetic"})
        self.write("owner-browser.enc", {"cookies": [
            {"name": "user_device_id", "value": "legitimate-device", "domain": ".shiprocket.in", "path": "/"},
            {"name": "satellizer_token", "value": "expired-token", "domain": ".shiprocket.in", "path": "/"}],
            "origins": [{"origin": "https://app.shiprocket.in", "localStorage": [
                {"name": "ngStorage-USER", "value": "expired"}, {"name": "device", "value": "real"}],
                "sessionStorage": [{"name": "device", "value": "real"}]}]})
        self.driver = MagicMock()
        self.browser = self.driver.chromium.launch.return_value
        self.context = self.browser.new_context.return_value
        self.page = self.context.new_page.return_value
        self.page.url = "https://app.shiprocket.in/newlogin"
        self.context.storage_state.return_value = {"cookies": [], "origins": []}
        self.response = MagicMock(status=200)
        self.response.json.return_value = {"token": "new-valid-synthetic-token"}
        self.page.expect_response.return_value.__enter__.return_value.value = self.response
        self.playwright = MagicMock()
        self.playwright.return_value.__enter__.return_value = self.driver
        self.module = types.ModuleType("playwright.sync_api")
        self.module.sync_playwright = self.playwright

    def write(self, name, value):
        (self.directory / name).write_bytes(self.cipher.encrypt(json.dumps(value).encode()))

    def run_renew(self, identity=(200, {"company_id": 42, "email": "seller@example.test"})):
        with patch.dict(sys.modules, {"playwright": types.ModuleType("playwright"), "playwright.sync_api": self.module}), \
                patch("broker.provider_request", return_value=identity):
            return renew_session(self.directory)

    def test_real_device_retained_and_expired_auth_removed_for_normal_ui_login(self):
        self.assertTrue(self.run_renew())
        state = self.browser.new_context.call_args.kwargs["storage_state"]
        self.assertEqual([cookie["name"] for cookie in state["cookies"]], ["user_device_id"])
        self.assertEqual([item["name"] for item in state["origins"][0]["localStorage"]], ["device"])
        selectors = [call.args[0] for call in self.page.locator.call_args_list]
        self.assertIn('a:has(img[alt="email"])', selectors)
        self.assertIn('input[placeholder="Enter your Email ID"]', selectors)
        saved = json.loads(self.cipher.decrypt((self.directory / "owner-session.enc").read_bytes()))
        self.assertEqual(saved["headers"]["Authorization"], "Bearer new-valid-synthetic-token")
        self.browser.close.assert_called_once()

    def test_mfa_challenge_never_accepted_or_bypassed(self):
        original = (self.directory / "owner-session.enc").read_bytes()
        self.response.json.return_value = {"forced_mfa": True, "token": "new-valid-synthetic-token"}
        self.assertFalse(self.run_renew())
        self.assertEqual((self.directory / "owner-session.enc").read_bytes(), original)
        self.browser.close.assert_called_once()

    def test_foreign_company_or_unvalidated_token_never_replaces_session(self):
        original = (self.directory / "owner-session.enc").read_bytes()
        self.assertFalse(self.run_renew((200, {"company_id": 99, "email": "seller@example.test"})))
        self.assertEqual((self.directory / "owner-session.enc").read_bytes(), original)

    def test_ui_failure_preserves_session_and_closes_browser_without_exception_details(self):
        original = (self.directory / "owner-session.enc").read_bytes()
        self.page.goto.side_effect = RuntimeError("must not be printed")
        self.assertFalse(self.run_renew())
        self.assertEqual((self.directory / "owner-session.enc").read_bytes(), original)
        self.browser.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
