"""Photos and documents in the hub group -> attached to the right order (ARCHITECTURE.md §7 "Photos and files").

Order, in this priority:
1. the message replies to an order card (ops_tg_messages) or to a message about one order;
2. the caption has a phone or an order code (live orders first);
3. a shipping label: the AWB from the file name (Shipping_Label_7X123398859.pdf) or the caption matches an order's
   AWB (ops flags.awb or orders.tracking_number);
4. otherwise Mira asks "Which order is this for?" with a few recent candidates (n1:fat:<file>:<order> buttons).

What is stored: an ``ops_files`` row (kind proof_photo, label_pdf, payment_screenshot, card_photo, other) and an
order timeline event (``engine.record`` kind photo/file). The bytes are fetched later, outside the webhook
(``fetch`` via the arq task ``ops_brain_fetch_file`` or the minute sweep ``fetch_pending``), at most 20 MB (cloud Bot
API limit), into the existing order-attachment storage tree (``FileService.UPLOAD_BASE_DIR``).

Follow-ups (proposals only, a person confirms): a label with an AWB on a READY TO SHIP order -> "Mark shipment
booked?" (book, awb); a photo replying to a MAKING card -> "Mark made?" (made, photo). Payment screenshots are only
attached and noted: money is confirmed on the card by Payments (no clean payment-proof capture path exists for
Telegram images; see docs/ops-hub/brain.md).
"""
from __future__ import annotations

import hashlib
import os
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional
from uuid import UUID

import structlog
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ops import OpsFile, OpsOrderState, OpsStaff, OpsTgMessage
from app.models.order import Order
from app.services.ops import engine
from app.services.ops.brain import parse

logger = structlog.get_logger(__name__)

MAX_BYTES = 20 * 1024 * 1024          # cloud Bot API getFile limit
FILE_KINDS = ("proof_photo", "label_pdf", "design", "payment_screenshot", "card_photo", "other")
_PAY_WORDS = re.compile(r"\b(?:payment|paid|pay|ss|screenshot|upi|gpay|g\s?pay|phonepe|paytm|advance|balance|remaining|"
                        r"utr|transaction|txn|received|jama)\b|₹|\brs\.?\s*\d", re.IGNORECASE)
_CARD_WORDS = re.compile(r"\b(?:customer'?s?\s+card|plastic\s+card|old\s+card|card\s+(?:aala|aale|ala|received|recieved|"
                         r"aal|aali|pohochla|mila)|bank\s+card)\b", re.IGNORECASE)
_DESIGN_WORDS = re.compile(r"\b(?:design|softcopy|soft\s+copy|mockup|preview|artwork)\b", re.IGNORECASE)
_LABEL_WORDS = re.compile(r"\b(?:label|awb|shiprocket|docket)\b", re.IGNORECASE)


@dataclass(frozen=True)
class MediaInfo:
    file_id: str
    unique_id: Optional[str]
    size: Optional[int]
    name: Optional[str]
    mime: Optional[str]
    is_photo: bool
    is_video: bool = False


def media_of(message: dict[str, Any]) -> Optional[MediaInfo]:
    """The largest photo, or the document/video of a Telegram message, or None."""
    if message.get("photo"):
        p = max(message["photo"], key=lambda x: (x.get("file_size") or 0, x.get("width") or 0))
        return MediaInfo(p["file_id"], p.get("file_unique_id"), p.get("file_size"), None, "image/jpeg", True)
    for key in ("document", "video", "animation"):
        d = message.get(key)
        if d and d.get("file_id"):
            return MediaInfo(d["file_id"], d.get("file_unique_id"), d.get("file_size"), d.get("file_name"),
                             d.get("mime_type"), False, key == "video")
    return None


def classify(info: MediaInfo, caption: str = "", stage: Optional[str] = None) -> str:
    """ops_files.kind from the file and caption (pure)."""
    name = (info.name or "").lower()
    if (info.mime == "application/pdf" or name.endswith(".pdf")) and (parse.awb_from_filename(info.name) or
                                                                       _LABEL_WORDS.search(caption) or "label" in name):
        return "label_pdf"
    if _PAY_WORDS.search(caption or ""):
        return "payment_screenshot"
    if _CARD_WORDS.search(caption or "") or stage == "awaiting_card":
        return "card_photo"
    if _DESIGN_WORDS.search(caption or "") or stage == "design":
        return "design"
    if info.is_photo or info.is_video or (info.mime or "").startswith("image/"):
        return "proof_photo" if stage in (None, "ready_for_production", "in_production", "made", "packed") else "other"
    return "other"


def awb_for(info: MediaInfo, caption: str = "") -> Optional[str]:
    return parse.awb_from_filename(info.name) or parse.awb_from_text(caption)


