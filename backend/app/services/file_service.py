"""
CarbonCraft AI System - File Upload Service

Handles file uploads and attachments for orders.
"""

import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Optional, Set

import structlog
from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.order_attachment import AttachmentType, CardSide, OrderAttachment

logger = structlog.get_logger(__name__)


class FileService:
    """Service for managing file uploads and attachments."""

    # Configuration
    UPLOAD_BASE_DIR = Path("uploads/order_attachments")
    MAX_FILE_SIZE = 20 * 1024 * 1024  # 20MB

    ALLOWED_IMAGE_TYPES: Set[str] = {
        "image/jpeg",
        "image/png",
        "image/webp",
        "image/gif",
        "image/heic",
        "image/heif",
    }
    ALLOWED_AUDIO_TYPES: Set[str] = {
        "audio/mpeg",
        "audio/wav",
        "audio/mp4",
        "audio/ogg",
        "audio/webm",
        "audio/x-m4a",
    }
    ALLOWED_VIDEO_TYPES: Set[str] = {
        "video/mp4",
        "video/webm",
        "video/quicktime",
    }
    ALLOWED_DOC_TYPES: Set[str] = {"application/pdf"}

    ALLOWED_IMAGE_EXTENSIONS: Set[str] = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".heic", ".heif"}
    ALLOWED_AUDIO_EXTENSIONS: Set[str] = {".mp3", ".wav", ".m4a", ".ogg", ".webm"}
    ALLOWED_VIDEO_EXTENSIONS: Set[str] = {".mp4", ".webm", ".mov"}
    ALLOWED_DOC_EXTENSIONS: Set[str] = {".pdf"}

    def __init__(self, db: AsyncSession):
        self.db = db
        self._ensure_directories()

    def _ensure_directories(self):
        """Create upload directories if they don't exist."""
        for subdir in ["images", "audio", "documents", "videos"]:
            (self.UPLOAD_BASE_DIR / subdir).mkdir(parents=True, exist_ok=True)

    def _get_file_type(self, content_type: str, filename: str) -> AttachmentType:
        """Determine file type category."""
        ext = Path(filename).suffix.lower()

        if content_type in self.ALLOWED_IMAGE_TYPES or ext in self.ALLOWED_IMAGE_EXTENSIONS:
            return AttachmentType.IMAGE
        elif content_type in self.ALLOWED_AUDIO_TYPES or ext in self.ALLOWED_AUDIO_EXTENSIONS:
            return AttachmentType.AUDIO
        elif content_type in self.ALLOWED_VIDEO_TYPES or ext in self.ALLOWED_VIDEO_EXTENSIONS:
            return AttachmentType.VIDEO
        elif content_type in self.ALLOWED_DOC_TYPES or ext in self.ALLOWED_DOC_EXTENSIONS:
            return AttachmentType.DOCUMENT
        else:
            raise ValueError(f"Unsupported file type: {content_type} ({ext})")

    def _validate_file(self, file: UploadFile, file_size: int):
        """Validate file before upload."""
        if file_size > self.MAX_FILE_SIZE:
            raise ValueError(
                f"File too large. Maximum size is {self.MAX_FILE_SIZE // (1024*1024)}MB"
            )

        # Get file type to validate it's allowed
        self._get_file_type(file.content_type, file.filename)

    async def upload_file(
        self,
        file: UploadFile,
        order_id: Optional[uuid.UUID] = None,
        card_side: Optional[str] = None,
        whatsapp_media_id: Optional[str] = None,
        description: Optional[str] = None,
        is_payment_proof: bool = False,
    ) -> OrderAttachment:
        """
        Upload a file and create an attachment record.
        If order_id is None, file is uploaded but not linked yet.
        """
        # Read file content
        content = await file.read()
        file_size = len(content)

        # Validate
        self._validate_file(file, file_size)

        # Determine file type and directory
        file_type = self._get_file_type(file.content_type, file.filename)
        subdir_map = {
            AttachmentType.IMAGE: "images",
            AttachmentType.AUDIO: "audio",
            AttachmentType.VIDEO: "videos",
            AttachmentType.DOCUMENT: "documents",
        }
        subdir = subdir_map.get(file_type, "documents")

        # Generate unique filename
        ext = Path(file.filename).suffix.lower()
        unique_filename = f"{uuid.uuid4()}{ext}"
        file_path = self.UPLOAD_BASE_DIR / subdir / unique_filename

        # Save file
        with open(file_path, "wb") as f:
            f.write(content)

        # Map card_side string to enum
        card_side_enum = None
        if card_side:
            card_side_map = {
                "front": CardSide.FRONT,
                "back": CardSide.BACK,
                "other": CardSide.OTHER,
            }
            card_side_enum = card_side_map.get(card_side.lower())

        # Create attachment record
        attachment = OrderAttachment(
            order_id=order_id,
            file_type=file_type,
            file_path=str(file_path),
            file_name=file.filename,
            file_size=file_size,
            mime_type=file.content_type,
            card_side=card_side_enum,
            whatsapp_media_id=whatsapp_media_id,
            description=description,
            is_payment_proof=is_payment_proof,
            storage_provider="local",
        )

        self.db.add(attachment)
        await self.db.commit()
        await self.db.refresh(attachment)

        logger.info(
            "File uploaded",
            attachment_id=str(attachment.id),
            file_name=file.filename,
            file_type=file_type.value,
            file_size=file_size,
            order_id=str(order_id) if order_id else None,
        )

        return attachment

    async def upload_multiple(
        self,
        files: List[UploadFile],
        order_id: Optional[uuid.UUID] = None,
    ) -> List[OrderAttachment]:
        """Upload multiple files at once."""
        if len(files) > 10:
            raise ValueError("Maximum 10 files per upload")

        attachments = []
        for file in files:
            attachment = await self.upload_file(file, order_id)
            attachments.append(attachment)

        return attachments

    async def link_files_to_order(
        self,
        attachment_ids: List[uuid.UUID],
        order_id: uuid.UUID,
    ) -> List[OrderAttachment]:
        """Link previously uploaded files to an order."""
        attachments = []

        for att_id in attachment_ids:
            result = await self.db.execute(
                select(OrderAttachment).where(OrderAttachment.id == att_id)
            )
            attachment = result.scalar_one_or_none()

            if attachment:
                attachment.order_id = order_id
                attachments.append(attachment)

        await self.db.commit()

        for att in attachments:
            await self.db.refresh(att)

        logger.info(
            "Files linked to order",
            order_id=str(order_id),
            attachment_count=len(attachments),
        )

        return attachments

    async def get_order_files(self, order_id: uuid.UUID) -> List[OrderAttachment]:
        """Get all files attached to an order."""
        result = await self.db.execute(
            select(OrderAttachment)
            .where(OrderAttachment.order_id == order_id)
            .order_by(OrderAttachment.uploaded_at.desc())
        )
        return list(result.scalars().all())

    async def get_attachment(self, attachment_id: uuid.UUID) -> Optional[OrderAttachment]:
        """Get attachment by ID."""
        result = await self.db.execute(
            select(OrderAttachment).where(OrderAttachment.id == attachment_id)
        )
        return result.scalar_one_or_none()

    async def delete_file(self, attachment_id: uuid.UUID) -> bool:
        """Delete a file and its record."""
        attachment = await self.get_attachment(attachment_id)
        if not attachment:
            return False

        # Delete physical file
        file_path = Path(attachment.file_path)
        if file_path.exists():
            file_path.unlink()

        # Delete record
        await self.db.delete(attachment)
        await self.db.commit()

        logger.info(
            "File deleted",
            attachment_id=str(attachment_id),
            file_name=attachment.file_name,
        )

        return True

    async def get_unlinked_files(self, older_than_hours: int = 24) -> List[OrderAttachment]:
        """Get files not linked to any order (for cleanup)."""
        cutoff = datetime.utcnow() - timedelta(hours=older_than_hours)

        result = await self.db.execute(
            select(OrderAttachment).where(
                OrderAttachment.order_id.is_(None),
                OrderAttachment.uploaded_at < cutoff,
            )
        )
        return list(result.scalars().all())

    async def cleanup_unlinked_files(self, older_than_hours: int = 24) -> int:
        """Delete unlinked files older than specified hours."""
        files = await self.get_unlinked_files(older_than_hours)
        count = 0

        for attachment in files:
            if await self.delete_file(attachment.id):
                count += 1

        logger.info(
            "Cleanup completed",
            deleted_count=count,
            older_than_hours=older_than_hours,
        )

        return count

    def get_file_url(self, attachment: OrderAttachment) -> str:
        """Get URL for accessing the file."""
        if attachment.storage_provider == 'mira_payment_proof':
            return f'/admin/files/{attachment.id}/download'
        # This returns a relative path - adjust based on your static file serving
        return f"/uploads/{attachment.file_path.replace('uploads/', '')}"

    async def update_attachment(
        self,
        attachment_id: uuid.UUID,
        card_side: Optional[str] = None,
        description: Optional[str] = None,
    ) -> Optional[OrderAttachment]:
        """Update attachment metadata."""
        attachment = await self.get_attachment(attachment_id)
        if not attachment:
            return None

        if card_side:
            card_side_map = {
                "front": CardSide.FRONT,
                "back": CardSide.BACK,
                "other": CardSide.OTHER,
            }
            attachment.card_side = card_side_map.get(card_side.lower())

        if description is not None:
            attachment.description = description

        await self.db.commit()
        await self.db.refresh(attachment)

        return attachment
