"""Studio tests. Run with the studio venv (needs numpy, opencv, rembg, scikit-image):

    cd customer-pilot && /usr/local/lib/carboncraft-pilot/studio-venv/bin/python -m unittest studio.test_studio -v

Inputs are synthetic or skimage.data.astronaut() (public domain). No customer photos. Models come from STUDIO_MODELS
(default: the installed studio-models directory, then the lab models). Blanks come from STUDIO_BLANKS or the installed
design-assets directory; tests skip when those files are not present.
"""
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
PACKAGE_PARENT = HERE.parent


def _first(*candidates):
    for c in candidates:
        if c and Path(c).is_dir():
            return Path(c)
    return None


MODELS = _first(os.environ.get("STUDIO_MODELS"), "/usr/local/lib/carboncraft-pilot/studio-models", "/root/mira-image-lab/models")
BLANKS = _first(os.environ.get("STUDIO_BLANKS"), "/usr/local/lib/carboncraft-pilot/design-assets")
FINISHES = ("CC-BLANK-01", "CC-BLANK-02", "CC-BLANK-03", "CC-BLANK-04")
READY = MODELS is not None and BLANKS is not None and all((BLANKS / (f + ".png")).is_file() for f in FINISHES)
if MODELS is not None:
    os.environ["STUDIO_MODELS"] = str(MODELS)

if READY:
    import numpy as np
    from PIL import Image
    from studio import StudioError, photo
    from studio.geometry import Blank, check_master_intact
    import skimage.data


def png_of(array):
    buffer = io.BytesIO()
    Image.fromarray(array).save(buffer, format="PNG")
    return buffer.getvalue()


def jpeg_of(array, quality=92):
    buffer = io.BytesIO()
    Image.fromarray(array).save(buffer, format="JPEG", quality=quality)
    return buffer.getvalue()