# ---------------------------------------------------------------- order resolution
# Integration precedence (docs/ops-hub/INTEGRATION.md): a reply gives order context only when it answers an order
# card or a reminder about one. Replies to prompts / proposals ("action"), digests and the brain's own replies don't:
# flows owns answers to its force-reply prompts, and nobody's chatter there becomes a note.
CONTEXT_KINDS: tuple[str, ...] = ("order_card", "alert")
NOTE_KINDS: tuple[str, ...] = ("order_card",)          # "reply to a card = note" only for real order cards


async def reply_target(db: AsyncSession, chat_id: Optional[int],
                       message_id: Optional[int]) -> tuple[Optional[UUID], Optional[str]]:
    """(order_id, kind) of the registered bot message replied to; order_id only for CONTEXT_KINDS."""
    if chat_id is None or message_id is None:
        return None, None
    row = (await db.execute(select(OpsTgMessage.order_id, OpsTgMessage.kind).where(
        OpsTgMessage.chat_id == chat_id, OpsTgMessage.message_id == message_id))).first()
    if row is None:
        return None, None
    order_id, kind = row
    return (order_id if kind in CONTEXT_KINDS else None), kind


async def order_for_message(db: AsyncSession, chat_id: Optional[int], message_id: Optional[int]) -> Optional[UUID]:
    """The order a replied-to bot message is about (order cards and reminders only, see CONTEXT_KINDS)."""
    return (await reply_target(db, chat_id, message_id))[0]


async def orders_by_awb(db: AsyncSession, awb: str) -> list[UUID]:
    awb = awb.strip().upper()
    q = (select(Order.id).join(OpsOrderState, OpsOrderState.order_id == Order.id, isouter=True)
         .where(or_(OpsOrderState.flags["awb"].astext == awb, Order.tracking_number == awb)).limit(3))
    return list((await db.scalars(q)).all())


async def candidates_for(db: AsyncSession, kind: str, *, limit: int = 4) -> list[UUID]:
    """Most recently active live orders a file of this kind most likely belongs to ('Which order?' buttons)."""
    stages_for = {"label_pdf": ("ready_to_ship", "label_ready"), "payment_screenshot": ("awaiting_balance", "awaiting_payment"),
                  "card_photo": ("awaiting_card",), "design": ("design", "awaiting_details")}
    wanted = stages_for.get(kind, ("in_production", "made", "ready_for_production"))
    q = (select(OpsOrderState.order_id).where(OpsOrderState.live.is_(True), OpsOrderState.stage.in_(wanted))
         .order_by(OpsOrderState.last_activity_at.desc()).limit(limit))
    return list((await db.scalars(q)).all())


# ---------------------------------------------------------------- storing
async def existing(db: AsyncSession, unique_id: Optional[str], order_id: Optional[UUID]) -> Optional[OpsFile]:
    if not unique_id:
        return None
    q = select(OpsFile).where(OpsFile.tg_file_unique_id == unique_id)
    q = q.where(OpsFile.order_id == order_id) if order_id else q.where(OpsFile.order_id.is_(None))
    return await db.scalar(q.limit(1))


async def store(db: AsyncSession, info: MediaInfo, kind: str, *, order_id: Optional[UUID], staff: Optional[OpsStaff],
                caption: str = "", awb: Optional[str] = None, commit: bool = True,
                now: Optional[datetime] = None) -> tuple[OpsFile, bool]:
    """ops_files row (+ timeline event when the order is known). Returns (row, created). Idempotent per
    (telegram file_unique_id, order)."""
    now = now or datetime.now(timezone.utc)
    old = await existing(db, info.unique_id, order_id)
    if old is not None:
        return old, False
    row = OpsFile(id=uuid.uuid4(), order_id=order_id, kind=kind if kind in FILE_KINDS else "other",
                  tg_file_id=info.file_id[:255], tg_file_unique_id=(info.unique_id or "")[:64] or None,
                  mime=(info.mime or "")[:100] or None, bytes=info.size, uploaded_by_staff_id=staff.id if staff else None,
                  created_at=now)
    db.add(row)
    await db.flush()
    if order_id is not None:
        await _record(db, row, staff, caption=caption, awb=awb, now=now, commit=False)
    if commit:
        await db.commit()
    return row, True


async def _record(db: AsyncSession, row: OpsFile, staff: Optional[OpsStaff], *, caption: str = "",
                  awb: Optional[str] = None, now: Optional[datetime] = None, commit: bool = False) -> int:
    actor = engine.Actor.of(staff) if staff is not None else engine.Actor.system()
    payload = {"file_id": str(row.id), "kind": row.kind, "mime": row.mime, "bytes": row.bytes}
    if awb:
        payload["awb"] = awb
    return await engine.record(db, row.order_id, "photo" if (row.mime or "").startswith("image/") else "file", actor,
                               source="telegram", note=(caption or "")[:500] or None, payload=payload, commit=commit,
                               now=now)


