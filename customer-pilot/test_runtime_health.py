"""Offline quota and cross-process cooldown contracts; never call the provider."""
import json
from pathlib import Path
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, patch

import runtime_health as health
import worker


class RuntimeHealthTests(unittest.TestCase):
    def test_quota_allowlist_excludes_identifiers_and_credit_details(self):
        result = health.sanitize_quota({"rateLimits": {"planType": "pro", "accountId": "SECRET",
            "credits": {"balance": "SECRET"}, "primary": {"usedPercent": 76,
                "windowDurationMins": 10080, "resetsAt": 2000, "secret": "SECRET"}}})
        self.assertEqual(result, {"plan_type": "pro", "primary": {
            "used_percent": 76, "window_minutes": 10080, "resets_at": 2000}})
        self.assertNotIn("SECRET", json.dumps(result))

    def test_invalid_quota_numbers_are_not_retained(self):
        for used in ("99", True, float("nan"), float("inf"), -1, 101):
            self.assertEqual(health.sanitize_quota({"rateLimits": {"primary": {
                "usedPercent": used, "windowDurationMins": 5, "resetsAt": 1000}}}), {})

    def test_shared_circuit_holds_usage_failure_across_workers_and_restarts(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(health.time, "time", return_value=1000):
            first, second = health.Circuit(directory), health.Circuit(directory)
            self.assertTrue(first.ready())
            # A limit error the account confirms (99% or more) trips every worker sharing the file.
            first.update(quota={"primary": {"used_percent": 99.5, "window_minutes": 10080, "resets_at": 1200}},
                error="model_usage_limit")
            self.assertFalse(second.ready())
            second.update(error="bridge_request_failed")
            self.assertEqual(first.update()["state"], "usage_limit")
            with patch.object(health.time, "time", return_value=1301):
                self.assertFalse(second.ready())
                second.update(quota={"primary": {"used_percent": 50, "window_minutes": 10080, "resets_at": 99000}})
                self.assertTrue(second.ready())
            self.assertEqual((Path(directory)/"subscription-health.json").stat().st_mode & 0o777, 0o600)

    def test_exhausted_windows_wait_for_latest_actual_reset(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(health.time, "time", return_value=1000):
            circuit = health.Circuit(directory)
            circuit.update(quota={"primary": {"used_percent": 100, "window_minutes": 5, "resets_at": 1100},
                "secondary": {"used_percent": 100, "window_minutes": 10080, "resets_at": 9000}})
            circuit.update(error="model_usage_limit")
            self.assertEqual(circuit.update()["cooldown_until"], 9000)
            with patch.object(health.time, "time", return_value=9001):
                self.assertFalse(circuit.ready())
                circuit.update(quota={"primary": {"used_percent": 0, "window_minutes": 5, "resets_at": 9300}})
                self.assertTrue(circuit.ready())

    def test_unconfirmed_limit_error_is_a_short_throttle_not_usage_limit(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(health.time, "time", return_value=1000):
            circuit = health.Circuit(directory)
            circuit.update(quota={"primary": {"used_percent": 86, "window_minutes": 10080, "resets_at": 9000}})
            result = circuit.update(error="model_usage_limit")
            self.assertEqual((result["state"], result["cooldown_until"]), ("rate_limited", 1060))
            with patch.object(health.time, "time", return_value=1061):
                self.assertTrue(circuit.ready())

    def test_a_run_of_throttles_with_a_fresh_read_showing_room_stays_a_throttle(self):
        # 2026-11-25 12:45-12:47: three 429s over two minutes while the account read 23% tripped usage_limit.
        with tempfile.TemporaryDirectory() as directory:
            circuit = health.Circuit(directory)
            for at in (1000, 1063, 1127, 1190):
                with patch.object(health.time, "time", return_value=at):
                    circuit.update(quota={"primary": {"used_percent": 23, "window_minutes": 10080, "resets_at": 900000}})
                    self.assertEqual(circuit.update(error="model_limit_suspect")["state"], "rate_limited")
            # Without a fresh read (it failed or went stale) the same run is evidence again.
            with patch.object(health.time, "time", return_value=1190 + health.QUOTA_FRESH_SECONDS + 1):
                for step in (0, 61, 122):
                    with patch.object(health.time, "time", return_value=1190 + health.QUOTA_FRESH_SECONDS + 1 + step):
                        state = circuit.update(error="model_limit_suspect")["state"]
            self.assertEqual(state, "usage_limit")

    def test_stale_account_read_cannot_confirm_a_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            circuit = health.Circuit(directory)
            with patch.object(health.time, "time", return_value=1000):
                circuit.update(quota={"primary": {"used_percent": 99.9, "window_minutes": 10080, "resets_at": 90000}})
            with patch.object(health.time, "time", return_value=1000 + health.QUOTA_FRESH_SECONDS + 1):
                self.assertEqual(circuit.update(error="model_rate_limited")["state"], "rate_limited")
            with patch.object(health.time, "time", return_value=1000 + 60):
                self.assertEqual(circuit.update(error="model_rate_limited")["state"], "usage_limit")

    def test_design_worker_limit_codes_count_as_suspects_too(self):
        with tempfile.TemporaryDirectory() as directory:
            circuit = health.Circuit(directory)
            for at, code in ((1000, "design_usage_limit"), (1015, "design_usage_limit"), (1065, "design_rate_limited")):
                with patch.object(health.time, "time", return_value=at):
                    self.assertEqual(circuit.update(error=code)["state"], "rate_limited")
            with patch.object(health.time, "time", return_value=1125):
                self.assertEqual(circuit.update(error="design_rate_limited")["state"], "usage_limit")

    def test_auth_failure_cools_down_without_paid_fallback(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(health.time, "time", return_value=1000):
            result = health.Circuit(directory).update(error="model_authentication")
            self.assertEqual((result["state"], result["cooldown_until"]), ("authentication", 1300))

    def test_non_exhausted_quota_does_not_erase_transient_usage_cooldown(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(health.time, "time", return_value=1000):
            circuit = health.Circuit(directory)
            circuit.update(error="model_usage_limit")
            circuit.update(quota={"primary": {"used_percent": 76, "window_minutes": 10080, "resets_at": 9000}})
            self.assertFalse(circuit.ready())

    def test_concurrent_updates_preserve_shared_json(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(health.time, "time", return_value=1000):
            def update(index):
                health.Circuit(directory).update(error="model_usage_limit" if index%2 else None)
            with ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(update, range(30)))
            self.assertFalse(health.Circuit(directory).ready())

    def test_cooldown_workers_leave_jobs_queued(self):
        config, circuit, stop = Mock(), Mock(), Mock()
        config.poll_seconds = 3
        circuit.ready.return_value = False
        stop.is_set.side_effect = [False, True]
        with patch.object(worker, "Bridge"), patch.object(worker, "process_one") as process:
            worker.worker_loop(config, circuit, stop)
        process.assert_not_called()

    def test_health_report_contract_excludes_local_bookkeeping(self):
        with tempfile.TemporaryDirectory() as directory:
            circuit = health.Circuit(directory)
            circuit.update(quota={"plan_type": "pro"})
            bridge = Mock()
            circuit.report(bridge)
            path, payload = bridge.post.call_args.args
            self.assertEqual(path, "/runtime-health")
            self.assertEqual(payload, {"state": "ready", "cooldown_until": None, "quota": {"plan_type": "pro"}})


if __name__ == "__main__":
    unittest.main()
