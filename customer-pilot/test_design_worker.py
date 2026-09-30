import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest

import design_worker as design
import worker


class DesignWorkerTests(unittest.TestCase):
    def test_private_design_uses_private_completion_and_failure_routes(self):
        from unittest.mock import Mock, patch
        for error in (None, worker.WorkerError('design_timeout')):
            bridge = Mock()
            bridge.post.side_effect = [{'job': {'id': 'staff-image', 'lease_token': 'lease', 'job_kind': 'staff_design'}}, {'status': 'ready'}]
            with patch.object(design, 'generate', return_value='encoded', side_effect=error):
                self.assertTrue(design.process_one(None, bridge))
            self.assertEqual(bridge.post.call_args.args[0], '/staff-designs/staff-image/' + ('fail' if error else 'complete'))

    def test_generated_image_must_be_recent_and_in_generated_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cfg = SimpleNamespace(codex_home=root)
            generated = root / "generated_images"
            generated.mkdir()
            image = generated / "new.png"
            image.write_bytes(b"\x89PNG\r\n\x1a\nsynthetic")
            self.assertEqual(design.generated_file(cfg, str(image), time.time())[0], image)
            for path, started in [(str(root / "auth.json"), time.time()), (str(image), time.time()+10), ("", time.time())]:
                with self.assertRaises(worker.WorkerError):
                    design.generated_file(cfg, path, started)
            outside = root / "other.png"
            outside.write_bytes(image.read_bytes())
            alias = generated / "link.png"
            alias.symlink_to(outside)
            with self.assertRaises(worker.WorkerError):
                design.generated_file(cfg, str(alias), time.time())

    def test_delivery_transport_failure_does_not_repeat_generation(self):
        from unittest.mock import Mock, patch
        bridge = Mock()
        bridge.post.side_effect = [{"job": {"id": "job1", "lease_token": "lease"}}, worker.WorkerError("bridge_request_failed")]
        with patch.object(design, "generate", return_value="encoded") as generate:
            with self.assertRaises(worker.WorkerError):
                design.process_one(None, bridge)
            generate.assert_called_once()
        self.assertEqual(bridge.post.call_count, 2)


if __name__ == "__main__":
    unittest.main()
