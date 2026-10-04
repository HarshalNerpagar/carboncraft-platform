"""Reviewed sample assets and bounded native-media delivery for the pilot."""
import asyncio
import hashlib
import io
import json
import os
from pathlib import Path
import re
import tempfile
import time
import warnings

from PIL import Image, ImageOps

SAMPLES = Path(__file__).with_name("customer_pilot_samples")
UPLOADS = Path(__file__).resolve().parents[2] / "uploads"
MAX_SOURCE_BYTES = 12_000_000
MAX_IMAGE_BYTES = 5_000_000
ORDER_GUIDE_IMAGE = "https://i.ytimg.com/vi/742ZIBOSYqs/maxresdefault.jpg"


def normalize_outbound_image(raw):
    """Decode actual bytes, flatten transparency and strip metadata for WhatsApp.

    Website WebP previews are not supported as normal WhatsApp image messages.
    Keep readable artwork at up to 2400px rather than using the smaller vision
    context representation. Never merely relabel a WebP file as JPEG.
    """
    if not 0 < len(raw) <= MAX_SOURCE_BYTES:
        raise ValueError("Media source size invalid")
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        with Image.open(io.BytesIO(raw)) as source:
            if source.format not in {"JPEG", "PNG", "WEBP"} or source.width * source.height > 24_000_000:
                raise ValueError("Media image format invalid")
            if getattr(source, "n_frames", 1) != 1:
                raise ValueError("Animated image unsupported")
            source = ImageOps.exif_transpose(source)
            source.thumbnail((2400, 2400))
            rgba = source.convert("RGBA")
            frame = Image.new("RGB", source.size, "white")
            frame.paste(rgba, mask=rgba.getchannel("A"))
            for quality in (92, 85, 75):
                output = io.BytesIO()
                frame.save(output, format="JPEG", quality=quality, optimize=True)
                content = output.getvalue()
                if len(content) <= MAX_IMAGE_BYTES:
                    return content
    raise ValueError("Media image size invalid")


async def catalogue_image(reference):
    # Resolve only reviewed catalogue URLs, including payloads queued before the
    # fix. No model/customer URL, redirect or provider authorization on downloads.
    approved = set()
    for name in ("customer_pilot_catalogue.json", "customer_pilot_catalogue_full.json"):
        approved.update(a.get("image_url") for a in json.loads(Path(__file__).with_name(name).read_text()))
    if not isinstance(reference, str) or reference not in approved:
        raise ValueError("Media image URL not approved")
    filename = "pilot-catalogue-v1-" + hashlib.sha256(reference.encode()).hexdigest() + ".jpg"
    UPLOADS.mkdir(exist_ok=True)
    target = UPLOADS / filename
    if target.is_symlink():
        raise ValueError("Invalid catalogue cache file")
    if target.exists() and time.time() - target.stat().st_mtime < 86400:
        content = target.read_bytes()
        if 0 < len(content) <= MAX_IMAGE_BYTES and content.startswith(b"\xff\xd8\xff"):
            return filename, content
    from app.integrations.http_pool import pooled_client
    async with asyncio.timeout(20):
        async with pooled_client(timeout=15) as http:
            async with http.stream("GET", reference, timeout=15, follow_redirects=False) as response:
                if response.status_code != 200:
                    raise ValueError("Catalogue image download failed")
                raw = bytearray()
                async for chunk in response.aiter_bytes():
                    raw.extend(chunk)
                    if len(raw) > MAX_SOURCE_BYTES:
                        raise ValueError("Media source size invalid")
    content = await asyncio.to_thread(normalize_outbound_image, bytes(raw))
    # Atomic replacement prevents concurrent sends from reading partial JPEGs.
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=UPLOADS, prefix=".catalogue-", delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(content)
        os.replace(temporary, target)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return filename, content


def samples():
    return json.loads((SAMPLES / "manifest.json").read_text())


def design_payload(asset):
    kind = "Real sample photo" if asset.get("asset_kind") == "sample_photo" else "Design preview"
    caption = f'*{asset["name"]}*\n{asset.get("finish", "")} · {kind.lower()}'
    if asset.get("website_url"):
        label = "Browse AmEx-style designs" if asset.get("link_kind") == "range" else "View design"
        caption += f'\n\n{label}: {asset["website_url"]}'
    if asset.get("filename") and asset.get("sha256"):
        return {"_sample_id": asset["id"], "type": "image", "image": {"caption": caption}}
    return {"_design_id": asset["id"], "type": "image", "image": {"link": asset["image_url"], "caption": caption}}


async def materialize(payload, client):
    """The model selects IDs only. It cannot supply a file path or provider ID."""
    if payload.get('type') == 'video' and payload.get('_video_resource'):
        from app.services.customer_pilot_amex_resources import read_video
        filename, content = await asyncio.to_thread(read_video, UPLOADS,
            payload['_video_resource'], payload['video'].get('link'))
        media_id = await upload_media(client, filename, content, 'video/mp4')
        return {**payload, '_media_log': 'local:' + filename, 'video': {
            'id': media_id, 'caption': payload['video'].get('caption', '')}}
    if payload.get("type") == "document":
        from app.services.customer_pilot_catalogue_document import read_document
        reference = payload.get("document", {}).get("link")
        filename, content = await asyncio.to_thread(read_document, UPLOADS, reference)
        media_id = await upload_media(client, filename, content, "application/pdf")
        return {**payload, "_media_log": reference, "document": {
            "id": media_id, "filename": filename, "caption": payload["document"].get("caption", "")}}
    remote = payload.get("image", {}).get("link") if payload.get("type") == "image" else None
    if not payload.get("_sample_id") and not payload.get("_local_media") and not remote:
        return payload
    if remote == ORDER_GUIDE_IMAGE:
        return payload  # Already a supported JPEG; retain guide-context identity.
    if remote and not payload.get('_sample_id') and not payload.get('_local_media'):
        filename, content = await catalogue_image(remote)
    elif payload.get("_sample_id"):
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
    if not 0 < len(content) <= MAX_IMAGE_BYTES:
        raise ValueError("Media size invalid")
    mime = "image/png" if filename.endswith(".png") else "image/jpeg"
    media_id = await upload_media(client, filename, content, mime)
    return {**payload, "_media_log": "local:" + filename,
        "image": {"id": media_id, "caption": payload["image"]["caption"]}}


async def upload_media(client, filename, content, mime):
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
    return media_id
