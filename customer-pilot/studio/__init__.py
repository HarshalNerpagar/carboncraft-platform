"""Deterministic real-photo card preview renderer (no AI redraw).

The package is imported only by its own CLI (`python -m studio`) inside the studio venv. The thread caps are
set here, before numpy/onnxruntime/OpenCV are imported by any submodule.
"""
import os

os.environ["OMP_NUM_THREADS"] = "3"
os.environ["OPENBLAS_NUM_THREADS"] = "3"
os.environ["MKL_NUM_THREADS"] = "3"

DEFAULT_MODELS = "/usr/local/lib/carboncraft-pilot/studio-models"

# The only codes that leave this package. The worker maps them to WorkerError codes one to one.
CODES = ("design_source_low_res", "design_source_no_face", "design_source_group_photo", "design_studio_failed")


class StudioError(Exception):
    """A safe, fixed error code. Never carries customer data or upstream messages."""

    def __init__(self, code):
        if code not in CODES:
            code = "design_studio_failed"
        super().__init__(code)
        self.code = code
