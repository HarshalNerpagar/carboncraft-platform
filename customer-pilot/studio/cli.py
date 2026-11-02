"""`python -m studio`: one JSON request on stdin, one JSON line on stdout, exit 0 either way.

    {"op":"photo","source_path":..,"blank_path":..,"finish_id":..,"treatment":..,"out_path":..}
    -> {"ok":true,"report":{..}}   or   {"ok":false,"error":"<code>"}

No traceback text is ever written to stdout. stderr carries only the exception class name.
"""
import hashlib
import json
import os
import sys
import tempfile

from . import StudioError

MAX_SOURCE_BYTES = 8_000_000
KEYS = {"op", "blank_path", "finish_id", "treatment", "out_path"}


def _request():
    """`source_path` (one reference) or `source_paths` (up to three, in order: the first clean single-person photo wins)."""
    raw = sys.stdin.buffer.read(65_537)
    if len(raw) > 65_536:
        raise StudioError("design_studio_failed")
    try:
        req = json.loads(raw)
    except ValueError:
        raise StudioError("design_studio_failed") from None
    if not isinstance(req, dict) or req.get("op") != "photo":
        raise StudioError("design_studio_failed")
    single, many = "source_path" in req, "source_paths" in req
    if single == many or set(req) != KEYS | {"source_path" if single else "source_paths"}:
        raise StudioError("design_studio_failed")
    paths = [req["source_path"]] if single else req["source_paths"]
    if (not isinstance(paths, list) or not 1 <= len(paths) <= 3 or any(not isinstance(p, str) or not p for p in paths)
            or any(not isinstance(req[k], str) or not req[k] for k in KEYS)):
        raise StudioError("design_studio_failed")
    req["paths"] = paths
    return req


def _write_atomic(path, data):
    directory = os.path.dirname(os.path.abspath(path))
    fd, temporary = tempfile.mkstemp(prefix=".studio-", dir=directory)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise
    with open(path, "rb") as handle:           # what was saved is what was checked
        if hashlib.sha256(handle.read()).digest() != hashlib.sha256(data).digest():
            raise StudioError("design_studio_failed")


def main():
    real_stdout = sys.stdout
    sys.stdout = sys.stderr            # a library that prints must never corrupt the one JSON line
    try:
        try:
            req = _request()
            from . import photo
            photo.block_network()
            sources = []
            for path in req["paths"]:
                with open(path, "rb") as handle:
                    data = handle.read(MAX_SOURCE_BYTES + 1)
                if not 0 < len(data) <= MAX_SOURCE_BYTES:
                    raise StudioError("design_studio_failed")
                sources.append(data)
            png, report = photo.render_photo(sources, req["blank_path"], req["finish_id"], req["treatment"])
            _write_atomic(req["out_path"], png)
            line = {"ok": True, "report": report}
        except StudioError as error:
            line = {"ok": False, "error": error.code}
        except BaseException as error:
            sys.stderr.write("studio_unexpected:" + type(error).__name__ + "\n")
            line = {"ok": False, "error": "design_studio_failed"}
    finally:
        sys.stdout = real_stdout
    sys.stdout.write(json.dumps(line, separators=(",", ":")) + "\n")
    sys.stdout.flush()
    return 0
