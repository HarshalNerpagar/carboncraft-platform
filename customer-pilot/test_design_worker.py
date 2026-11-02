import base64
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import textwrap
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import design_worker as design
import worker


class DesignWorkerTests(unittest.TestCase):
    def test_reference_bytes_and_output_mode_are_required_and_verified(self):
        import base64, hashlib
        with tempfile.TemporaryDirectory() as directory:
            raw = b'\x89PNG\r\n\x1a\nsynthetic'
            ref = {'base64': base64.b64encode(raw).decode(), 'mime_type': 'image/png', 'sha256': hashlib.sha256(raw).hexdigest()}
            job = {'output_kind': 'engraving_artwork', 'references': [ref]}
            paths = design.prepare_references(job, Path(directory))
            self.assertEqual(paths[0].read_bytes(), raw)
            with self.assertRaises(worker.WorkerError):
                design.prepare_references({'output_kind': 'engraving_artwork'}, Path(directory))
            ref['sha256'] = 'wrong'
            with self.assertRaises(worker.WorkerError):
                design.prepare_references(job, Path(directory))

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

    def test_generator_and_reviewer_share_authoritative_layout(self):
        for layout, expected in [('front_back', 'front above horizontal back'), ('front_only', 'FRONT ONLY')]:
            job = {'output_kind': 'mockup', 'mockup_layout': layout, 'brief': 'Contradictory incidental wording'}
            self.assertIn(expected, design.deliverable_contract(job))
            self.assertEqual(design.resolved_specification(job)['deliverable_contract'], design.deliverable_contract(job))
        self.assertIn('front above horizontal back', design.deliverable_contract({}))
        self.assertIn('No card mockup', design.deliverable_contract({'output_kind': 'engraving_artwork'}))
        with self.assertRaises(worker.WorkerError): design.deliverable_contract({'mockup_layout': 'unknown'})

    def test_delivery_transport_failure_does_not_repeat_generation(self):
        from unittest.mock import Mock, patch
        bridge = Mock()
        bridge.post.side_effect = [{"job": {"id": "job1", "lease_token": "lease"}}, worker.WorkerError("bridge_request_failed")]
        with patch.object(design, "generate", return_value="encoded") as generate:
            with self.assertRaises(worker.WorkerError):
                design.process_one(None, bridge)
            generate.assert_called_once()
        self.assertEqual(bridge.post.call_count, 2)



PNG = b'\x89PNG\r\n\x1a\n' + b'studio-pixels' * 20


def photo_job(render='real_photo_laser', **extra):
    raw = b'\xff\xd8\xffsynthetic-source-jpeg'
    ref = {'base64': base64.b64encode(raw).decode(), 'mime_type': 'image/jpeg', 'sha256': hashlib.sha256(raw).hexdigest(),
           'source_id': 'message-1', 'source_kind': 'message', 'width': 800, 'height': 1000}
    return {'id': 'photo-job', 'lease_token': 'lease', 'finish_id': 'CC-BLANK-02', 'render': render, 'attempt': 3,
            'brief': 'Put the photo on the card.', 'output_kind': 'mockup', 'references': [ref], **extra}


def photo_config(root):
    return SimpleNamespace(home=root / 'home', codex_home=root / 'codex', work_dir=root / 'work')


