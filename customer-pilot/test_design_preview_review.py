"""Exercise the real generation/review boundary without spending image credits."""
import base64
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import design_worker as design
import worker


class DesignPreviewReviewTests(unittest.TestCase):
    def exercise_generation(self, review, *, private=False, expected_error=None, correction=False):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            generated = root / 'codex' / 'generated_images' / 'concept.png'
            generated.parent.mkdir(parents=True)
            image = b'\x89PNG\r\n\x1a\nmock-generated-pixels'
            generated.write_bytes(image)
            cfg = SimpleNamespace(home=root / 'home', codex_home=root / 'codex', work_dir=root / 'work')
            job = {'id': 'preview-test', 'lease_token': 'lease', 'model': 'gpt-6.1-sol',
                   'finish_id': 'CC-BLANK-01', 'brief': 'Preserve the customer portrait and ARJUN lettering.'}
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
                    value = review if result.name == 'review-result.json' else {'image_path': str(generated)}
                    result.write_text(json.dumps(value))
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
                    self.assertEqual(base64.b64decode(design.generate(cfg, job)), image)
            if correction:
                self.assertEqual(attachments[0][1][-1], previous)
                self.assertNotIn(previous, attachments[1][1])
                self.assertIn('REJECTED PREVIOUS OUTPUT', instructions[0])
                self.assertNotIn('REJECTED PREVIOUS OUTPUT', instructions[1])

            archive = cfg.home / 'design-previews' / job['id']
            provenance = json.loads((archive / 'provenance.json').read_text())
            stored_review = json.loads((archive / 'visual-review.json').read_text()) if (archive / 'visual-review.json').exists() else None
            return job, provenance, stored_review, instructions

    def test_public_cosmetic_cleanup_remains_usable_and_findings_are_preserved(self):
        review = {'severity': 'review', 'issues': ['Empty margin is slightly uneven; the requested portrait and lettering are intact.']}
        job, provenance, stored, instructions = self.exercise_generation(review)
        self.assertEqual(job['_visual_review'], review)
        self.assertEqual(stored, review)
        self.assertEqual(provenance['status'], 'concept_ready_with_cleanup')
        self.assertIn('No result is production approval.', instructions[-1])

    def test_clean_public_preview_is_not_claimed_to_require_staff_review(self):
        _, provenance, _, _ = self.exercise_generation({'severity': 'none', 'issues': []})
        self.assertEqual(provenance['status'], 'concept_ready')

    def test_correction_edits_failed_pixels_but_review_uses_original_sources(self):
        _, provenance, _, _ = self.exercise_generation({'severity': 'none', 'issues': []}, correction=True)
        self.assertIsNotNone(provenance['correction_source_sha256'])

    def test_private_preview_still_waits_for_explicit_staff_send(self):
        for review in ({'severity': 'none', 'issues': []},
                       {'severity': 'review', 'issues': ['Minor decorative line cleanup.']}):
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
                    review = {'severity': 'reject', 'issues': [issue]}
                    job, provenance, stored, _ = self.exercise_generation(review, private=private)
                    self.assertEqual(provenance['status'], 'rejected_visual_review')
                    self.assertEqual(stored, review)
                    self.assertEqual(job['_visual_review'], review)

    def test_invalid_or_inconsistent_review_never_becomes_ready(self):
        for review in ({'severity': 'none', 'issues': ['Unknown identity.']},
                       {'severity': 'review', 'issues': []},
                       {'severity': 'reject', 'issues': []},
                       {'severity': 'review', 'issues': [' ']},
                       {'severity': 'approved', 'issues': []}):
            with self.subTest(review=review):
                job, provenance, stored, _ = self.exercise_generation(review, expected_error='design_review_failed')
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


if __name__ == '__main__':
    unittest.main()
