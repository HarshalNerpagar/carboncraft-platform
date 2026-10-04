"""Versioned, reviewed public catalogue. Models select an ID, never an upload path."""
import hashlib
import json
from pathlib import Path

MANIFEST = Path(__file__).with_name("customer_pilot_catalogue_document.json")
MAX_BYTES = 20_000_000


def metadata():
    return json.loads(MANIFEST.read_text())


def payload():
    info = metadata()
    return {"_resource": "design_catalogue", "_resource_version": info["sha256"], "type": "document", "document": {
        "link": info["url"], "filename": info["filename"],
        "caption": f'📖 *Our metal card designs*\n\nBrowse {info["count"]} designs. Send me the code or a screenshot of the one you like.'}}


def read_document(uploads, reference):
    info = metadata()
    filename = info["filename"]
    if reference != info["url"] or Path(filename).name != filename:
        raise ValueError("Document not approved")
    path = uploads / filename
    if path.is_symlink() or not 0 < path.stat().st_size <= MAX_BYTES:
        raise ValueError("Invalid catalogue file")
    content = path.read_bytes()
    if not content.startswith(b"%PDF-") or hashlib.sha256(content).hexdigest() != info["sha256"]:
        raise ValueError("Reviewed catalogue changed")
    return filename, content