class RealPhotoLaneTests(unittest.TestCase):
    extra_report = {}
    REPORT = {'faces': 1, 'face_px': 269, 'upscale': 0.939, 'low_res': False, 'seconds': 3.4, 'png_sha256': 'x', 'notes': ''}

    def run_lane(self, job, studio=None, review=('ok', '')):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cfg = photo_config(root)
            seen = {}

            def fake_studio(config, source, blank, finish_id, treatment, out, errors):
                seen.update(source=Path(source[0]).read_bytes(), count=len(source), finish=finish_id, treatment=treatment)
                out.write_bytes(PNG)
                return {**self.REPORT, **self.extra_report}
            blank = root / 'blank.png'
            blank.write_bytes(b'blank')
            with patch.object(design, 'blank_for', return_value=(blank, {'sha256': 'blank-sha', 'finish': 'm'})), \
                 patch.object(design, 'run_studio', side_effect=studio or fake_studio), \
                 patch.object(design, 'photo_review', side_effect=lambda *a: seen.setdefault('review_args', a) and review) as reviewer, \
                 patch.object(design.subprocess, 'Popen', side_effect=AssertionError('Codex must not start for the render')), \
                 patch.object(worker, 'check_subscription_auth', side_effect=AssertionError('no Codex auth needed')):
                seen['reviewer'] = reviewer
                try:
                    encoded = design.generate(cfg, job)
                except worker.WorkerError as error:
                    encoded = error
            archive = cfg.home / 'design-previews' / job['id'] / f"attempt-{job['attempt']}"
            files = {p.name: p.read_bytes() for p in archive.glob('*') if p.is_file()}
            return encoded, seen, files

    def test_laser_and_colour_skip_codex_and_archive_like_a_generated_preview(self):
        for render, treatment in (('real_photo_laser', 'laser'), ('real_photo_colour', 'colour')):
            with self.subTest(render=render):
                job = photo_job(render)
                encoded, seen, files = self.run_lane(job)
                self.assertEqual(base64.b64decode(encoded), PNG)
                self.assertEqual((seen['treatment'], seen['finish']), (treatment, 'CC-BLANK-02'))
                self.assertEqual(seen['source'], b'\xff\xd8\xffsynthetic-source-jpeg')
                self.assertEqual(files['preview.png'], PNG)
                provenance = json.loads(files['provenance.json'])
                self.assertEqual((provenance['render'], provenance['status'], provenance['reference_sha256']),
                                 (render, 'concept_ready', 'blank-sha'))
                self.assertEqual(provenance['sha256'], hashlib.sha256(PNG).hexdigest())
                self.assertEqual(provenance['references'], design.reference_provenance(job))
                self.assertEqual(provenance['studio']['faces'], 1)
                self.assertEqual(job['_visual_review'], {'severity': 'none', 'issues': []})
                self.assertEqual(job['_render_report'], {'render': render, 'faces': 1, 'face_px': 269, 'upscale': 0.939,
                                                         'low_res': False, 'reference_index': 0, 'reviewed': True,
                                                         'seconds': job['_render_report']['seconds']})
                self.assertEqual(job['_metrics']['image_count'], 0)
                self.assertEqual(worker.numeric_usage(job)['image_count'], 0)

    def test_all_references_go_to_the_studio_and_the_review_sees_the_one_it_used(self):
        raw = [b'\xff\xd8\xffref-%d' % i for i in range(3)]
        refs = [{'base64': base64.b64encode(r).decode(), 'mime_type': 'image/jpeg', 'sha256': hashlib.sha256(r).hexdigest(),
                 'source_id': 'm%d' % i, 'source_kind': 'message', 'width': 9, 'height': 9} for i, r in enumerate(raw)]
        job = {**photo_job(), 'references': refs}
        self.extra_report = {'reference_index': 1}
        try:
            encoded, seen, files = self.run_lane(job)
        finally:
            self.extra_report = {}
        self.assertEqual(seen['count'], 3)
        config, jb, workspace, temp, source, output = seen['review_args']
        self.assertEqual(Path(source).name, 'reference-2.jpg')   # the second reference (index 1) was the one used
        self.assertEqual(job['_render_report']['reference_index'], 1)
        self.assertEqual(json.loads(files['provenance.json'])['studio']['reference_index'], 1)

    def test_the_photo_check_can_reject_and_that_is_final(self):
        error, _, files = self.run_lane(photo_job(), review=('unsuitable', 'A sticker fragment is left on the card.'))
        self.assertEqual(str(error), 'design_photo_unsuitable')
        self.assertEqual(json.loads(files['provenance.json'])['status'], 'rejected_photo_review')
        self.assertEqual(json.loads(files['failure.json'])['error_code'], 'design_photo_unsuitable')

    def test_a_check_that_could_not_run_delivers_the_render_unreviewed(self):
        job = photo_job()
        encoded, _, files = self.run_lane(job, review=None)
        self.assertEqual(base64.b64decode(encoded), PNG)
        self.assertIs(job['_render_report']['reviewed'], False)
        self.assertIsNone(json.loads(files['provenance.json'])['photo_review'])

    def test_a_private_design_still_waits_for_staff_send(self):
        _, _, files = self.run_lane(photo_job(job_kind='staff_design'))
        self.assertEqual(json.loads(files['provenance.json'])['status'], 'awaiting_staff_review')

    def test_studio_errors_become_worker_errors_and_leave_evidence(self):
        for code in ('design_source_low_res', 'design_source_no_face', 'design_source_group_photo', 'design_studio_failed'):
            with self.subTest(code=code):
                def failing(*args):
                    args[-1].write_bytes(b'Traceback (most recent call last) with sk-abcdef1234567890')
                    raise worker.WorkerError(code)
                error, _, files = self.run_lane(photo_job(), studio=failing)
                self.assertEqual(str(error), code)
                evidence = json.loads(files['failure.json'])
                self.assertEqual((evidence['error_code'], evidence['render']), (code, 'real_photo_laser'))
                self.assertNotIn('sk-abcdef', files['failure.json'].decode())
                self.assertNotIn('preview.png', files)

    def test_a_real_photo_job_needs_exactly_a_usable_reference_and_known_render(self):
        for change in ({'references': []}, {'render': 'sepia'}, {'output_kind': 'engraving_artwork'}):
            with self.subTest(change=change):
                error, _, _ = self.run_lane({**photo_job(), **change})
                self.assertIsInstance(error, worker.WorkerError)
                self.assertIn(str(error), {'design_reference_required', 'design_job_invalid', 'design_output_kind_invalid'})

    def test_completion_carries_render_report_only_for_real_photo(self):
        for report, expected in (({'render': 'real_photo_colour', 'faces': 1}, True), (None, False)):
            bridge = Mock()
            job = {'id': 'job1', 'lease_token': 'lease', '_visual_review': {'severity': 'none', 'issues': []}}
            if report:
                job['_render_report'] = report
            bridge.post.side_effect = [{'job': job}, {'status': 'ready'}]
            with patch.object(design, 'generate', return_value='encoded'), patch.object(worker, 'record_usage') as usage:
                self.assertTrue(design.process_one(None, bridge))
            body = bridge.post.call_args.args[1]
            self.assertEqual(body.get('render_report'), report)
            self.assertEqual('render_report' in body, expected)
            usage.assert_called_once()

    def test_a_failed_studio_job_reports_its_code_and_usage(self):
        bridge = Mock()
        bridge.post.side_effect = [{'job': {'id': 'job1', 'lease_token': 'lease'}}, {}]
        with patch.object(design, 'generate', side_effect=worker.WorkerError('design_source_low_res')), \
             patch.object(worker, 'record_usage') as usage:
            self.assertTrue(design.process_one(None, bridge))
        self.assertEqual(bridge.post.call_args.args, ('/designs/job1/fail', {'lease_token': 'lease', 'error_code': 'design_source_low_res'}))
        self.assertEqual(usage.call_args.args[-1], 'failed')


