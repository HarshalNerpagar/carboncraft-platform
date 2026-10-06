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

    def test_subprocess_failure_bytes_cannot_break_terminal_reporting(self):
        from subprocess import CalledProcessError
        from uuid import uuid4
        with tempfile.TemporaryDirectory() as tmp:
            engine = Engine({'repository': tmp, 'state_dir': tmp, 'sandbox_image': 'unused'})
            engine.api = Mock()
            engine.build = Mock(side_effect=CalledProcessError(128, ['git'], output=b'private output'))
            engine.process({'id': str(uuid4()), 'mode': 'build', 'lease_token': 'synthetic'})
            self.assertEqual(engine.api.call_args.args[1]['phase'], 'failed')
            failure = json.loads((engine.directory/'failure.json').read_text())
            self.assertEqual(failure['returncode'], 128)
            self.assertNotIn('private output', json.dumps(failure))

    def test_snapshot_trusts_only_configured_repository_without_home_config(self):
        from subprocess import check_call
        import os
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); repo = root/'repo'; repo.mkdir()
            check_call(['git', 'init', '-q', str(repo)])
            path = repo/'backend/app/services/customer_pilot_example.py'; path.parent.mkdir(parents=True)
            path.write_text('VALUE = 1')
            check_call(['git', '-C', str(repo), 'add', '.'])
            check_call(['git', '-C', str(repo), '-c', 'user.name=Test', '-c', 'user.email=test@example.test', 'commit', '-qm', 'fixture'])
            engine = Engine({'repository': str(repo), 'state_dir': str(root/'state'), 'sandbox_image': 'unused'})
            engine.directory = root/'state'
            import engineering_worker
            original = engineering_worker.run
            def command(*args, **kwargs):
                return 'synthetic-image' if args[0] == 'docker' else original(*args, **kwargs)
            with patch.dict(os.environ, {'GIT_TEST_ASSUME_DIFFERENT_OWNER':'1', 'GIT_CONFIG_GLOBAL':'/dev/null'}), patch('engineering_worker.run', command):
                base, images, baseline, source = engine.snapshot()
            self.assertEqual((source/'backend/app/services/customer_pilot_example.py').read_text(), 'VALUE = 1')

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

    def test_partial_snapshot_retry_preserves_evidence_and_uses_fresh_directory(self):
        from uuid import uuid4
        with tempfile.TemporaryDirectory() as tmp:
            engine = Engine({'repository': tmp, 'state_dir': tmp, 'sandbox_image': 'unused'})
            job = {'id': str(uuid4()), 'mode': 'build', 'lease_token': 'synthetic'}
            previous = Path(tmp)/job['id']; previous.mkdir()
            (previous/'baseline').mkdir()
            (previous/'baseline'/'evidence.txt').write_text('partial snapshot')
            engine.api = Mock(); engine.build = Mock()
            engine.process(job)
            engine.build.assert_called_once()
            self.assertNotEqual(engine.directory, previous)
            self.assertEqual(engine.directory.parent, previous)
            self.assertEqual((previous/'baseline'/'evidence.txt').read_text(), 'partial snapshot')

    def test_terminal_outcome_retries_transport_and_retains_actual_result(self):
        from urllib.error import URLError
        from uuid import uuid4
        with tempfile.TemporaryDirectory() as tmp:
            engine = Engine({'repository': tmp, 'state_dir': tmp, 'sandbox_image': 'unused'})
            engine.directory = Path(tmp)
            engine.job = {'id': str(uuid4()), 'lease_token': 'synthetic'}
            engine.api = Mock(side_effect=[URLError('temporarily unavailable'), {}])
            with patch('engineering_worker.time.sleep'):
                self.assertTrue(engine.terminal('deployed', 'Repair deployed.', release_commit='abc'))
            self.assertEqual(engine.api.call_count, 2)
            self.assertEqual(json.loads((Path(tmp)/'terminal.json').read_text())['release_commit'], 'abc')

    def test_exhausted_terminal_transport_does_not_rewrite_deployment_as_failure(self):
        from urllib.error import URLError
        from uuid import uuid4
        with tempfile.TemporaryDirectory() as tmp:
            engine = Engine({'repository': tmp, 'state_dir': tmp, 'sandbox_image': 'unused'})
            engine.api = Mock(side_effect=URLError('temporarily unavailable'))
            engine.build = lambda: engine.terminal('deployed', 'Repair deployed.', release_commit='abc')
            with patch('engineering_worker.time.sleep'):
                engine.process({'id': str(uuid4()), 'mode': 'build', 'lease_token': 'synthetic'})
            self.assertEqual(engine.api.call_count, 3)
            self.assertEqual({call.args[1]['phase'] for call in engine.api.call_args_list}, {'deployed'})
            self.assertEqual(json.loads((engine.directory/'terminal.json').read_text())['phase'], 'deployed')
            self.assertFalse((engine.directory/'failure.json').exists())

    def test_revoked_terminal_lease_is_not_retried(self):
        from urllib.error import HTTPError
        from uuid import uuid4
        with tempfile.TemporaryDirectory() as tmp:
            engine = Engine({'repository': tmp, 'state_dir': tmp, 'sandbox_image': 'unused'})
            engine.directory = Path(tmp)
            engine.job = {'id': str(uuid4()), 'lease_token': 'synthetic'}
            engine.api = Mock(side_effect=HTTPError('local', 409, 'Lease changed', {}, None))
            self.assertFalse(engine.terminal('failed', 'Repair unavailable.'))
            self.assertTrue(engine.lost)
            self.assertEqual(engine.api.call_count, 1)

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
            for check in ('check-release-schema.py', 'check-release-checkout.py'):
                self.assertIn(('python3', str(root/'scripts'/check), 'new-image'), calls)
            deployed = json.loads((root/'deploy.json').read_text())
            restored = json.loads((root/'rollback.json').read_text())
            self.assertEqual({s['image'] for s in deployed['services'].values()}, {'new-image'})
            self.assertEqual({s['image'] for s in restored['services'].values()}, {'old-image'})

    def test_release_contract_failure_cannot_commit_stop_workers_or_switch_images(self):
        from engineering_release import release
        from subprocess import CalledProcessError
        for rejected in ('check-release-schema.py', 'check-release-checkout.py'):
            with self.subTest(rejected=rejected), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                name = 'backend/app/services/customer_pilot_example.py'
                for folder, contents in [('baseline', 'X=1\n'), ('source', 'X=2\n')]:
                    target = root/folder/name; target.parent.mkdir(parents=True); target.write_text(contents)
                change = b'synthetic patch'; (root/'change.patch').write_bytes(change)
                package = {'package_id': hashlib.sha256(change).hexdigest(), 'base_commit': 'a'*40,
                    'images': {s: 'old-image' for s in ('backend', 'queue-worker', 'scheduler')}, 'changed_files': [name]}
                engine = SimpleNamespace(directory=root, repo=root,
                    cfg={'release_lock': str(root/'lock'), 'compose_file': str(root/'compose.json')}, progress=Mock())
                calls = []
                def fake(*args, **kwargs):
                    calls.append(args)
                    if 'rev-parse' in args: return 'a'*40
                    if args[:2] == ('docker', 'inspect'): return 'old-image'
                    if args[:3] == ('docker', 'image', 'inspect'): return 'new-image'
                    if args == ('python3', str(root/'scripts'/rejected), 'new-image'):
                        raise CalledProcessError(1, args)
                    return ''
                with patch('engineering_release.run', fake), patch('engineering_release.subprocess.check_output', return_value=b'X=1\n'):
                    with self.assertRaises(CalledProcessError):
                        release(engine, package)
                self.assertFalse(any('systemctl' in cmd or 'apply' in cmd or 'commit' in cmd or 'up' in cmd for cmd in calls))
                self.assertFalse((root/'release-journal.json').exists())


if __name__ == '__main__':
    unittest.main()
