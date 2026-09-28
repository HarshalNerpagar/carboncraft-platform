"""Reviewed sample assets and bounded native-media delivery for the pilot."""
import hashlib
import json
from pathlib import Path
import re

SAMPLES = Path(__file__).with_name("customer_pilot_samples")
UPLOADS = Path(__file__).resolve().parents[2] / "uploads"


def samples():
    return json.loads((SAMPLES / "manifest.json").read_text())


def design_payload(asset):
    kind = "Real sample photo" if asset.get("asset_kind") == "sample_photo" else "Design preview"
    caption = f'*{asset["name"]}*\n{asset.get("finish", "")} · {kind.lower()}'
    if asset.get("website_url"):
        label = "Browse AmEx-style designs" if asset.get("link_kind") == "range" else "View design"
        caption += f'\n\n{label}: {asset["website_url"]}'
    if asset.get("asset_kind") == "sample_photo":
        return {"_sample_id": asset["id"], "type": "image", "image": {"caption": caption}}
    return {"type": "image", "image": {"link": asset["image_url"], "caption": caption}}


async def materialize(payload, client):
    """The model selects IDs only. It cannot supply a file path or provider ID."""
    if not payload.get("_sample_id") and not payload.get("_local_media"):
        return payload
    if payload.get("_sample_id"):
        asset = next(a for a in samples() if a["id"] == payload["_sample_id"])
        filename = asset["filename"]
        if Path(filename).name != filename:
            raise ValueError("Invalid reviewed sample")
        content = (SAMPLES / filename).read_bytes()
        if hashlib.sha256(content).hexdigest() != asset["sha256"]:
            raise ValueError("Reviewed sample changed")
        UPLOADS.mkdir(exist_ok=True)
        target = UPLOADS / filename
        if not target.exists():
            target.write_bytes(content)
    else:
        filename = payload["_local_media"]
        if not re.fullmatch(r"pilot-preview-[0-9a-f]{32}\.png", filename):
            raise ValueError("Invalid generated preview")
        target = UPLOADS / filename
        if target.is_symlink():
            raise ValueError("Invalid preview file")
        content = target.read_bytes()
    if not 0 < len(content) <= 5_000_000:
        raise ValueError("Media size invalid")
    mime = "image/png" if filename.endswith(".png") else "image/jpeg"
    from app.integrations.http_pool import pooled_client
    url = client.base_url.replace("https://graph.facebook.com/v18.0/", "https://graph.facebook.com/v21.0/") + "/media"
    headers = {k: v for k, v in client._get_headers().items() if k.lower() != "content-type"}
    async with pooled_client(timeout=30) as http:
        response = await http.post(url, headers=headers,
            data={"messaging_product": "whatsapp", "type": mime}, files={"file": (filename, content, mime)})
    if response.status_code >= 400:
        raise ValueError("Media upload failed")
    media_id = response.json().get("id")
    if not isinstance(media_id, str) or not media_id:
        raise ValueError("Media upload missing identity")
    return {**payload, "_media_log": "local:" + filename,
        "image": {"id": media_id, "caption": payload["image"]["caption"]}}