class StudioSubprocessTests(unittest.TestCase):
    """The real subprocess contract with a stand-in `studio` package (no heavy dependencies)."""

    def fake_studio(self, root, body):
        package = root / 'fake' / 'studio'
        package.mkdir(parents=True)
        (package / '__init__.py').write_text('')
        (package / '__main__.py').write_text(textwrap.dedent(body))
        return root / 'fake'

    def call(self, root, body, timeout=None):
        base = self.fake_studio(root, body)
        cfg = photo_config(root)
        out = root / 'out.png'
        env = {'STUDIO_PYTHON': sys.executable}
        with patch.object(design, 'STUDIO_ROOT', base), patch.dict(os.environ, env), \
             patch.object(design, 'STUDIO_TIMEOUT', timeout or 20):
            return design.run_studio(cfg, [root / 'source.jpg', root / 'second.jpg'], root / 'blank.png', 'CC-BLANK-02', 'laser', out, root / 'errors'), out

    def test_request_and_environment_reach_the_subprocess_and_report_comes_back(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            report, out = self.call(root, """
                import json, os, sys
                req = json.loads(sys.stdin.read())
                assert req['op'] == 'photo' and req['finish_id'] == 'CC-BLANK-02' and req['treatment'] == 'laser'
                assert len(req['source_paths']) == 2 and 'source_path' not in req
                assert os.getcwd() == os.environ['PYTHONPATH'], (os.getcwd(), os.environ['PYTHONPATH'])
                assert os.environ['OMP_NUM_THREADS'] == '3' and os.environ['STUDIO_MODELS']
                assert 'CUSTOMER_PILOT_TOKEN_FILE' not in os.environ and 'OPENAI_API_KEY' not in os.environ
                open(req['out_path'], 'wb').write(b'x')
                print(json.dumps({'ok': True, 'report': {'faces': 2}}))
                """)
            self.assertEqual(report, {'faces': 2})
            self.assertTrue(out.exists())

    def test_every_failure_shape_maps_to_a_safe_code(self):
        cases = {
            'low': ("print('{\"ok\": false, \"error\": \"design_source_low_res\"}')", 'design_source_low_res'),
            'face': ("print('{\"ok\": false, \"error\": \"design_source_no_face\"}')", 'design_source_no_face'),
            'group': ("print('{\"ok\": false, \"error\": \"design_source_group_photo\"}')", 'design_source_group_photo'),
            'failed': ("print('{\"ok\": false, \"error\": \"design_studio_failed\"}')", 'design_studio_failed'),
            'unknown code': ("print('{\"ok\": false, \"error\": \"boom with customer text\"}')", 'design_studio_failed'),
            'garbage': ("print('Traceback (most recent call last)')", 'design_studio_failed'),
            'empty': ("pass", 'design_studio_failed'),
            'crash': ("raise SystemExit(3)", 'design_studio_failed'),
            'nonzero after json': ("print('{\"ok\": true, \"report\": {}}'); raise SystemExit(1)", 'design_studio_failed'),
            'no report': ("print('{\"ok\": true}')", 'design_studio_failed'),
        }
        for name, (body, code) in cases.items():
            with self.subTest(case=name), tempfile.TemporaryDirectory() as directory:
                with self.assertRaisesRegex(worker.WorkerError, '^' + code + '$'):
                    self.call(Path(directory), body)

    def test_a_hung_studio_is_killed_as_a_process_group_within_the_timeout(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            marker = root / 'child.pid'
            body = f"""
                import os, subprocess, sys, time
                child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])
                open({str(marker)!r}, 'w').write(str(child.pid))
                time.sleep(60)
                """
            began = time.monotonic()
            with self.assertRaisesRegex(worker.WorkerError, '^design_studio_failed$'):
                self.call(root, body, timeout=2)
            self.assertLess(time.monotonic() - began, 15)
            pid = int(marker.read_text())
            time.sleep(0.3)
            with self.assertRaises(ProcessLookupError):
                os.kill(pid, 0)

    def test_a_missing_interpreter_is_a_safe_code(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {'STUDIO_PYTHON': '/nonexistent/python'}):
            root = Path(directory)
            with patch.object(design, 'STUDIO_ROOT', root):
                with self.assertRaisesRegex(worker.WorkerError, '^design_studio_failed$'):
                    design.run_studio(photo_config(root), root / 's.jpg', root / 'b.png', 'CC-BLANK-02', 'colour', root / 'o.png', root / 'e')



class PhotoReviewTests(unittest.TestCase):
    """The narrow Codex vision check, with Codex faked at the process boundary."""

    def review(self, answer=None, returncode=0, timeout=False, model='gpt-6.1-sol', auth_error=False, raw=None):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cfg = photo_config(root)
            temp = root / 'temp'
            workspace = temp / 'workspace'
            workspace.mkdir(parents=True)
            source, output = workspace / 'reference-1.jpg', temp / 'studio-out.png'
            source.write_bytes(b'src')
            output.write_bytes(PNG)
            job = {'model': model, 'attempt': 3, '_metrics': {'input_bytes': 5}}
            seen = {}

            def command(config, incoming, ws, schema, result, image_paths):
                seen.update(effort=incoming['reasoning_effort'], images=list(image_paths), schema=json.loads(schema.read_text()))
                return ['codex', '--output-last-message', str(result), '-']

            def process(cmd, **kwargs):
                result = Path(cmd[cmd.index('--output-last-message') + 1])

                def communicate(instruction, timeout=None):
                    seen.update(instruction=instruction.decode(), timeout=timeout)
                    if timeout_flag:
                        raise design.subprocess.TimeoutExpired('codex', timeout)
                    if raw is not None:
                        result.write_text(raw)
                    elif answer is not None:
                        result.write_text(json.dumps(answer))
                return SimpleNamespace(communicate=communicate, returncode=returncode, pid=1)
            timeout_flag = timeout
            patches = [patch.object(worker, 'model_command', side_effect=command), patch.object(design.subprocess, 'Popen', side_effect=process),
                       patch.object(worker, 'read_metrics', return_value={'input_tokens': 10}),
                       patch.object(worker, 'kill_process_group'),
                       patch.object(worker, 'check_subscription_auth', side_effect=worker.WorkerError('subscription_auth_required') if auth_error else None)]
            for p in patches:
                p.start()
            try:
                verdict = design.photo_review(cfg, job, workspace, temp, source, output)
            finally:
                for p in patches:
                    p.stop()
            return verdict, seen, job

    def test_question_is_narrow_effort_low_with_source_and_output_only(self):
        verdict, seen, job = self.review({'verdict': 'ok', 'issue': ''})
        self.assertEqual(verdict, ('ok', ''))
        self.assertEqual((seen['effort'], seen['timeout']), ('low', 75))
        self.assertEqual([p.name for p in seen['images']], ['reference-1.jpg', 'studio-out.png'])
        self.assertEqual(seen['schema']['required'], ['verdict', 'issue'])
        self.assertIn('Do NOT judge likeness', seen['instruction'])
        self.assertEqual(job['_metrics']['input_tokens'], 10)

    def test_unsuitable_is_reported_with_its_reason(self):
        verdict, _, _ = self.review({'verdict': 'unsuitable', 'issue': 'Instagram buttons are left on the card.'})
        self.assertEqual(verdict, ('unsuitable', 'Instagram buttons are left on the card.'))

    def test_any_failure_to_run_means_not_reviewed_never_an_error(self):
        cases = {'timeout': dict(timeout=True), 'codex error': dict(returncode=1, answer={'verdict': 'unsuitable', 'issue': 'x'}),
                 'no answer': dict(), 'garbage': dict(raw='not json'), 'bad verdict': dict(answer={'verdict': 'maybe', 'issue': ''}),
                 'wrong shape': dict(answer={'verdict': 'ok'}), 'auth': dict(auth_error=True, answer={'verdict': 'ok', 'issue': ''}),
                 'unknown model': dict(model='gpt-9', answer={'verdict': 'ok', 'issue': ''})}
        for name, kwargs in cases.items():
            with self.subTest(case=name):
                self.assertIsNone(self.review(**kwargs)[0])


class SlotTests(unittest.TestCase):
    def test_slot_count_defaults_to_one_and_is_capped_at_three(self):
        for value, expected in ((None, 1), ('', 1), ('x', 1), ('0', 1), ('-4', 1), ('1', 1), ('2', 2), ('3', 3), ('9', 3)):
            with self.subTest(value=value):
                env = {} if value is None else {'CUSTOMER_PILOT_DESIGN_SLOTS': value}
                with patch.dict(os.environ, env, clear=False):
                    if value is None:
                        os.environ.pop('CUSTOMER_PILOT_DESIGN_SLOTS', None)
                    self.assertEqual(design.design_slots(), expected)

    def test_slots_claim_in_parallel_and_an_empty_claim_does_not_stop_a_slot(self):
        stop = threading.Event()
        barrier = threading.Barrier(3, timeout=10)
        calls, released = [], []

        def process_one(cfg, bridge, circuit=None):
            name = threading.current_thread().name
            first = name not in calls
            calls.append(name)
            if first:
                barrier.wait()      # only passes when three claims are in flight at once
                released.append(1)
            return False             # nothing claimed

        circuit = Mock()
        circuit.ready.return_value = True
        with patch.object(design, 'process_one', side_effect=process_one), patch.object(worker, 'Bridge'), \
             patch.object(stop, 'wait', side_effect=lambda t=None: stop.is_set()):
            threads = [threading.Thread(target=design.slot_loop, args=(None, circuit, stop), name=f's{n}') for n in range(3)]
            for t in threads:
                t.start()
            deadline = time.time() + 10
            while len(released) < 3 and time.time() < deadline:
                time.sleep(0.01)
            stop.set()
            for t in threads:
                t.join(10)
        self.assertGreaterEqual(len(released), 3)
        self.assertEqual(sorted(set(calls)), ['s0', 's1', 's2'])
        self.assertFalse(any(t.is_alive() for t in threads))

    def test_an_open_circuit_claims_nothing_and_errors_feed_the_circuit(self):
        stop = threading.Event()
        circuit = Mock()
        circuit.ready.side_effect = [False, True, True]
        seen = []

        def process_one(cfg, bridge, circuit=None):
            seen.append(1)
            if len(seen) == 1:
                raise worker.WorkerError('bridge_request_failed')
            stop.set()
            return False
        with patch.object(design, 'process_one', side_effect=process_one), patch.object(worker, 'Bridge'), \
             patch.object(stop, 'wait', side_effect=lambda t=None: stop.is_set()), patch.object(worker, 'log'):
            design.slot_loop(None, circuit, stop)
        self.assertEqual(len(seen), 2)
        circuit.update.assert_called_once_with(error='bridge_request_failed')


if __name__ == "__main__":
    unittest.main()