async def attach(db: AsyncSession, file_row_id: UUID, order_id: UUID, staff: Optional[OpsStaff], *,
                 awb: Optional[str] = None, commit: bool = True) -> Optional[OpsFile]:
    """Attach a previously unattached file (the 'Which order?' button). None if it is gone or already attached."""
    row = await db.get(OpsFile, file_row_id, with_for_update=True)
    if row is None or row.order_id is not None:
        return None
    dup = await existing(db, row.tg_file_unique_id, order_id)
    if dup is not None:
        return dup
    row.order_id = order_id
    await db.flush()
    await _record(db, row, staff, awb=awb, commit=False)
    if commit:
        await db.commit()
    return row


def _subdir(mime: Optional[str], name: Optional[str]) -> tuple[str, str]:
    """(subdir, extension) following FileService's layout: images | documents | videos | audio."""
    m = (mime or "").lower()
    ext = Path(name or "").suffix.lower()
    if m.startswith("image/") or ext in (".jpg", ".jpeg", ".png", ".webp", ".heic"):
        return "images", ext or ".jpg"
    if m.startswith("video/") or ext in (".mp4", ".mov", ".webm"):
        return "videos", ext or ".mp4"
    if m.startswith("audio/"):
        return "audio", ext or ".ogg"
    return "documents", ext or (".pdf" if m == "application/pdf" else ".bin")


def storage_root() -> Path:
    try:
        from app.services.file_service import FileService
        return Path(FileService.UPLOAD_BASE_DIR)
    except Exception:  # pragma: no cover
        return Path("uploads/order_attachments")


async def fetch(db: AsyncSession, bot: Any, file_row_id: UUID, *, root: Optional[Path] = None,
                commit: bool = True) -> Optional[str]:
    """Download one stored file's bytes from Telegram (≤ 20 MB) into the order-attachment tree. Idempotent.
    Returns the storage path or None (too big, gone, or Telegram refused)."""
    row = await db.get(OpsFile, file_row_id)
    if row is None or row.storage_path or not row.tg_file_id:
        return row.storage_path if row is not None else None
    if row.bytes and row.bytes > MAX_BYTES:
        return None
    try:
        meta = await bot.get_file(row.tg_file_id)
        size = meta.get("file_size") or 0
        if size > MAX_BYTES or not meta.get("file_path"):
            return None
        content: bytes = await bot.download_file(meta["file_path"])
    except Exception as e:  # never raise into the caller; the next sweep may retry once the API is back
        logger.warning("ops brain: file fetch failed", file_id=str(row.id), error=type(e).__name__)
        return None
    if len(content) > MAX_BYTES:
        return None
    sha = hashlib.sha256(content).hexdigest()
    dup = await db.scalar(select(OpsFile).where(OpsFile.sha256 == sha, OpsFile.order_id == row.order_id,
                                                OpsFile.id != row.id).limit(1)) if row.order_id else None
    if dup is not None and dup.storage_path:
        row.storage_path, row.bytes = dup.storage_path, len(content)
    else:
        sub, ext = _subdir(row.mime, meta.get("file_path"))
        base = (root or storage_root()) / sub
        base.mkdir(parents=True, exist_ok=True)
        path = base / f"{uuid.uuid4()}{ext}"
        tmp = path.with_suffix(path.suffix + ".part")
        with open(tmp, "wb") as fh:
            fh.write(content)
        os.chmod(tmp, 0o640)
        os.replace(tmp, path)
        row.storage_path, row.sha256, row.bytes = str(path), sha, len(content)
    if commit:
        await db.commit()
    return row.storage_path


async def fetch_pending(db: AsyncSession, bot: Any, *, limit: int = 5, max_age: timedelta = timedelta(days=2)) -> int:
    """Sweep: fetch up to `limit` recent files that have no bytes yet. Returns how many were stored."""
    since = datetime.now(timezone.utc) - max_age
    ids = list((await db.scalars(select(OpsFile.id).where(OpsFile.storage_path.is_(None), OpsFile.tg_file_id.is_not(None),
                                                          OpsFile.created_at >= since,
                                                          or_(OpsFile.bytes.is_(None), OpsFile.bytes <= MAX_BYTES))
                                 .order_by(OpsFile.created_at).limit(limit))).all())
    done = 0
    for fid in ids:
        if await fetch(db, bot, fid):
            done += 1
    return done


async def ops_brain_fetch_file(ctx: dict, file_row_id: str) -> Optional[str]:
    """arq task (ctx.defer('ops_brain_fetch_file', file_row_id=...)): download one file outside the webhook."""
    from app.core.database import async_session_maker
    from app.services.ops import config
    from app.services.ops.telegram.client import TelegramClient
    async with async_session_maker() as db:
        if not await config.is_enabled(db):
            return None
        bot = TelegramClient.from_env()
        try:
            return await fetch(db, bot, UUID(file_row_id))
        finally:
            await bot.aclose()