def plain_picture(size=700):
    y, x = np.mgrid[0:size, 0:size]
    return np.stack([x * 255 // size, y * 255 // size, np.full((size, size), 90)], axis=2).astype(np.uint8)


def people(*sizes, gap=40):
    """Astronaut portraits of the given pixel sizes side by side on white (a stand-in for a group photo)."""
    height = max(sizes)
    canvas = np.full((height + 2 * gap, sum(sizes) + gap * (len(sizes) + 1), 3), 255, np.uint8)
    x = gap
    for size in sizes:
        canvas[gap:gap + size, x:x + size] = astronaut((size, size))
        x += size + gap
    return canvas


def astronaut(size=None):
    """Public-domain test portrait, scaled so the face is large enough for a good render."""
    im = Image.fromarray(skimage.data.astronaut())
    return np.asarray(im.resize(size or (1024, 1024), Image.LANCZOS))


@unittest.skipUnless(READY, "models or blanks not available on this machine")
class StudioRenderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = jpeg_of(astronaut())

    def blank_path(self, finish):
        return str(BLANKS / (finish + ".png"))

    def test_back_chip_and_outside_art_are_identical_on_all_four_blanks(self):
        for finish in FINISHES:
            for treatment in ("laser", "colour"):
                with self.subTest(finish=finish, treatment=treatment):
                    data, report = photo.render_photo(self.source, self.blank_path(finish), finish, treatment)
                    blank = Blank(self.blank_path(finish), finish)
                    check = check_master_intact(blank, np.asarray(Image.open(io.BytesIO(data)).convert("RGB")))
                    self.assertTrue(check["back_identical"] and check["chip_identical"]
                                    and check["chip_core_identical"] and check["bevel_and_outside_identical"])
                    self.assertGreater(check["changed_px"], 20000)       # something was actually drawn
                    self.assertTrue(report["master_intact"])
                    self.assertFalse(report["low_res"])
                    self.assertEqual(report["faces"], 1)

    def test_same_input_gives_the_same_bytes_twice(self):
        for treatment in ("laser", "colour"):
            a, _ = photo.render_photo(self.source, self.blank_path("CC-BLANK-02"), "CC-BLANK-02", treatment)
            b, _ = photo.render_photo(self.source, self.blank_path("CC-BLANK-02"), "CC-BLANK-02", treatment)
            self.assertEqual(hashlib.sha256(a).hexdigest(), hashlib.sha256(b).hexdigest())

    def test_a_tiny_face_is_low_res_and_never_rendered(self):
        small = jpeg_of(astronaut((190, 190)))
        with self.assertRaises(StudioError) as caught:
            photo.render_photo(small, self.blank_path("CC-BLANK-02"), "CC-BLANK-02", "colour")
        self.assertEqual(caught.exception.code, "design_source_low_res")

    def test_two_comparable_faces_are_a_group_photo_and_a_small_second_face_is_not(self):
        path = self.blank_path("CC-BLANK-02")
        with self.assertRaises(StudioError) as caught:
            photo.render_photo(jpeg_of(people(900, 800)), path, "CC-BLANK-02", "colour")
        self.assertEqual(caught.exception.code, "design_source_group_photo")
        data, report = photo.render_photo(jpeg_of(people(1000, 380)), path, "CC-BLANK-02", "colour")
        self.assertEqual(report["faces"], 2)
        self.assertIn("other_faces_small", report["notes"])

    def test_references_are_tried_in_order_and_the_first_single_person_photo_wins(self):
        path = self.blank_path("CC-BLANK-02")
        good, group, plain, tiny = jpeg_of(astronaut()), jpeg_of(people(900, 800)), jpeg_of(plain_picture()), jpeg_of(astronaut((190, 190)))
        for sources, index in (([good], 0), ([plain, good], 1), ([group, tiny, good], 2), ([good, plain], 0)):
            with self.subTest(index=index, n=len(sources)):
                _, report = photo.render_photo(sources, path, "CC-BLANK-02", "laser")
                self.assertEqual(report["reference_index"], index)
        for sources, code in (([plain, group], "design_source_group_photo"), ([plain, tiny], "design_source_low_res"),
                              ([tiny, group, plain], "design_source_group_photo"), ([plain, plain], "design_source_no_face")):
            with self.subTest(code=code):
                with self.assertRaises(StudioError) as caught:
                    photo.render_photo(sources, path, "CC-BLANK-02", "laser")
                self.assertEqual(caught.exception.code, code)
        with self.assertRaises(StudioError):
            photo.render_photo([good] * 4, path, "CC-BLANK-02", "laser")
        with self.assertRaises(StudioError):
            photo.render_photo([], path, "CC-BLANK-02", "laser")

    def test_a_detected_face_with_no_person_behind_it_is_not_a_face(self):
        """A card, logo or artwork that fools the detector: no person in the matte means no_face, not a blank render."""
        with mock.patch.object(photo.Models, "matte", return_value=np.zeros((1024, 1024), np.float32)):
            with self.assertRaises(StudioError) as caught:
                photo.render_photo(self.source, self.blank_path("CC-BLANK-02"), "CC-BLANK-02", "colour")
        self.assertEqual(caught.exception.code, "design_source_no_face")
        matte = np.ones((1024, 1024), np.float32)
        matte[:700, :] = 0.0                                   # the person is below the face, the face area itself is empty
        with mock.patch.object(photo.Models, "matte", return_value=matte):
            with self.assertRaises(StudioError) as caught:
                photo.render_photo(self.source, self.blank_path("CC-BLANK-02"), "CC-BLANK-02", "colour")
        self.assertEqual(caught.exception.code, "design_source_no_face")

    def test_a_picture_without_a_person_has_no_face(self):
        y, x = np.mgrid[0:700, 0:700]
        plain = np.stack([(x * 255 // 700), (y * 255 // 700), np.full((700, 700), 90)], axis=2).astype(np.uint8)
        with self.assertRaises(StudioError) as caught:
            photo.render_photo(jpeg_of(plain), self.blank_path("CC-BLANK-02"), "CC-BLANK-02", "laser")
        self.assertEqual(caught.exception.code, "design_source_no_face")

    def test_garbage_bytes_and_bad_arguments_are_safe_codes(self):
        for args in ((b"not an image", "CC-BLANK-02", "laser"), (self.source, "CC-BLANK-09", "laser"),
                     (self.source, "CC-BLANK-02", "sepia"), ("text", "CC-BLANK-02", "laser")):
            with self.subTest(args=args[1:]):
                with self.assertRaises(StudioError) as caught:
                    photo.render_photo(args[0], self.blank_path("CC-BLANK-02"), args[1], args[2])
                self.assertIn(caught.exception.code, {"design_source_no_face", "design_studio_failed"})

    def test_a_failed_master_check_is_never_a_sent_image(self):
        broken = {"shape": True, "back_identical": False, "chip_identical": True, "chip_core_identical": True,
                  "bevel_and_outside_identical": True, "changed_px": 99999}
        with mock.patch.object(photo, "check_master_intact", return_value=broken):
            with self.assertRaises(StudioError) as caught:
                photo.render_photo(self.source, self.blank_path("CC-BLANK-02"), "CC-BLANK-02", "colour")
        self.assertEqual(caught.exception.code, "design_studio_failed")

    def test_unexpected_crash_becomes_design_studio_failed(self):
        with mock.patch.object(photo, "treat_colour", side_effect=MemoryError("boom")):
            with self.assertRaises(StudioError) as caught:
                photo.render_photo(self.source, self.blank_path("CC-BLANK-02"), "CC-BLANK-02", "colour")
        self.assertEqual(caught.exception.code, "design_studio_failed")

    def test_edge_cleaning_only_touches_a_coloured_glow_on_a_grey_picture(self):
        h = w = 400
        y, x = np.mgrid[0:h, 0:w]
        r = np.hypot(x - 200, y - 200)
        alpha = photo.smooth((120 - r) / 4.0).astype(np.float32)
        grey = np.full((h, w, 3), 120, np.uint8)
        glow = grey.copy()
        ring = (r > 113) & (r < 119)
        glow[ring] = (230, 40, 60)
        colourful = np.zeros((h, w, 3), np.uint8)
        colourful[..., 0], colourful[..., 1], colourful[..., 2] = 200, 120, 60
        a, notes = alpha.copy(), []
        same_rgb, same_alpha = photo.clean_edge(colourful, a, notes)
        self.assertTrue(np.array_equal(same_rgb, colourful) and np.array_equal(same_alpha, a) and not notes)
        cleaned, new_alpha = photo.clean_edge(glow, a, notes)
        self.assertEqual(notes, ["edge_cleaned"])
        self.assertLess(float(np.abs(cleaned[ring & (r > 115) & (alpha > 0.3)].astype(int) - 120).mean()), 40)   # glow (110 off grey) mostly replaced
        self.assertLess(float(new_alpha.sum()), float(a.sum()))                                   # matte pulled in


@unittest.skipUnless(READY, "models or blanks not available on this machine")
class StudioModelTests(unittest.TestCase):
    def test_a_model_with_the_wrong_hash_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            for name in photo.MODEL_FILES:
                Path(directory, name).write_bytes(b"tampered")
            with self.assertRaises(StudioError) as caught:
                photo.verify_models(directory)
            self.assertEqual(caught.exception.code, "design_studio_failed")

    def test_a_missing_or_linked_model_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(StudioError):
                photo.verify_models(directory)
            for name in photo.MODEL_FILES:
                os.symlink(MODELS / name, Path(directory, name))
            with self.assertRaises(StudioError):
                photo.verify_models(directory)

    def test_the_manifest_matches_the_models_in_use(self):
        data = json.loads((HERE / "MODELS.json").read_text())
        names = {m["file"] for m in data["models"]}
        self.assertEqual(names, set(photo.MODEL_FILES))
        for m in data["models"]:
            self.assertEqual(len(m["sha256"]), 64)
            self.assertTrue(m["licence"] and m["licence_file"])
        self.assertEqual(photo.verify_models(str(MODELS)), str(MODELS))


@unittest.skipUnless(READY, "models or blanks not available on this machine")
class StudioCliTests(unittest.TestCase):
    def run_cli(self, request, models=None, stdin=None):
        env = {"PATH": "/usr/bin:/bin", "PYTHONPATH": str(PACKAGE_PARENT), "STUDIO_MODELS": models or str(MODELS), "LANG": "C.UTF-8"}
        done = subprocess.run([sys.executable, "-m", "studio"], input=stdin if stdin is not None else json.dumps(request).encode(),
                              capture_output=True, env=env, cwd=str(PACKAGE_PARENT), timeout=120)
        self.assertEqual(done.returncode, 0)
        lines = done.stdout.decode().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertNotIn("Traceback", done.stdout.decode())
        return json.loads(lines[0])

    def request(self, directory, source, finish="CC-BLANK-04", treatment="laser"):
        source_path = Path(directory, "source.jpg")
        source_path.write_bytes(source)
        return {"op": "photo", "source_path": str(source_path), "blank_path": str(BLANKS / (finish + ".png")),
                "finish_id": finish, "treatment": treatment, "out_path": str(Path(directory, "out.png"))}

    def test_success_writes_a_png_and_one_json_line(self):
        with tempfile.TemporaryDirectory() as directory:
            reply = self.run_cli(self.request(directory, jpeg_of(astronaut())))
            self.assertTrue(reply["ok"])
            report = reply["report"]
            for key in ("faces", "face_px", "upscale", "low_res", "seconds"):
                self.assertIn(key, report)
            out = Path(directory, "out.png")
            self.assertTrue(out.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertEqual(hashlib.sha256(out.read_bytes()).hexdigest(), report["png_sha256"])
            self.assertEqual(out.stat().st_mode & 0o077, 0)

    def test_errors_are_one_json_line_with_exit_zero(self):
        with tempfile.TemporaryDirectory() as directory:
            y, x = np.mgrid[0:500, 0:500]
            plain = np.stack([x * 255 // 500, y * 255 // 500, np.full((500, 500), 40)], axis=2).astype(np.uint8)
            self.assertEqual(self.run_cli(self.request(directory, jpeg_of(plain))), {"ok": False, "error": "design_source_no_face"})
            self.assertEqual(self.run_cli(self.request(directory, jpeg_of(astronaut((190, 190))))),
                             {"ok": False, "error": "design_source_low_res"})
            self.assertFalse(Path(directory, "out.png").exists())

    def test_several_references_in_order_and_the_report_says_which_was_used(self):
        with tempfile.TemporaryDirectory() as directory:
            plain = Path(directory, "plain.jpg")
            plain.write_bytes(jpeg_of(plain_picture()))
            good = self.request(directory, jpeg_of(astronaut()))
            request = {k: v for k, v in good.items() if k != "source_path"}
            request["source_paths"] = [str(plain), good["source_path"]]
            reply = self.run_cli(request)
            self.assertTrue(reply["ok"])
            self.assertEqual(reply["report"]["reference_index"], 1)
            group = Path(directory, "group.jpg")
            group.write_bytes(jpeg_of(people(900, 800)))
            request["source_paths"] = [str(plain), str(group)]
            self.assertEqual(self.run_cli(request), {"ok": False, "error": "design_source_group_photo"})
            for bad in ([], [str(plain)] * 4, "x", [1]):
                request["source_paths"] = bad
                self.assertEqual(self.run_cli(request), {"ok": False, "error": "design_studio_failed"})
            request["source_paths"] = [str(plain)]
            request["source_path"] = str(plain)                # both forms at once is a bad request
            self.assertEqual(self.run_cli(request), {"ok": False, "error": "design_studio_failed"})

    def test_bad_requests_and_missing_files_never_leak_a_traceback(self):
        with tempfile.TemporaryDirectory() as directory:
            good = self.request(directory, jpeg_of(astronaut()))
            expected = {"ok": False, "error": "design_studio_failed"}
            self.assertEqual(self.run_cli(None, stdin=b"not json"), expected)
            self.assertEqual(self.run_cli({**good, "op": "other"}), expected)
            self.assertEqual(self.run_cli({**good, "treatment": "sepia"}), expected)
            self.assertEqual(self.run_cli({**good, "source_path": str(Path(directory, "missing.jpg"))}), expected)
            self.assertEqual(self.run_cli({k: v for k, v in good.items() if k != "out_path"}), expected)

    def test_model_hash_mismatch_fails_closed_through_the_cli(self):
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryDirectory() as models:
            for name in photo.MODEL_FILES:
                Path(models, name).write_bytes(b"tampered")
            reply = self.run_cli(self.request(directory, jpeg_of(astronaut())), models=models)
            self.assertEqual(reply, {"ok": False, "error": "design_studio_failed"})
            self.assertFalse(Path(directory, "out.png").exists())


if __name__ == "__main__":
    unittest.main()
