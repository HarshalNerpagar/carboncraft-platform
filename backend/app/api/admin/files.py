"""
CarbonCraft AI System - File Upload API Endpoints

File upload and attachment management for the admin dashboard.
"""

from datetime import datetime
from typing import List, Optional
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.services.file_service import FileService
from app.models.agent import Agent
from app.api.deps import get_current_agent

logger = structlog.get_logger(__name__)

router = APIRouter(tags=["Files"])


class AttachmentResponse(BaseModel):
    """Response model for file attachments."""

    id: UUID
    order_id: Optional[UUID] = None
    file_type: str
    file_name: str
    file_size: Optional[int] = None
    mime_type: Optional[str] = None
    card_side: Optional[str] = None
    description: Optional[str] = None
    uploaded_at: datetime
    url: str
    is_payment_proof: bool = False
    source_message_id: Optional[UUID] = None
    payment_proof_reviewed_at: Optional[datetime] = None
    receipt_metadata: Optional[dict] = None

    model_config = ConfigDict(from_attributes=True)


def _attachment_to_response(attachment, service: FileService) -> AttachmentResponse:
    """Convert OrderAttachment model to response."""
    return AttachmentResponse(
        id=attachment.id,
        order_id=attachment.order_id,
        file_type=attachment.file_type.value,
        file_name=attachment.file_name,
        file_size=attachment.file_size,
        mime_type=attachment.mime_type,
        card_side=attachment.card_side.value if attachment.card_side else None,
        description=attachment.description,
        uploaded_at=attachment.uploaded_at,
        url=service.get_file_url(attachment),
        is_payment_proof=attachment.is_payment_proof,
        source_message_id=attachment.source_message_id,
        payment_proof_reviewed_at=attachment.payment_proof_reviewed_at,
        receipt_metadata=attachment.receipt_metadata,
    )


@router.post("/upload", response_model=AttachmentResponse)
async def upload_file(
    file: UploadFile = File(...),
    order_id: Optional[UUID] = Query(default=None, description="Link to order (optional)"),
    card_side: Optional[str] = Query(default=None, description="Card side: front, back, other"),
    description: Optional[str] = Query(default=None, max_length=500),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Upload a single file.
    Optionally link to an order and specify card side (front/back).

    Supported file types:
    - Images: jpg, jpeg, png, webp, gif
    - Audio: mp3, wav, m4a, ogg, webm
    - Video: mp4, webm, mov
    - Documents: pdf

    Max file size: 20MB
    """
    logger.info(
        "Uploading file",
        filename=file.filename,
        content_type=file.content_type,
        order_id=str(order_id) if order_id else None,
    )

    service = FileService(db)

    try:
        attachment = await service.upload_file(
            file=file,
            order_id=order_id,
            card_side=card_side,
            description=description,
        )
        return _attachment_to_response(attachment, service)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/upload-multiple", response_model=List[AttachmentResponse])
async def upload_multiple_files(
    files: List[UploadFile] = File(...),
    order_id: Optional[UUID] = Query(default=None, description="Link to order (optional)"),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Upload multiple files at once (max 10).
    """
    logger.info(
        "Uploading multiple files",
        file_count=len(files),
        order_id=str(order_id) if order_id else None,
    )

    service = FileService(db)

    try:
        attachments = await service.upload_multiple(files, order_id)
        return [_attachment_to_response(att, service) for att in attachments]
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/link-to-order")
async def link_files_to_order(
    attachment_ids: List[UUID],
    order_id: UUID = Query(..., description="Order ID to link files to"),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Link previously uploaded files to an order.
    Use this when files were uploaded before order creation.
    """
    logger.info(
        "Linking files to order",
        order_id=str(order_id),
        attachment_count=len(attachment_ids),
    )

    service = FileService(db)
    attachments = await service.link_files_to_order(attachment_ids, order_id)

    return {
        "linked_count": len(attachments),
        "attachment_ids": [str(att.id) for att in attachments],
    }


@router.get("/order/{order_id}", response_model=List[AttachmentResponse])
async def get_order_files(
    order_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Get all files attached to an order."""
    service = FileService(db)
    attachments = await service.get_order_files(order_id)

    return [_attachment_to_response(att, service) for att in attachments]


@router.get("/{attachment_id}", response_model=AttachmentResponse)
async def get_file(
    attachment_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Get file metadata by ID."""
    service = FileService(db)
    attachment = await service.get_attachment(attachment_id)

    if not attachment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="File not found",
        )

    return _attachment_to_response(attachment, service)


@router.get("/{attachment_id}/download")
async def download_file(
    attachment_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Download a file by attachment ID."""
    service = FileService(db)
    attachment = await service.get_attachment(attachment_id)

    if not attachment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="File not found",
        )

    from pathlib import Path

    file_path = Path(attachment.file_path)
    if attachment.storage_provider == 'mira_payment_proof':
        from app.services.order_payment_proofs import PROOFS
        if file_path.is_symlink() or not file_path.resolve().is_relative_to(PROOFS.resolve()):
            raise HTTPException(status_code=404, detail='Payment screenshot unavailable')
    if not file_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="File not found on disk",
        )

    return FileResponse(
        path=file_path,
        filename=attachment.file_name,
        media_type=attachment.mime_type,
        headers={'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'} if attachment.is_payment_proof else None,
    )


@router.patch("/{attachment_id}", response_model=AttachmentResponse)
async def update_file_metadata(
    attachment_id: UUID,
    card_side: Optional[str] = Query(default=None, description="Card side: front, back, other"),
    description: Optional[str] = Query(default=None, max_length=500),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Update file metadata (card side, description)."""
    service = FileService(db)
    attachment = await service.update_attachment(
        attachment_id=attachment_id,
        card_side=card_side,
        description=description,
    )

    if not attachment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="File not found",
        )

    return _attachment_to_response(attachment, service)


@router.delete("/{attachment_id}")
async def delete_file(
    attachment_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Delete a file attachment."""
    service = FileService(db)

    if await service.delete_file(attachment_id):
        return {"message": "File deleted"}
    else:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="File not found",
        )


@router.post("/cleanup")
async def cleanup_unlinked_files(
    older_than_hours: int = Query(default=24, ge=1, le=168, description="Hours since upload"),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Clean up files not linked to any order.
    Deletes files that were uploaded but never linked to an order.
    """
    logger.info(
        "Running file cleanup",
        older_than_hours=older_than_hours,
    )

    service = FileService(db)
    count = await service.cleanup_unlinked_files(older_than_hours)

    return {"deleted_count": count}


@router.get("/unlinked/list", response_model=List[AttachmentResponse])
async def list_unlinked_files(
    older_than_hours: int = Query(default=24, ge=1, le=168),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """List files not linked to any order (for review before cleanup)."""
    service = FileService(db)
    attachments = await service.get_unlinked_files(older_than_hours)

    return [_attachment_to_response(att, service) for att in attachments]
