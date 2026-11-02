"""Exercise the real generation/review boundary without spending image credits."""
import base64
import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import design_worker as design
import worker


OWN_THREAD = '01234567-aaaa-bbbb-cccc-0123456789ab'


class DesignPreviewReviewTests(unittest.TestCase):
    def exercise_generation(self, review, *, private=False, expected_error=None, correction=False, image_value=None,
                            events=None, stderr=b'', extra_files=(), expected_image=None, job_extra=None):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            generated = root / 'codex' / 'generated_images' / OWN_THREAD / 'concept.png'
            generated.parent.mkdir(parents=True)
            image = b'\x89PNG\r\n\x1a\nmock-generated-pixels'
            generated.write_bytes(image)
            for name, data in extra_files:
                target = root / 'codex' / 'generated_images' / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            cfg = SimpleNamespace(home=root / 'home', codex_home=root / 'codex', work_dir=root / 'work')
            job = {'id': 'preview-test', 'lease_token': 'lease', 'model': 'gpt-6.1-sol',
                   'finish_id': 'CC-BLANK-01', 'brief': 'Preserve the customer portrait and ARJUN lettering.', **(job_extra or {})}
            if private:
                job['job_kind'] = 'staff_design'
            instructions = []
            attachments = []
            previous = root / 'previous.png'
            previous.write_bytes(image)

            def command(config, incoming, workspace, schema, result, image_paths):
                attachments.append((result.name, list(image_paths)))
                return ['codex', '--disable', 'image_generation', '--output-last-message', str(result), '-']

            def process(command, **kwargs):
                result = Path(command[command.index('--output-last-message') + 1])
                def communicate(instruction, timeout):
                    instructions.append(instruction.decode())
                    path = str(generated) if image_value is None else image_value
                    value = review if result.name == 'review-result.json' else {'image_path': path}
                    result.write_text(json.dumps(value))
                    if result.name != 'review-result.json':
                        lines = events if events is not None else [json.dumps({'type': 'thread.started', 'thread_id': OWN_THREAD})]
                        (result.parent / 'events').write_text('\n'.join(lines))
                        (result.parent / 'errors').write_bytes(stderr)
                return SimpleNamespace(communicate=communicate, returncode=0)

            with patch.object(design, 'blank_for', return_value=(generated, {
                    'finish': 'matte black brass', 'engraving': 'gold', 'sha256': 'master-hash'})), \
                 patch.object(design, 'skill_context', return_value='Black marks engrave, white stays untouched.'), \
                 patch.object(worker, 'check_subscription_auth'), \
                 patch.object(worker, 'model_command', side_effect=command), \
                 patch.object(worker, 'read_metrics', return_value={}), \
                 patch.object(design, 'previous_rejected_image', return_value=previous if correction else None), \
                 patch.object(design.subprocess, 'Popen', side_effect=process):
                if expected_error:
                    with self.assertRaisesRegex(worker.WorkerError, '^' + expected_error + '$'):
                        design.generate(cfg, job)
                else:
                    self.assertEqual(base64.b64decode(design.generate(cfg, job)), expected_image or image)
            if correction:
                self.assertEqual(attachments[0][1][-1], previous)
                self.assertNotIn(previous, attachments[1][1])
                self.assertIn('REJECTED PREVIOUS OUTPUT', instructions[0])
                self.assertNotIn('REJECTED PREVIOUS OUTPUT', instructions[1])

            archive = cfg.home / 'design-previews' / job['id']
            self.archive_snapshot = {p.name: p.read_bytes() for p in archive.glob('*') if p.is_file()}
            self.archive_modes = {p.name: p.stat().st_mode & 0o777 for p in archive.glob('*') if p.is_file()}
            if not (archive / 'provenance.json').exists():
                return job, None, None, instructions
            provenance = json.loads((archive / 'provenance.json').read_text())
            stored_review = json.loads((archive / 'visual-review.json').read_text()) if (archive / 'visual-review.json').exists() else None
            return job, provenance, stored_review, instructions

    def test_public_cosmetic_cleanup_remains_usable_and_findings_are_preserved(self):
        review = {'severity': 'review', 'issues': ['Empty margin is slightly uneven; the requested portrait and lettering are intact.'], 'face_changed': False}
        job, provenance, stored, instructions = self.exercise_generation(review)
        self.assertEqual(job['_visual_review'], review)
        self.assertEqual(stored, review)
        self.assertEqual(provenance['status'], 'concept_ready_with_cleanup')
        self.assertIn('No result is production approval.', instructions[-1])

    def test_clean_public_preview_is_not_claimed_to_require_staff_review(self):
        _, provenance, _, _ = self.exercise_generation({'severity': 'none', 'issues': [], 'face_changed': False})
        self.assertEqual(provenance['status'], 'concept_ready')

    def test_correction_edits_failed_pixels_but_review_uses_original_sources(self):
        _, provenance, _, _ = self.exercise_generation({'severity': 'none', 'issues': [], 'face_changed': False}, correction=True)
        self.assertIsNotNone(provenance['correction_source_sha256'])

    def test_private_preview_still_waits_for_explicit_staff_send(self):
        for review in ({'severity': 'none', 'issues': [], 'face_changed': False},
                       {'severity': 'review', 'issues': ['Minor decorative line cleanup.'], 'face_changed': False}):
            with self.subTest(severity=review['severity']):
                _, provenance, _, _ = self.exercise_generation(review, private=True)
                self.assertEqual(provenance['status'], 'awaiting_staff_review')

    def test_wrong_identity_reference_letters_format_or_chip_is_always_rejected(self):
        for issue in ('Customer portrait replaced with another person.',
                      'Requested source reference is omitted.',
                      'Requested ARJUN text is unreadable.',
                      'Mockup returned instead of black-on-white engraving.',
                      'Chip drawn in a different position.',
                      'Real banking details copied from customer reference.',
                      'Engraving polarity is reversed.'):
            for private in (False, True):
                with self.subTest(issue=issue, private=private):
                    review = {'severity': 'reject', 'issues': [issue], 'face_changed': False}
                    job, provenance, stored, _ = self.exercise_generation(review, private=private)
                    self.assertEqual(provenance['status'], 'rejected_visual_review')
                    self.assertEqual(stored, review)
                    self.assertEqual(job['_visual_review'], review)

    def test_invalid_or_inconsistent_review_never_becomes_ready(self):
        for review in ({'severity': 'none', 'issues': ['Unknown identity.'], 'face_changed': False},
                       {'severity': 'review', 'issues': [], 'face_changed': False},
                       {'severity': 'reject', 'issues': [], 'face_changed': False},
                       {'severity': 'review', 'issues': [' '], 'face_changed': False},
                       {'severity': 'approved', 'issues': [], 'face_changed': False},
                       {'severity': 'none', 'issues': []},
                       {'severity': 'none', 'issues': [], 'face_changed': 'no'},
                       {'severity': 'none', 'issues': [], 'face_changed': None}):
            with self.subTest(review=review):
                job, provenance, stored, _ = self.exercise_generation(review, expected_error='design_review_failed', job_extra={'likeness_fallback': True})
                self.assertEqual(provenance['status'], 'pending_visual_review')
                self.assertNotIn('_visual_review', job)
                self.assertIsNone(stored)

    def test_public_completion_transports_findings_without_regeneration(self):
        review = {'severity': 'review', 'issues': ['Minor decorative line cleanup.']}
        job = {'id': 'preview-test', 'lease_token': 'lease', '_visual_review': review}
        bridge = Mock()
        bridge.post.side_effect = [{'job': job}, {'status': 'ready'}]
        with patch.object(design, 'generate', return_value='encoded') as generate, \
             patch.object(worker, 'record_usage'):
            self.assertTrue(design.process_one(None, bridge))
            generate.assert_called_once()
        self.assertEqual(bridge.post.call_args.args[0], '/designs/preview-test/complete')
        self.assertEqual(bridge.post.call_args.args[1]['visual_review'], review)


    def test_reviewer_must_report_face_changed_and_it_travels_with_the_review(self):
        clean = {'severity': 'none', 'issues': [], 'face_changed': False}
        job, _, stored, instructions = self.exercise_generation(clean, job_extra={'likeness_fallback': True})
        self.assertEqual(job['_visual_review'], clean)
        self.assertEqual(stored, clean)
        self.assertIn('face_changed', instructions[-1])
        changed = {'severity': 'reject', 'issues': ['The portrait shows a different person.'], 'face_changed': True}
        job, provenance, stored, _ = self.exercise_generation(changed, job_extra={'likeness_fallback': True})
        self.assertEqual(job['_visual_review'], changed)
        self.assertEqual(provenance['status'], 'rejected_visual_review')

    def test_with_likeness_fallback_a_changed_face_can_never_be_a_usable_preview(self):
        for review in ({'severity': 'none', 'issues': [], 'face_changed': True},
                       {'severity': 'review', 'issues': ['Slight margin drift.'], 'face_changed': True}):
            with self.subTest(severity=review['severity']):
                job, provenance, stored, _ = self.exercise_generation(review, job_extra={'likeness_fallback': True})
                self.assertEqual(provenance['status'], 'rejected_visual_review')
                self.assertEqual(job['_visual_review']['severity'], 'reject')
                self.assertTrue(job['_visual_review']['face_changed'])
                self.assertTrue(job['_visual_review']['issues'])

    def test_without_likeness_fallback_the_verdict_is_left_alone_and_the_preview_stays_deliverable(self):
        for extra in ({}, {'likeness_fallback': False}, {'likeness_fallback': 'yes'}):
            for review, status in (({'severity': 'none', 'issues': [], 'face_changed': True}, 'concept_ready'),
                                   ({'severity': 'review', 'issues': ['Slight margin drift.'], 'face_changed': True}, 'concept_ready_with_cleanup')):
                with self.subTest(extra=extra, severity=review['severity']):
                    job, provenance, stored, _ = self.exercise_generation(review, job_extra=extra)
                    self.assertEqual(provenance['status'], status)
                    self.assertEqual(job['_visual_review'], review)
                    self.assertEqual(stored, review)

    def test_with_likeness_fallback_off_the_reviewer_gets_exactly_the_ed80213_schema_and_instruction(self):
        import hashlib
        old_schema = ('{"type": "object", "properties": {"severity": {"type": "string", "enum": ["none", "review", "reject"]}, '
                      '"issues": {"type": "array", "items": {"type": "string", "maxLength": 300}, "maxItems": 5}}, '
                      '"required": ["severity", "issues"], "additionalProperties": false}')
        old_instruction = ('92f80b045f7e9d951424b1538788511a976dcdfc246adcb36afd66e4fea44927', 4809)   # sha256 and length at ed80213
        original = Path.write_text
        for extra in ({}, {'likeness_fallback': False}):
            for review in ({'severity': 'none', 'issues': []}, {'severity': 'review', 'issues': ['Minor cleanup.']}):
                schemas = []

                def spy(path, data, *args, **kwargs):
                    if path.name == 'review-schema.json':
                        schemas.append(data)
                    return original(path, data, *args, **kwargs)
                with self.subTest(extra=extra, severity=review['severity']), patch.object(Path, 'write_text', spy):
                    job, _, stored, instructions = self.exercise_generation(review, job_extra=extra)
                self.assertEqual(schemas[0], old_schema)
                self.assertEqual((hashlib.sha256(instructions[-1].encode()).hexdigest(), len(instructions[-1])), old_instruction)
                self.assertNotIn('face_changed', instructions[-1])
                self.assertEqual(job['_visual_review'], review)          # the reviewer's own dict, untouched
                self.assertEqual(stored, review)

    def test_review_schema_requires_face_changed(self):
        schemas = []
        original = Path.write_text

        def spy(path, data, *args, **kwargs):
            if path.name == 'review-schema.json':
                schemas.append(json.loads(data))
            return original(path, data, *args, **kwargs)
        with patch.object(Path, 'write_text', spy):
            self.exercise_generation({'severity': 'none', 'issues': [], 'face_changed': False}, job_extra={'likeness_fallback': True})
        self.assertEqual(schemas[0]['properties']['face_changed'], {'type': 'boolean'})
        self.assertIn('face_changed', schemas[0]['required'])

    def test_image_is_recovered_from_this_runs_own_thread_when_the_path_is_empty_or_wrong(self):
        clean = {'severity': 'none', 'issues': [], 'face_changed': False}
        thread = '0123abcd-4567-89ef-0123-456789abcdef'
        events = [json.dumps({'type': 'thread.started', 'thread_id': thread}), json.dumps({'type': 'turn.completed'})]
        made = b'\x89PNG\r\n\x1a\nrecovered-pixels'
        for value in ('', '/etc/passwd', '/nonexistent/generated_images/x.png'):
            with self.subTest(model_path=value), patch.object(worker, 'log') as log:
                self.exercise_generation(clean, image_value=value, events=events, extra_files=[(thread + '/new.png', made)], expected_image=made)
                self.assertIn('design_output_recovered', [call.args[0] for call in log.call_args_list])

    def test_nothing_is_recovered_without_this_runs_thread_or_a_fresh_image(self):
        clean = {'severity': 'none', 'issues': [], 'face_changed': False}
        thread = '0123abcd-4567-89ef-0123-456789abcdef'
        events = [json.dumps({'type': 'thread.started', 'thread_id': thread})]
        other = [json.dumps({'type': 'thread.started', 'thread_id': 'ffffffff-4567-89ef-0123-456789abcdef'})]
        made = b'\x89PNG\r\n\x1a\nother-pixels'
        # no thread.started, another run's thread folder, nothing in the folder: the old codes stand
        for case, events_, files, code in (
                ('no thread', [json.dumps({'type': 'turn.started'})], [(thread + '/a.png', made)], 'design_tool_unavailable'),
                ('other thread', other, [(thread + '/a.png', made)], 'design_tool_unavailable'),
                ('empty folder', events, [], 'design_tool_unavailable')):
            with self.subTest(case=case):
                self.exercise_generation({'severity': 'none', 'issues': [], 'face_changed': False}, image_value='',
                    events=events_, extra_files=files, expected_error=code)

    def test_recovery_picks_the_newest_valid_image_and_skips_links_stale_and_other_files(self):
        import os
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cfg = SimpleNamespace(codex_home=root / 'codex')
            thread = 'abcdef12-0000-0000-0000-000000000001'
            folder = cfg.codex_home / 'generated_images' / thread
            folder.mkdir(parents=True)
            events = root / 'events'
            events.write_text(json.dumps({'type': 'thread.started', 'thread_id': thread}))
            png = b'\x89PNG\r\n\x1a\nx'
            started = time.time()
            old, new, newer = folder / 'old.png', folder / 'new.jpg', folder / 'newer.png'
            old.write_bytes(png); os.utime(old, (started - 100, started - 100))
            new.write_bytes(b'\xff\xd8\xffjpeg'); os.utime(new, (started + 1, started + 1))
            newer.write_bytes(png); os.utime(newer, (started + 5, started + 5))
            (folder / 'notes.txt').write_bytes(b'text')
            secret = root / 'secret.png'
            secret.write_bytes(png)
            (folder / 'link.png').symlink_to(secret)
            os.utime(folder / 'link.png', (started + 9, started + 9), follow_symlinks=False)
            path, raw = design.recover_generated_file(cfg, events, started)
            self.assertEqual(path, newer)
            self.assertEqual(raw, png)
            newer.unlink(); new.unlink()
            self.assertIsNone(design.recover_generated_file(cfg, events, started))        # only stale, text and a link remain
            events.write_text(json.dumps({'type': 'thread.started', 'thread_id': '../../etc'}))
            self.assertIsNone(design.recover_generated_file(cfg, events, started))

    def test_failed_generation_leaves_redacted_failure_evidence_with_types_only(self):
        secret = 'sk-live1234567890abcdef'
        stderr = (b'x' * 5000) + (b'request failed Authorization: Bearer abcdefghijklmnop1234 token=' + secret.encode()
            + b' hex ' + b'a' * 40 + b' done')
        events = [json.dumps({'type': 'thread.started', 'thread_id': 'abcdef12-0000-0000-0000-000000000001'}),
                  json.dumps({'type': 'item.completed', 'item': {'type': 'agent_message', 'text': 'CUSTOMER PRIVATE TEXT'}}),
                  json.dumps({'type': 'turn.completed'})]
        job, provenance, _, _ = self.exercise_generation({'severity': 'none', 'issues': [], 'face_changed': False}, image_value='',
            events=events, stderr=stderr, expected_error='design_tool_unavailable')
        evidence = json.loads(self.archive_snapshot['failure.json'])
        self.assertEqual(evidence['error_code'], 'design_tool_unavailable')
        self.assertEqual(evidence['events'], ['thread.started', 'item.completed', 'turn.completed'])
        self.assertLessEqual(len(evidence['stderr_tail']), 2000)
        blob = json.dumps(evidence)
        for forbidden in (secret, 'abcdefghijklmnop1234', 'CUSTOMER PRIVATE TEXT', 'a' * 40):
            self.assertNotIn(forbidden, blob)
        self.assertIn('[redacted]', evidence['stderr_tail'])
        self.assertEqual(self.archive_modes['failure.json'], 0o600)

    def test_evidence_failure_never_masks_the_original_error(self):
        with patch.object(design.json, 'dump', side_effect=OSError('disk full')):
            self.exercise_generation({'severity': 'none', 'issues': [], 'face_changed': False}, image_value='',
                events=[json.dumps({'type': 'turn.started'})], expected_error='design_tool_unavailable')

    def test_the_model_cannot_pick_an_image_from_another_runs_thread_folder(self):
        clean = {'severity': 'none', 'issues': [], 'face_changed': False}
        other = '99999999-aaaa-bbbb-cccc-999999999999'
        theirs = b'\x89PNG\r\n\x1a\nanother-jobs-pixels'
        with patch.object(worker, 'log') as log:
            # a fresh image of a concurrent run sits next to ours; the model names it, our thread folder is empty
            self.exercise_generation(clean, expected_error='design_output_path_invalid',
                events=[json.dumps({'type': 'thread.started', 'thread_id': other})],
                image_value=None, extra_files=[])
        self.assertNotIn('design_output_recovered', [call.args[0] for call in log.call_args_list])

    def test_a_run_without_a_thread_can_not_claim_any_image_by_path(self):
        clean = {'severity': 'none', 'issues': [], 'face_changed': False}
        self.exercise_generation(clean, events=[json.dumps({'type': 'turn.started'})], expected_error='design_output_path_invalid')

    def test_attempt_three_is_accepted_and_four_is_not(self):
        for attempt, ok in ((1, True), (2, True), (3, True), (4, False), (0, False), ('3', False)):
            with self.subTest(attempt=attempt):
                directory = tempfile.TemporaryDirectory()
                self.addCleanup(directory.cleanup)
                cfg = SimpleNamespace(home=Path(directory.name))
                job = {'attempt': attempt}
                if ok:
                    self.assertTrue(str(design.archive_directory(cfg, job, 'j')).endswith(f'attempt-{attempt}'))
                else:
                    with self.assertRaisesRegex(worker.WorkerError, '^design_attempt_invalid$'):
                        design.archive_directory(cfg, job, 'j')


if __name__ == '__main__':
    unittest.main()
