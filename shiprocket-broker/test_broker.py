import contextlib
import io
import json
import tempfile
import threading
import unittest
import uuid
from datetime import datetime, timezone
from pathlib import Path

from cryptography.fernet import Fernet

from broker import Broker, confirmed, positive


class Transport:
    def __init__(self):
        self.calls = []
        self.location = {"id": 7, "company_id": 42, "phone": "9876543210",
            "pickup_location": "CC-SR-IN-test", "phone_verified": 0}
        self.send = (200, {"verified": False})
        self.confirm = (200, {"verified": True})
        self.identity = (200, {"company_id": 42})
        self.activate = True
        self.timeout = False

    def __call__(self, session, method, path, payload=None):
        self.calls.append((method, path, payload))
        if path.startswith("auth/login/user"):
            return self.identity
        if path.startswith("settings/company/pickup-address"):
            return 200, {"data": {"shipping_address": [dict(self.location)]},
                "meta": {"pagination": {"last_page": 1}}}
        if path == "settings/update/shipping-phone":
            if self.timeout:
                raise TimeoutError("synthetic")
            return self.send
        if path == "settings/confirm/otp":
            return self.confirm
        if path == "settings/company/editpickupcode":
            if self.activate:
                self.location["phone_verified"] = 1
            return 200, {"success": True}
        raise AssertionError("Unallowlisted provider operation")


class BrokerTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        key = Fernet.generate_key()
        (self.directory / "owner-session.key").write_bytes(key)
        (self.directory / "owner-session.enc").write_bytes(Fernet(key).encrypt(json.dumps(
            {"company_id": 42, "headers": {"Authorization": "Bearer synthetic"}}).encode()))
        self.transport = Transport()
        self.now = 10000
        self.broker = Broker(self.directory, self.transport, clock=lambda: self.now)
        self.payload = self.challenge()

    def challenge(self):
        return {"challenge_id": str(uuid.uuid4()), "location_id": 7,
            "phone": "9876543210", "pickup_location": "CC-SR-IN-test", "address_digest": "a" * 64,
            "expires_at": datetime.fromtimestamp(self.now + 600, timezone.utc).isoformat()}

    def mutation_count(self, path):
        return sum(call[1] == path for call in self.transport.calls)

    def verify(self):
        return self.broker.verify({"challenge_id": self.payload["challenge_id"], "code": "123456"})

    def test_duplicate_requests_and_second_customer_cannot_replace_challenge(self):
        self.assertEqual(self.broker.request(self.payload)["state"], "awaiting_code")
        self.assertEqual(self.broker.request(self.payload)["state"], "awaiting_code")
        self.assertEqual(self.broker.request(self.challenge())["state"], "busy")
        self.assertEqual(self.mutation_count("settings/update/shipping-phone"), 1)

    def test_concurrent_request_sends_only_once(self):
        results = []
        threads = [threading.Thread(target=lambda: results.append(self.broker.request(self.payload)))
            for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(len(results), 8)
        self.assertEqual(self.mutation_count("settings/update/shipping-phone"), 1)

    def test_lost_send_response_persists_unknown_and_blocks_even_after_expiry(self):
        self.transport.timeout = True
        self.assertEqual(self.broker.request(self.payload)["state"], "unknown")
        self.now += 1000
        self.assertEqual(self.broker.request(self.payload)["state"], "unknown")
        # Past its expiry the uncertain slot is not "busy": waiting cannot free it, an operator must reconcile it.
        self.assertEqual(self.broker.request(self.challenge())["state"], "reconcile_required")
        self.assertEqual(self.broker.release({"challenge_id": self.payload["challenge_id"]})["state"], "unknown")
        self.assertEqual(self.mutation_count("settings/update/shipping-phone"), 1)

    def test_http_send_success_opens_code_entry_without_verifying_location(self):
        for data in ({}, {"success": True}, {"verified": 0}, {"verified": False}):
            with self.subTest(data=data):
                self.transport.send = (200, data)
                payload = self.challenge()
                result = self.broker.request(payload)
                self.assertEqual(result["state"], "awaiting_code")
                self.assertFalse(result["verified"])
                self.assertEqual(self.transport.location["phone_verified"], 0)
                self.assertEqual(self.mutation_count("settings/confirm/otp"), 0)
                self.assertEqual(self.mutation_count("settings/company/editpickupcode"), 0)
                self.now += 601

    def test_application_error_does_not_open_code_entry(self):
        self.transport.send = (200, {"status_code": 500})
        self.assertEqual(self.broker.request(self.payload)["state"], "unknown")
        self.assertEqual(self.verify()["state"], "unknown")
        self.assertEqual(self.mutation_count("settings/confirm/otp"), 0)
        self.assertFalse(positive(200, {"verified": True, "status_code": 500}))
        self.assertFalse(confirmed(200, {"success": True, "status_code": 500}))
        self.assertFalse(confirmed(200, {"success": True, "status_code": "500"}))
        self.assertFalse(confirmed(200, {"success": True, "verified": 0}))
        self.assertFalse(confirmed(200, {"success": True, "verified": "true"}))

    def test_send_receipt_drops_provider_echo_and_records_only_contract_fields(self):
        self.transport.send = (200, {"success": True, "status_code": 123456, "otp": "123456", "phone": "synthetic-private", "message": "123456"})
        self.broker.request(self.payload)
        stored = (self.directory / "broker-journal.json").read_text()
        self.assertNotIn("123456", stored)
        self.assertNotIn("synthetic-private", stored)
        receipt = self.broker.load()["records"][self.payload["challenge_id"]]["send_receipt"]
        self.assertEqual(receipt["http_status"], 200)
        self.assertTrue(receipt["success"])
        self.assertIsNone(receipt['application_status'])

    def test_resend_success_without_verified_flag_retains_genuine_code_gate(self):
        self.broker.request(self.payload)
        self.now += 60
        self.transport.send = (200, {"success": True})
        response = self.broker.resend({"challenge_id": self.payload["challenge_id"], "resend_id": str(uuid.uuid4())})
        self.assertEqual(response["state"], "awaiting_code")
        self.assertFalse(response["verified"])
        self.assertEqual(self.mutation_count("settings/company/editpickupcode"), 0)

    def test_location_identity_and_account_mismatch_prevent_sends(self):
        self.transport.location["phone"] = "9123456789"
        self.assertEqual(self.broker.request(self.payload)["state"], "rejected")
        self.assertEqual(self.mutation_count("settings/update/shipping-phone"), 0)
        self.transport.identity = (200, {"company_id": 99})
        self.assertEqual(self.broker.request(self.payload)["state"], "login_required")

    def test_resend_is_serialized_idempotent_and_retains_original_expiry(self):
        self.broker.request(self.payload)
        original_expiry = self.broker.load()["records"][self.payload["challenge_id"]]["expires"]
        self.now += 60
        payload = {"challenge_id": self.payload["challenge_id"], "resend_id": str(uuid.uuid4())}
        results = []
        threads = [threading.Thread(target=lambda: results.append(self.broker.resend(payload))) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual([result["state"] for result in results], ["awaiting_code"] * 8)
        self.assertEqual(self.mutation_count("settings/update/shipping-phone"), 2)
        self.assertEqual(self.broker.load()["records"][self.payload["challenge_id"]]["expires"], original_expiry)
        self.assertEqual(self.broker.resend(payload)["state"], "awaiting_code")
        self.assertEqual(self.mutation_count("settings/update/shipping-phone"), 2)

    def test_resend_enforces_cooldown_and_maximum_three_total_sends(self):
        self.broker.request(self.payload)
        payload = lambda: {"challenge_id": self.payload["challenge_id"], "resend_id": str(uuid.uuid4())}
        result = self.broker.resend(payload())
        self.assertEqual(result["state"], "busy")
        self.assertGreater(result["retry_after"], 0)
        for _ in range(2):
            self.now += 60
            self.assertEqual(self.broker.resend(payload())["state"], "awaiting_code")
        self.now += 60
        self.assertEqual(self.broker.resend(payload())["state"], "rejected")
        self.assertEqual(self.mutation_count("settings/update/shipping-phone"), 3)

    def test_other_challenge_and_changed_location_cannot_resend(self):
        self.broker.request(self.payload)
        self.now += 60
        self.assertEqual(self.broker.resend({"challenge_id": str(uuid.uuid4()),
            "resend_id": str(uuid.uuid4())})["state"], "rejected")
        self.transport.location["phone"] = "9123456789"
        self.assertEqual(self.broker.resend({"challenge_id": self.payload["challenge_id"],
            "resend_id": str(uuid.uuid4())})["state"], "rejected")
        self.assertEqual(self.mutation_count("settings/update/shipping-phone"), 1)

    def test_lost_resend_response_blocks_slot_and_cannot_repeat_nonce(self):
        self.broker.request(self.payload)
        self.now += 60
        payload = {"challenge_id": self.payload["challenge_id"], "resend_id": str(uuid.uuid4())}
        self.transport.timeout = True
        self.assertEqual(self.broker.resend(payload)["state"], "unknown")
        self.now += 1000
        self.assertEqual(self.broker.resend(payload)["state"], "unknown")
        self.assertEqual(self.broker.resend({**payload, "resend_id": str(uuid.uuid4())})["state"], "unknown")
        self.assertEqual(self.broker.request(self.challenge())["state"], "reconcile_required")  # past expiry
        self.assertEqual(self.mutation_count("settings/update/shipping-phone"), 2)

    def test_resend_already_verified_phone_requires_location_activation_readback(self):
        self.broker.request(self.payload)
        self.now += 60
        self.transport.send = (200, {"verified": True})
        payload = {"challenge_id": self.payload["challenge_id"], "resend_id": str(uuid.uuid4())}
        self.assertEqual(self.broker.resend(payload)["state"], "verified")
        self.assertEqual(self.mutation_count("settings/company/editpickupcode"), 1)
        self.assertEqual(self.broker.resend(payload)["state"], "verified")
        self.assertEqual(self.mutation_count("settings/update/shipping-phone"), 2)

    def test_verified_location_shortcircuits_without_sending(self):
        self.transport.location["phone_verified"] = 1
        result = self.broker.request(self.payload)
        self.assertEqual(result["state"], "already_verified")
        self.assertTrue(result["verified"])
        self.assertEqual(self.mutation_count("settings/update/shipping-phone"), 0)

    def test_confirmation_and_readback_required_and_code_never_persisted(self):
        self.broker.request(self.payload)
        self.assertEqual(self.verify()["state"], "verified")
        self.assertEqual(self.mutation_count("settings/company/editpickupcode"), 1)
        self.assertNotIn("123456", (self.directory / "broker-journal.json").read_text())
        self.assertEqual(self.verify()["state"], "verified")
        self.assertEqual(self.mutation_count("settings/confirm/otp"), 1)

    def test_empty_confirmation_never_activates(self):
        self.broker.request(self.payload)
        self.transport.confirm = (200, {})
        self.assertEqual(self.verify()["state"], "unknown")
        self.assertEqual(self.mutation_count("settings/company/editpickupcode"), 0)

    def test_documented_explicit_confirmation_success_still_requires_readback(self):
        self.broker.request(self.payload)
        self.transport.confirm = (200, {"success": True})
        self.assertEqual(self.verify()["state"], "verified")
        self.assertEqual(self.mutation_count("settings/company/editpickupcode"), 1)
        self.assertFalse(confirmed(200, {"success": True, "verified": False}))
        self.assertFalse(confirmed(200, {"success": "true"}))

    def test_provider_confirmed_code_but_unverified_readback_is_unknown(self):
        self.broker.request(self.payload)
        self.transport.activate = False
        self.assertEqual(self.verify()["state"], "unknown")
        self.assertEqual(self.mutation_count("settings/company/editpickupcode"), 1)
        self.assertEqual(self.broker.request(self.challenge())["state"], "busy")

    def test_wrong_codes_are_bounded_and_no_patch_is_permitted(self):
        self.broker.request(self.payload)
        self.transport.confirm = (422, {"error": "invalid"})
        for _ in range(4):
            self.assertEqual(self.verify()["state"], "rejected")
        self.assertEqual(self.verify()["state"], "attempts_exhausted")
        self.assertEqual(self.verify()["state"], "attempts_exhausted")
        self.assertEqual(self.mutation_count("settings/confirm/otp"), 5)
        self.assertEqual(self.mutation_count("settings/company/editpickupcode"), 0)

    def test_expired_challenge_cannot_verify_and_releases_slot(self):
        self.broker.request(self.payload)
        self.now += 601
        self.assertEqual(self.verify()["state"], "expired")
        self.assertEqual(self.mutation_count("settings/confirm/otp"), 0)
        self.assertEqual(self.broker.request(self.challenge())["state"], "awaiting_code")

    def test_address_change_and_cross_customer_codes_cannot_verify(self):
        self.broker.request(self.payload)
        self.payload["address_digest"] = "b" * 64
        self.assertEqual(self.broker.request(self.payload)["state"], "rejected")
        self.assertEqual(self.broker.verify({"challenge_id": str(uuid.uuid4()), "code": "123456"})["state"], "rejected")
        self.assertEqual(self.mutation_count("settings/confirm/otp"), 0)

    def test_session_renewal_is_prohibited_with_pending_customer_challenge(self):
        self.broker.request(self.payload)
        self.transport.identity = (401, {})
        calls = []
        self.broker.renew = lambda directory: calls.append(directory) or True
        self.assertEqual(self.verify()["state"], "login_required")
        self.assertEqual(calls, [])
        self.assertEqual(self.mutation_count("settings/confirm/otp"), 0)

    def test_expiry_starts_only_one_nonblocking_renewal_and_never_sends_late_otp(self):
        started, finish, done = threading.Event(), threading.Event(), threading.Event()
        calls = []
        self.transport.identity = (401, {})
        def renew(directory):
            calls.append(directory)
            started.set()
            finish.wait(3)
            self.transport.identity = (200, {"company_id": 42})
            done.set()
            return True
        self.broker.renew = renew
        result = self.broker.request(self.payload)
        self.assertEqual(result["state"], "login_required")
        self.assertTrue(started.wait(1))
        self.assertEqual(self.broker.status()["state"], "renewing")
        for _ in range(5):
            self.assertEqual(self.broker.request(self.payload)["state"], "login_required")
        self.assertEqual(calls, [self.directory])
        self.assertEqual(self.mutation_count("settings/update/shipping-phone"), 0)
        self.assertEqual(self.broker.load()["records"], {})
        finish.set()
        self.assertTrue(done.wait(1))
        # Join through the broker mutex only after renewal finalized its journal.
        for thread in threading.enumerate():
            if thread.name == "seller-renewal":
                thread.join(1)
        self.assertEqual(self.broker.status()["state"], "connected")
        self.assertEqual(self.mutation_count("settings/update/shipping-phone"), 0)

    def stuck_slot(self):
        """The 2026-10-14 production case: the code was confirmed but the location readback never showed it."""
        self.broker.request(self.payload)
        self.transport.activate = False
        self.assertEqual(self.verify()["state"], "unknown")
        self.now += 700
        self.transport.calls.clear()

    def test_a_stuck_uncertain_slot_reports_reconcile_required_and_sends_nothing(self):
        self.stuck_slot()
        for _ in range(3):
            self.assertEqual(self.broker.request(self.challenge()),
                {"state": "reconcile_required", "verified": False, "retry_after": 0})
        status = self.broker.status()
        self.assertTrue(status["blocked_unknown"] and status["reconcile_required"])
        self.assertEqual(self.mutation_count("settings/update/shipping-phone"), 0)
        self.assertEqual(self.broker.load()["active"], self.payload["challenge_id"])

    def test_an_uncertain_slot_inside_its_expiry_is_still_busy(self):
        self.broker.request(self.payload)
        self.transport.activate = False
        self.verify()
        self.assertEqual(self.broker.request(self.challenge())["state"], "busy")
        self.assertFalse(self.broker.status()["reconcile_required"])
        self.assertEqual(self.broker.reconcile(apply=True)["result"], "not_stuck")

    def test_reconcile_dry_run_changes_nothing(self):
        self.stuck_slot()
        result = self.broker.reconcile()
        self.assertEqual((result["result"], result["resolution"], result["evidence"]), ("dry_run", "expired", "phone_verified=0"))
        self.assertEqual(self.broker.load()["active"], self.payload["challenge_id"])
        self.assertNotIn("9876543210", json.dumps(result))
        for path in ("settings/update/shipping-phone", "settings/confirm/otp", "settings/company/editpickupcode"):
            self.assertEqual(self.mutation_count(path), 0)

    def test_reconcile_apply_expires_an_unverified_location_and_frees_the_slot(self):
        self.stuck_slot()
        self.assertEqual(self.broker.reconcile(apply=True)["result"], "applied")
        record = self.broker.load()["records"][self.payload["challenge_id"]]
        self.assertEqual((record["state"], record["reconciled_from"]), ("expired", "unknown"))
        self.assertIsNone(self.broker.load()["active"])
        self.assertEqual(self.mutation_count("settings/update/shipping-phone"), 0)
        self.assertEqual(self.broker.request(self.challenge())["state"], "awaiting_code")  # the next customer's code
        self.assertEqual(self.mutation_count("settings/update/shipping-phone"), 1)
        self.assertEqual(self.broker.reconcile(apply=True)["result"], "not_stuck")

    def test_reconcile_apply_marks_a_location_that_did_verify_as_verified(self):
        self.stuck_slot()
        self.transport.location["phone_verified"] = 1
        result = self.broker.reconcile(apply=True)
        self.assertEqual((result["result"], result["resolution"]), ("applied", "verified"))
        self.assertEqual(self.broker.load()["records"][self.payload["challenge_id"]]["state"], "verified")
        self.assertEqual(self.mutation_count("settings/company/editpickupcode"), 0)

    def test_reconcile_needs_a_session_or_an_explicit_no_lookup(self):
        self.stuck_slot()
        self.transport.identity = (401, {})
        renewals = []
        self.broker.renew = lambda directory: renewals.append(directory) or True
        result = self.broker.reconcile(apply=True)
        self.assertEqual((result["result"], result["identity_status"]), ("login_required", 401))
        self.assertEqual(self.broker.load()["active"], self.payload["challenge_id"])
        self.transport.calls.clear()
        result = self.broker.reconcile(apply=True, lookup=False)
        self.assertEqual((result["result"], result["resolution"], result["evidence"]), ("applied", "expired", "not_looked_up"))
        self.assertEqual(self.transport.calls, [])
        self.assertEqual(renewals, [])
        self.assertIsNone(self.broker.load()["active"])

    def test_reconcile_with_nothing_active(self):
        self.assertEqual(self.broker.reconcile(apply=True), {"result": "nothing_active"})

    def test_logs_carry_states_and_short_ids_never_phones_or_codes(self):
        stream = io.StringIO()
        with contextlib.redirect_stderr(stream):
            self.stuck_slot()
            self.broker.request(self.challenge())
            self.broker.reconcile(apply=True)
        text = stream.getvalue()
        self.assertIn('"otp_slot_reconcile_required"', text)
        self.assertIn('"otp_slot_reconciled"', text)
        for secret in ("9876543210", "123456", "synthetic", self.payload["challenge_id"]):
            self.assertNotIn(secret, text)
        for line in text.splitlines():
            json.loads(line)

    def test_false_or_ambiguous_positive_evidence_rejected(self):
        self.assertFalse(positive(200, {"verified": True, "error": "invalid"}))
        self.assertFalse(positive(200, {"verified": 1}))
        self.assertFalse(positive(200, {"success": True}))
        self.assertTrue(positive(200, {"verified": True}))


if __name__ == "__main__":
    unittest.main()
