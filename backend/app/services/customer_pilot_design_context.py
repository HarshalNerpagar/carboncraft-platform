"""Reference-aware private design jobs; every asset belongs to this conversation."""
import asyncio
import base64
import hashlib
import io
from uuid import UUID

from PIL import Image, ImageOps
from pydantic import Field, model_validator, field_validator
from sqlalchemy import select

from app.models import Message
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.services.customer_pilot_policy import DesignRequest


class PrivateDesignRequest(DesignRequest):
    brief: str = Field(min_length=8, max_length=4000)
    # Defaults preserve already queued jobs; new model schemas require all fields.
    output_kind: str = Field(default='mockup', pattern='^(mockup|engraving_artwork)$')
    mockup_layout: str = Field(default='front_back', pattern='^(front_back|front_only)$')
    reference_message_ids: list[UUID] = Field(default_factory=list, max_length=3)
    reference_preview_ids: list[UUID] = Field(default_factory=list, max_length=2)

    @field_validator('reference_message_ids', 'reference_preview_ids', mode='before')
    @classmethod
    def wire_ids(cls, value):
        if not isinstance(value, list):
            raise ValueError('References must be a list')
        return [UUID(item) if isinstance(item, str) else item for item in value]

    @model_validator(mode='after')
    def references(self):
        ids = self.reference_message_ids + self.reference_preview_ids
        if len(ids) > 3 or len(set(ids)) != len(ids):
            raise ValueError('Choose up to three distinct references')
        if self.output_kind == 'engraving_artwork' and not ids:
            raise ValueError('Engraving conversion needs the actual source artwork')
        if self.render != 'generated' and (len(self.reference_message_ids) != 1 or self.reference_preview_ids
                or self.output_kind != 'mockup'):
            raise ValueError('A real-photo render is one customer photo and a mockup, nothing else')
        return self


def encode_reference(raw):
    """Retain native pixels up to 4096, strip metadata, bound the bridge payload."""
    if not 0 < len(raw) <= 12_000_000:
        raise ValueError('design_reference_size')
    with Image.open(io.BytesIO(raw)) as source:
        if source.format not in {'PNG', 'JPEG', 'WEBP'} or getattr(source, 'n_frames', 1) != 1 or source.width * source.height > 24_000_000:
            raise ValueError('design_reference_format')
        source = ImageOps.exif_transpose(source)
        source.thumbnail((4096, 4096))
        frame = Image.new('RGB', source.size, 'white')
        rgba = source.convert('RGBA')
        frame.paste(rgba, mask=rgba.getchannel('A'))
        output = io.BytesIO()
        frame.save(output, format='PNG')
        data, mime = output.getvalue(), 'image/png'
        # Large but valid photos need bounded transport, not a failed task.
        # Keep the best resolution that fits; never distort the aspect ratio.
        for edge, quality in [(4096, 95), (4096, 85), (3072, 85), (2048, 85), (1600, 85)]:
            if len(data) <= 2_000_000:
                break
            frame.thumbnail((edge, edge))
            output = io.BytesIO()
            frame.save(output, format='JPEG', quality=quality)
            data, mime = output.getvalue(), 'image/jpeg'
        if len(data) > 2_000_000:
            raise ValueError('design_reference_too_large')
        return {'mime_type': mime, 'base64': base64.b64encode(data).decode(),
                'sha256': hashlib.sha256(data).hexdigest(), 'width': frame.width, 'height': frame.height}


async def resolve_references(db, conv, session, request):
    from app.services import customer_pilot_context as visual
    from app.services.customer_pilot_staff_designs import preview_bytes
    result = []
    for identifier in request.reference_message_ids:
        message = await db.scalar(select(Message).where(Message.id == identifier, Message.conversation_id == conv.id))
        if not message:
            raise ValueError('design_reference_not_in_chat')
        if (message.media_url or '').startswith('local:'):
            # Reuse the existing traversal/symlink/size checks without its chat-thumbnail encoder.
            raw = await asyncio.to_thread(visual.image_bytes, message.media_url, normalize=False)
        else:
            raw = await visual.read_message_image(message)
        result.append({'source_id': str(identifier), 'source_kind': 'message', **encode_reference(raw)})
    for identifier in request.reference_preview_ids:
        row = await db.scalar(select(Entry).where(Entry.id == identifier, Entry.session_id == session.id, Entry.kind == 'design'))
        if not row or not (row.result or {}).get('has_preview'):
            raise ValueError('design_preview_not_in_chat')
        result.append({'source_id': str(identifier), 'source_kind': 'preview', **encode_reference(preview_bytes(row))})
    return result
