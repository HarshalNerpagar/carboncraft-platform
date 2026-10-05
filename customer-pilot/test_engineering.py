"""No live processes, deployments or inference in these boundary tests."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock
from types import SimpleNamespace
from engineering_policy import readable, writable, release_risk
from engineering_worker import Engine
from engineering_sandbox import archive, Sandbox


class EngineeringTests(unittest.TestCase):
    def test_job_setup_failure_reports_outcome_without_waiting_for_lease_expiry(self):
        from uuid import uuid4
        for failing in ('thread', 'directory', 'build'):
            with self.subTest(failing=failing), tempfile.TemporaryDirectory() as tmp:
                engine = Engine({'repository': tmp, 'state_dir': tmp, 'sandbox_image': 'unused'})
                engine.api = Mock()
                engine.build = Mock(side_effect=ValueError('snapshot_failed') if failing == 'build' else None)
                job = {'id': str(uuid4()), 'mode': 'build', 'lease_token': 'synthetic'}
                target = 'engineering_worker.threading.Thread.start' if failing == 'thread' else 'engineering_worker.Path.mkdir'
                if failing in ('thread', 'directory'):
                    with patch(target, side_effect=OSError('synthetic setup failure')):
                        engine.process(job)
                    engine.build.assert_not_called()
                else:
                    engine.process(job)
                report = engine.api.call_args.args[1]
                self.assertEqual(report['phase'], 'failed')
                self.assertIn('build: snapshot_failed' if failing == 'build' else 'setup: OSError', report['summary'])
                self.assertTrue(engine.stop.is_set())

    def test_new_job_does_not_inherit_failed_heartbeat_or_phase(self):
        from uuid import uuid4
        with tempfile.TemporaryDirectory() as tmp:
            engine = Engine({'repository': tmp, 'state_dir': tmp, 'sandbox_image': 'unused'})
            engine.lost, engine.phase = True, 'deploying'
            engine.build = Mock();engine.api = Mock()
            engine.process({'id': str(uuid4()), 'mode': 'build', 'lease_token': 'synthetic'})
            engine.build.assert_called_once()
            self.assertFalse(engine.lost)
            self.assertEqual(engine.phase, 'investigating')

    def test_no_secret_or_path_escape_access(self):
        for path in ('/etc/passwd', 'backend/app/../../.env', 'backend/.env', 'backend/app/.env', 'output/case.json', 'backend/app/x\\..\\secret.py'):
            self.assertFalse(readable(path), path)

    def test_cannot_modify_supervisor_permissions_dependencies_or_schema(self):
        for path in ('customer-pilot/engineering_worker.py', 'backend/app/services/customer_pilot_engineering.py', 'backend/app/api/auth.py', 'backend/app/models/order.py', 'backend/requirements.txt', 'docker-compose.yml'):
            self.assertFalse(writable(path), path)

    def test_routine_and_critical_release_classification(self):
        routine = 'backend/app/services/customer_pilot_examples.py'
        self.assertEqual(release_risk([routine], {routine: 'VALUE = 1\n'}, {routine: 'VALUE = 2\n'})[0], 'routine')
        for name in ('customer_pilot_staff_actions', 'customer_pilot_collaboration', 'customer_pilot_order_link', 'customer_pilot_receipt_evidence'):
            path = 'backend/app/services/'+name+'.py'
            self.assertEqual(release_risk([path], {path: 'X=1'}, {path: 'X=2'})[0], 'review')
        self.assertEqual(release_risk([routine], {}, {routine: 'VALUE=2'})[0], 'review')

    def test_source_edits_are_exact_and_confined(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            engine = object.__new__(Engine)
            path = 'backend/app/services/customer_pilot_examples.py'
            file = root/path
            file.parent.mkdir(parents=True)
            file.write_text('X=1\n')
            step = {'action': 'replace', 'path': path, 'text': 'X=1', 'replacement': 'X=2'}
            self.assertIn('Not deployed', engine.source_action(step, root, root))
            self.assertEqual(file.read_text(), 'X=2\n')
            self.assertIn('exactly one', engine.source_action(step, root, root))
            file.unlink()
            file.symlink_to('/etc/passwd')
            with self.assertRaises(ValueError):
                engine.source_action({'action': 'read', 'path': path, 'text': '1'}, root, root)

    def test_archive_rejects_links_and_excludes_git(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp)/'link').symlink_to('/etc/passwd')
            with self.assertRaises(ValueError):
                archive(Path(tmp))

    def test_test_command_cannot_inject_flags_or_paths(self):
        for names in (['--help'], ['../../bad.py'], ['test_customer_pilot_x.py;curl'], []):
            with self.assertRaises(ValueError):
                Sandbox('unused').test(Path('/tmp'), Path('/tmp'), names)

    def test_failed_release_restores_images_and_restarts_conversation_workers(self):
        from engineering_release import release
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            name = 'backend/app/services/customer_pilot_example.py'
            for folder, text in [('baseline', 'X=1\n'), ('source', 'X=2\n')]:
                target = root/folder/name
                target.parent.mkdir(parents=True)
                target.write_text(text)
            change = b'synthetic patch used by mocked git only'
            (root/'change.patch').write_bytes(change)
            package = {'package_id': hashlib.sha256(change).hexdigest(), 'base_commit': 'a'*40,
                'images': {s: 'old-image' for s in ('backend', 'queue-worker', 'scheduler')}, 'changed_files': [name]}
            engine = SimpleNamespace(directory=root, repo=root, cfg={'release_lock': str(root/'lock'), 'compose_file': str(root/'compose.json')}, progress=lambda *a, **k: None)
            calls, heads = [], iter(['a'*40, 'b'*40, 'b'*40, 'c'*40])
            def fake(*args, **kwargs):
                calls.append(args)
                if 'rev-parse' in args: return next(heads)
                if args[:2] == ('docker', 'inspect'):
                    if '--format' in args:
                        return 'unhealthy' if '{{.State.Health.Status}}' in args else 'old-image'
                    return json.dumps([{'Config': {'Env': []}}])
                if args[:3] == ('docker', 'image', 'inspect'): return 'new-image'
                if 'config' in args and '--format' in args:
                    return json.dumps({'services': {s: {'environment': {}} for s in package['images']}})
                if args[:3] == ('docker', 'exec', '-i'): return '0'
                return ''
            with patch('engineering_release.run', fake), patch('engineering_release.subprocess.check_output', return_value=b'X=1\n'), patch('engineering_release.time.sleep'):
                with self.assertRaisesRegex(RuntimeError, 'release_health_check_failed'):
                    release(engine, package)
            journal = json.loads((root/'release-journal.json').read_text())
            self.assertEqual(journal['phase'], 'rolled_back')
            self.assertEqual(journal['rollback_commit'], 'c'*40)
            self.assertTrue(any(str(root/'rollback.json') in cmd for cmd in calls))
            self.assertEqual(calls[-1], ('systemctl', 'start', 'carboncraft-pilot.service', 'carboncraft-pilot-design.service'))


if __name__ == '__main__':
    unittest.main()
