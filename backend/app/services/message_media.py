"""Private, bounded image cache shared by API workers; originals stay in uploads.

Only image previews and legacy remote originals live here. Quotes always address
the original message, so they never create their own media files.
"""
import asyncio
from contextlib import asynccontextmanager
import fcntl
import hashlib
from io import BytesIO
import os
from pathlib import Path
import time
from uuid import uuid4

from PIL import Image, ImageOps, UnidentifiedImageError

CACHE_ROOT = Path(os.getenv('MESSAGE_MEDIA_CACHE_DIR', '/app/media-cache'))
MAX_CACHE_BYTES = 512 * 1024 * 1024
MAX_SOURCE_BYTES = 25 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000
CACHE_TTL = 7 * 86400


@asynccontextmanager
async def cache_lock(root, key):
    # Fixed lock stripes bound the number of lock files, across all API workers.
    root.mkdir(parents=True, exist_ok=True)
    handle = (root / f'.lock-{int(key[:8], 16) % 64}').open('a')
    try:
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                await asyncio.sleep(0.05)
        yield
    finally:
        handle.close()


def atomic_write(path, content):
    tmp = path.with_name('.tmp-' + uuid4().hex)
    try:
        tmp.write_bytes(content)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def prune(root, keep):
    # Called off the event loop after writes. Never touches uploaded originals.
    entries = []
    now = time.time()
    for path in root.glob('*.cache'):
        try:
            stat = path.stat()
            entries.append((stat.st_mtime, stat.st_size, path))
        except FileNotFoundError:
            pass
    total = sum(size for _, size, _ in entries)
    for modified, size, path in sorted(entries):
        if total <= MAX_CACHE_BYTES and now - modified <= CACHE_TTL:
            continue
        if path in keep:
            continue
        # Do not evict another worker's in-flight read/generation.
        with (root / f'.lock-{int(path.name[:8], 16) % 64}').open('a') as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                if path.exists() and path.stat().st_mtime == modified:
                    path.unlink(missing_ok=True)
                    total -= size
            except (BlockingIOError, FileNotFoundError):
                continue


def thumbnail(content):
    try:
        with Image.open(BytesIO(content)) as source:
            if source.width * source.height > MAX_IMAGE_PIXELS:
                raise ValueError('Image is too large to preview')
            source.seek(0)  # Animated images have a still preview.
            image = ImageOps.exif_transpose(source)
            image.thumbnail((480, 480), Image.Resampling.LANCZOS)
            output = BytesIO()
            image.convert('RGB').save(output, format='WEBP', quality=78)
            return output.getvalue()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError('Image preview unavailable') from exc


async def image_resource(message_id, media_ref, uploads, variant, download, root=None):
    root = root or CACHE_ROOT
    local = None
    version = media_ref
    if media_ref.startswith('local:'):
        local = (uploads / media_ref[6:]).resolve()
        if not local.is_relative_to(uploads.resolve()):
            raise FileNotFoundError('Invalid media path')
        stat = await asyncio.to_thread(local.stat)
        version += f':{stat.st_mtime_ns}:{stat.st_size}'
    key = hashlib.sha256(f'{message_id}:{version}:preview-v1'.encode()).hexdigest()
    etag = f'W/"{key}-{variant}"'
    if local is not None and variant == 'original':
        return local, None, etag

    original = root / f'{key}-original.cache'
    preview = root / f'{key}-preview.cache'
    target = preview if variant == 'preview' else original
    async with cache_lock(root, key):
        if target.exists():
            await asyncio.to_thread(os.utime, target, None)
            return await asyncio.to_thread(target.read_bytes), 'image/webp' if variant == 'preview' else None, etag
        if local is not None:
            if local.stat().st_size > MAX_SOURCE_BYTES:
                raise ValueError('Image is too large to preview')
            content = await asyncio.to_thread(local.read_bytes)
        elif original.exists():
            content = await asyncio.to_thread(original.read_bytes)
        else:
            content = await download(media_ref)
            if not content:
                raise FileNotFoundError('Image unavailable')
            if len(content) > MAX_SOURCE_BYTES:
                raise ValueError('Image is too large to cache')
            await asyncio.to_thread(atomic_write, original, content)
        if variant == 'preview':
            result = await asyncio.to_thread(thumbnail, content)
            await asyncio.to_thread(atomic_write, preview, result)
        else:
            result = content
        await asyncio.to_thread(prune, root, {original, preview})
    return result, 'image/webp' if variant == 'preview' else None, etag


def quoted_message(message):
    """Same compact contract for history and live WebSocket replies."""
    if message is None:
        return None
    return {
        'id': str(message.id),
        'content': message.content,
        'direction': 'inbound' if message.sender_type.value == 'customer' else 'outbound',
        'message_type': message.message_type.value,
        'has_media': bool(message.media_url),
    }
