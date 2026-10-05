"""Corrections are tied to the exact failed work, with missing archives nonfatal."""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
import design_worker as design

class DesignCorrectionTests(unittest.TestCase):
    def test_retry_uses_only_own_unchanged_rejected_output(self):
        with TemporaryDirectory() as directory:
            cfg=SimpleNamespace(home=Path(directory))
            job={'id':'same-job','lease_token':'lease','attempt':2,'brief':'Two distinct logo options',
                 'finish_id':'CC-BLANK-01','repair_feedback':['An option was omitted.'],
                 'references':[{'source_id':'source-a','sha256':'source-hash','source_kind':'message','width':800,'height':800}]}
            archive=cfg.home/'design-previews'/'same-job'/'attempt-1';archive.mkdir(parents=True)
            image=archive/'preview.png';image.write_bytes(b'\x89PNG\r\n\x1a\nsynthetic')
            saved={'job_id':job['id'],'brief':job['brief'],'finish_id':job['finish_id'],
                   'references':design.reference_provenance(job),'status':'rejected_visual_review',
                   'sha256':hashlib.sha256(image.read_bytes()).hexdigest()}
            p=archive/'provenance.json';p.write_text(json.dumps(saved))
            self.assertEqual(design.previous_rejected_image(cfg,job),image)
            for change in ({'id':'another-job'},{'brief':'Different lettering'}, {'finish_id':'CC-BLANK-04'},
                           {'mockup_layout':'front_only'},{'output_kind':'engraving_artwork'},
                           {'references':[]},{'repair_feedback':[]},{'attempt':1}):
                with self.subTest(change=change):self.assertIsNone(design.previous_rejected_image(cfg,{**job,**change}))
            for corrupt in ({**saved,'status':'concept_ready'}, {**saved,'sha256':'wrong'}, [], None):
                p.write_text(json.dumps(corrupt));self.assertIsNone(design.previous_rejected_image(cfg,job))
            p.write_text(json.dumps(saved));image.unlink()
            outside=cfg.home/'outside.png';outside.write_bytes(b'secret');image.symlink_to(outside)
            self.assertIsNone(design.previous_rejected_image(cfg,job))
            p.unlink();self.assertIsNone(design.previous_rejected_image(cfg,job))

if __name__=='__main__':unittest.main()
