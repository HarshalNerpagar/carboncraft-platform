"""
CarbonCraft AI System - Website File Upload API

Handles file uploads from website order form.
Maintains Laravel API response format.
"""

from typing import List, Optional
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.services.file_service import FileService

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/files", tags=["website-files"])


class FileUploadResponse(BaseModel):
    """Matches Laravel FileUploadController response."""

    success: bool = True
    attachment_id: str
    file_name: str
    file_type: str
    url: str


class MultiFileUploadResponse(BaseModel):
    """Multi-file upload response."""

    success: bool = True
    count: int
    attachment_ids: List[str]
    files: List[FileUploadResponse]


class FileLinkResponse(BaseModel):
    """Response for linking files to order."""

    success: bool = True
    linked_count: int


class OrderFilesResponse(BaseModel):
    """Response for getting order files."""

    success: bool = True
    files: List[dict]


@router.post("/upload", response_model=FileUploadResponse)
async def upload_file(
    file: UploadFile = File(...),
    card_side: Optional[str] = Query(default=None, description="front, back, or other"),
    db: AsyncSession = Depends(get_db),
):
    """
    POST /api/v1/files/upload
    Upload a file from website order form.
    """
    logger.info(
        "Website file upload",
        filename=file.filename,
        content_type=file.content_type,
        card_side=card_side,
    )

    service = FileService(db)

    try:
        attachment = await service.upload_file(file=file, card_side=card_side)

        return FileUploadResponse(
            success=True,
            attachment_id=str(attachment.id),
            file_name=attachment.file_name,
            file_type=attachment.file_type.value,
            url=service.get_file_url(attachment),
        )
    except ValueError as e:
        logger.warning("File upload failed", error=str(e))
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"success": False, "message": str(e)},
        )


@router.post("/upload-multiple", response_model=MultiFileUploadResponse)
async def upload_multiple_files(
    files: List[UploadFile] = File(...),
    db: AsyncSession = Depends(get_db),
):
    """
    POST /api/v1/files/upload-multiple
    Upload multiple files at once (max 10).
    """
    logger.info("Website multi-file upload", file_count=len(files))

    service = FileService(db)

    try:
        attachments = await service.upload_multiple(files)

        return MultiFileUploadResponse(
            success=True,
            count=len(attachments),
            attachment_ids=[str(att.id) for att in attachments],
            files=[
                FileUploadResponse(
                    success=True,
                    attachment_id=str(att.id),
                    file_name=att.file_name,
                    file_type=att.file_type.value,
                    url=service.get_file_url(att),
                )
                for att in attachments
            ],
        )
    except ValueError as e:
        logger.warning("Multi-file upload failed", error=str(e))
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"success": False, "message": str(e)},
        )


@router.post("/link-to-order", response_model=FileLinkResponse)
async def link_files_to_order(
    attachment_ids: List[str],
    order_id: str = Query(..., description="Order UUID to link files to"),
    db: AsyncSession = Depends(get_db),
):
    """
    POST /api/v1/files/link-to-order
    Link uploaded files to an order after order creation.
    """
    logger.info(
        "Linking files to order",
        order_id=order_id,
        attachment_count=len(attachment_ids),
    )

    service = FileService(db)

    try:
        uuid_list = [UUID(aid) for aid in attachment_ids]
        order_uuid = UUID(order_id)

        attachments = await service.link_files_to_order(uuid_list, order_uuid)

        return FileLinkResponse(success=True, linked_count=len(attachments))
    except ValueError as e:
        logger.warning("File linking failed", error=str(e))
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"success": False, "message": str(e)},
        )


@router.get("/order/{order_id}", response_model=OrderFilesResponse)
async def get_order_files(
    order_id: str,
    db: AsyncSession = Depends(get_db),
):
    """
    GET /api/v1/files/order/{orderId}
    Get all files for an order.
    """
    logger.info("Getting order files", order_id=order_id)

    service = FileService(db)

    try:
        attachments = await service.get_order_files(UUID(order_id))

        return OrderFilesResponse(
            success=True,
            files=[
                {
                    "id": str(att.id),
                    "file_name": att.file_name,
                    "file_type": att.file_type.value,
                    "card_side": att.card_side.value if att.card_side else None,
                    "url": service.get_file_url(att),
                }
                for att in attachments
            ],
        )
    except ValueError as e:
        logger.warning("Get order files failed", error=str(e))
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"success": False, "message": str(e)},
        )


@router.delete("/{attachment_id}")
async def delete_file(
    attachment_id: str,
    db: AsyncSession = Depends(get_db),
):
    """
    DELETE /api/v1/files/{attachmentId}
    Delete a file.
    """
    logger.info("Deleting file", attachment_id=attachment_id)

    service = FileService(db)

    try:
        if await service.delete_file(UUID(attachment_id)):
            return {"success": True, "message": "File deleted"}
        else:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"success": False, "message": "File not found"},
            )
    except ValueError as e:
        logger.warning("File deletion failed", error=str(e))
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"success": False, "message": str(e)},
        )
