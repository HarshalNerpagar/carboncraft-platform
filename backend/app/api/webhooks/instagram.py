"""
CarbonCraft AI System - Instagram Webhook Handler

Handles incoming Instagram Direct Messages via Meta's webhooks. Manual-only inbox:
messages are saved and broadcast to agents; no AI auto-reply. Mirrors the WhatsApp
handler and reuses the channel-agnostic services (conversation, save, broadcast,
lead scoring); only customer identity (IGSID) and the message-id field differ.

Every signed delivery is stored in instagram_webhook_inbox before the 200, so a
crash between ACK and processing cannot lose a comment's one-shot private-reply
right. Echoes (our account's own outgoing messages) are recorded too: an echo we
did not send ourselves is a person replying from the Instagram app.
"""

import json
import traceback
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

import structlog
from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request, status
from fastapi.responses import PlainTextResponse
from sqlalchemy import select

from app.core.config import settings
from app.core.pii_redactor import redact_pii
from app.core.security import verify_meta_webhook_signature
from app.core.database import async_session_maker
from app.models import SenderType, MessageType, Brand
from app.models.conversation import Conversation, ConversationStatus
from app.services import instagram_webhook_inbox as inbox
from app.models.message import Message
from app.integrations.instagram_client import instagram_client_for
from app.services.profile_picture_service import fetch_instagram_profile_picture
from app.services.whatsapp_service import WhatsAppService
from app.services.ad_attribution_service import capture_attribution
from app.services.lead_scoring_service import LeadScoringService
from app.services.welcome_service import (
    should_send_first_touch,
    send_first_touch,
    maybe_schedule_wa_redirect,
)
from app.websocket.manager import connection_manager
from app.websocket.events import NewMessageEvent, ConversationListUpdateEvent

logger = structlog.get_logger(__name__)

# Where downloaded inbound media is stored (served at /uploads, same as WhatsApp).
UPLOADS_DIR = Path(__file__).parent.parent.parent.parent / "uploads"
UPLOADS_DIR.mkdir(exist_ok=True)

# Instagram attachment type -> our MessageType + stored file extension.
_IG_MEDIA = {
    "image": (MessageType.IMAGE, ".jpg"),
    "video": (MessageType.VIDEO, ".mp4"),
    "audio": (MessageType.AUDIO, ".mp4"),
}


async def _store_inbound_attachment(channel, attachment: dict) -> tuple:
    """
    Download an inbound IG attachment to local uploads. Returns (media_url,
    message_type, content_label). Falls back to the raw CDN URL if download fails.
    """
    att_type = attachment.get("type") or "file"
    url = attachment.get("url")
    msg_type, ext = _IG_MEDIA.get(att_type, (MessageType.DOCUMENT, ".bin"))
    label = f"[{att_type}]"
    try:
        data = await instagram_client_for(channel).download_media(url)
        if data:
            fname = f"{uuid4().hex}{ext}"
            with open(UPLOADS_DIR / fname, "wb") as f:
                f.write(data)
            return f"local:{fname}", msg_type, label
    except Exception as e:
        logger.warning("Failed to store IG attachment, using raw URL", error=str(e))
    # Fallback: keep the (possibly time-limited) CDN URL so it's at least viewable.
    return url, msg_type, label

router = APIRouter(prefix="/instagram", tags=["Instagram Webhook"])


def _verify_token() -> str:
    """Instagram verify token, falling back to the shared WhatsApp one if unset."""
    return settings.instagram_verify_token or settings.whatsapp_verify_token


def _app_secret() -> str:
    """Instagram app secret (Chat_Bot-IG is a separate Meta app), fallback to WhatsApp's."""
    return settings.instagram_app_secret or settings.whatsapp_app_secret


@router.get("", response_class=PlainTextResponse)
async def verify_webhook(
    hub_mode: str = Query(alias="hub.mode"),
    hub_challenge: str = Query(alias="hub.challenge"),
    hub_verify_token: str = Query(alias="hub.verify_token"),
) -> str:
    """Instagram webhook verification endpoint."""
    if hub_mode != "subscribe" or hub_verify_token != _verify_token():
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Verification failed")
    logger.info("=== INSTAGRAM WEBHOOK VERIFIED ===")
    return hub_challenge


@router.post("", status_code=status.HTTP_200_OK)
async def receive_webhook(request: Request, background_tasks: BackgroundTasks) -> dict:
    """Receive incoming Instagram messages (same Meta app → shared app secret)."""
    logger.info("=== INSTAGRAM WEBHOOK POST RECEIVED ===")

    raw_body = await request.body()
    signature = request.headers.get("X-Hub-Signature-256", "")
    if not verify_meta_webhook_signature(raw_body, signature, _app_secret()):
        logger.warning("Instagram webhook signature verification failed — rejecting")
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid webhook signature")

    try:
        body = json.loads(raw_body)
        logger.info("IG webhook body parsed", body=json.dumps(redact_pii(body), indent=2)[:500])
    except Exception as e:
        logger.error("Failed to parse IG webhook body", error=str(e))
        return {"status": "error", "message": "Invalid JSON"}

    messages, echoes, comments = extract_events(body)
    if not (messages or echoes or comments):
        return {"status": "ok"}  # reads, reactions: nothing worth keeping

    # Echoes settle first, so a dashboard send that is still saving its message id
    # is not mistaken for a reply typed in the Instagram app. They are stored as
    # their own delayed receipt, which the recovery cron wakes once settled.
    rest, echo_part = split_echoes(body)
    try:
        if echo_part is not None:
            await inbox.receive(echo_part, delay_seconds=ECHO_SETTLE_SECONDS)
        receipt_id = await inbox.receive(rest) if (messages or comments) else None
    except Exception as exc:
        logger.error("Instagram webhook persistence unavailable", error_type=type(exc).__name__)
        raise HTTPException(status_code=503, detail="Webhook storage unavailable")
    if receipt_id is None:
        return {"status": "ok"}

    queued = False
    if settings.webhook_queue_enabled:
        try:
            from app.queue.client import enqueue
            queued = await enqueue("process_instagram_receipt_task", receipt_id) is not None
            if queued:
                logger.info("=== IG WEBHOOK ENQUEUED ===", receipt_id=receipt_id)
        except Exception as exc:
            logger.error("IG webhook enqueue failed; using durable fallback",
                         receipt_id=receipt_id, error_type=type(exc).__name__)
    if not queued:
        from app.queue.tasks import process_instagram_receipt_task
        background_tasks.add_task(process_instagram_receipt_task, {}, receipt_id)
    return {"status": "ok"}


# How long an echo-only delivery waits before it is compared with our own sends.
ECHO_SETTLE_SECONDS = 45


class InstagramEventsFailed(Exception):
    """Some events in a stored delivery failed; the receipt is retried (idempotent)."""


def _attachments(msg: dict) -> list:
    # Inbound attachments: [{type: image|video|audio|ig_reel|ig_post|..., payload: {url}}]
    return [
        {"type": a.get("type"), "url": (a.get("payload") or {}).get("url")}
        for a in (msg.get("attachments") or [])
        if (a.get("payload") or {}).get("url")
    ]


def _is_echo(m: dict) -> bool:
    return bool((m.get("message") or {}).get("is_echo"))


def split_echoes(body: dict) -> tuple:
    """Return (body without echoes, echo-only body or None), preserving entry ids."""
    rest_entries, echo_entries = [], []
    for entry in body.get("entry", []):
        messaging = entry.get("messaging") or []
        echoes = [m for m in messaging if _is_echo(m)]
        rest_entries.append({**entry, "messaging": [m for m in messaging if not _is_echo(m)]}
                            if "messaging" in entry else entry)
        if echoes:
            echo_entries.append({"id": entry.get("id"), "time": entry.get("time"), "messaging": echoes})
    rest = {**body, "entry": rest_entries}
    return rest, ({"object": body.get("object"), "entry": echo_entries} if echo_entries else None)


def extract_events(body: dict) -> tuple:
    """
    Split a delivery into (messages, echoes, comments).

    Messages pair each customer message (or button tap) with the IG account it
    arrived on. Echoes are our account's own outgoing messages: from the API
    (already recorded under their mid) or typed by a person in the Instagram app.
    Reads and reactions are ignored.
    """
    messages, echoes, comments = [], [], []
    for entry in body.get("entry", []):
        for m in entry.get("messaging", []):
            sender = (m.get("sender") or {}).get("id")
            recipient = (m.get("recipient") or {}).get("id")
            msg = m.get("message")
            postback = m.get("postback")
            if msg and msg.get("is_echo"):
                if sender and recipient and msg.get("mid"):
                    # Echo: sender is our account, recipient is the customer.
                    echoes.append({
                        "ig_account_id": sender,
                        "igsid": recipient,
                        "mid": msg.get("mid"),
                        "text": msg.get("text"),
                        "attachment_types": [a.get("type") for a in (msg.get("attachments") or [])],
                    })
                continue
            if msg:
                text, mid, attachments = msg.get("text"), msg.get("mid"), _attachments(msg)
            elif postback:
                # A button tap: keep the label the customer saw as the message text.
                text, mid, attachments = postback.get("title") or postback.get("payload"), postback.get("mid"), []
            else:
                continue
            # Click-to-Direct ads: Meta hangs the same referral object off the
            # messaging event (and, on the very first message, off the message
            # itself). Carried through so ad attribution survives the queue hop;
            # absent on organic DMs, where the [ad:<slug>] prefill is the fallback.
            referral = m.get("referral") or (msg or {}).get("referral")
            if sender and recipient and mid:
                messages.append({
                    "igsid": sender,
                    "ig_account_id": recipient,
                    "mid": mid,
                    "text": text,
                    "attachments": attachments,
                    "referral": referral,
                })

        # Comment events (entry[].changes[] with field == "comments") — Comment Sentinel.
        ig_account_id = entry.get("id")
        for change in entry.get("changes", []):
            if change.get("field") != "comments":
                continue
            value = change.get("value") or {}
            if not value.get("id"):
                continue
            frm = value.get("from") or {}
            comments.append({
                "ig_account_id": ig_account_id,
                "comment_id": value.get("id"),
                "media_id": (value.get("media") or {}).get("id"),
                "text": value.get("text") or "",
                "from_id": frm.get("id"),
                "from_username": frm.get("username"),
                "parent_id": value.get("parent_id"),
            })
    return messages, echoes, comments


async def process_instagram_body(body: dict) -> None:
    """Process one stored delivery. Raises if any event failed, so it is retried."""
    messages, echoes, comments = extract_events(body)
    failed = 0
    if messages:
        failed += await process_incoming_instagram_messages(events=messages)
    if comments:
        failed += await process_incoming_instagram_comments(events=comments)
    if echoes:
        failed += await process_instagram_echoes(events=echoes)
    if failed:
        raise InstagramEventsFailed(f"{failed} event(s) failed")


async def process_incoming_instagram_messages(events: list) -> int:
    """Persist incoming Instagram messages and broadcast. Returns the failure count."""
    logger.info("=== STARTING IG MESSAGE PROCESSING ===", count=len(events))
    service = WhatsAppService()
    failed = 0

    for ev in events:
        try:
            igsid = ev["igsid"]
            ig_account_id = ev["ig_account_id"]
            mid = ev["mid"]
            content = ev.get("text")
            attachments = ev.get("attachments") or []
            media_url = None
            msg_type = MessageType.TEXT

            async with async_session_maker() as db:
                # Resolve the connected Instagram account (fail-closed on unknown).
                channel = await service.get_channel_by_phone_number_id(db, ig_account_id)
                if channel is None or channel.channel_type.value != "instagram":
                    logger.error(
                        "Inbound IG message for UNKNOWN/invalid account — dropping (fail-closed). "
                        "Seed an active instagram channel row to enable this account.",
                        ig_account_id=ig_account_id,
                        mid=mid,
                    )
                    continue

                # Brand owning this channel (for first-touch routing).
                brand = (
                    await db.execute(select(Brand).where(Brand.id == channel.brand_id))
                ).scalar_one_or_none()

                # Dedup by Instagram message id (existence probe — tolerate any
                # pre-existing duplicate rows; uniqueness isn't DB-enforced).
                existing = (
                    await db.execute(
                        select(Message.id).where(Message.instagram_message_id == mid).limit(1)
                    )
                ).first()
                if existing is not None:
                    logger.info("Duplicate IG message, skipping", mid=mid)
                    continue

                # Inbound media: download the first attachment to local uploads so
                # the photo/video/audio the customer sent is viewable in the dashboard.
                if attachments:
                    media_url, msg_type, label = await _store_inbound_attachment(channel, attachments[0])
                    if not content:
                        content = label
                if not content:
                    content = "[message]"

                # Look up the sender's Instagram username (best-effort) so the inbox
                # shows @handle instead of "Instagram user".
                profile = await instagram_client_for(channel).get_user_profile(igsid)
                username = profile.get("username") if profile else None

                # Customer (by IGSID) + brand-tagged conversation.
                customer, _ = await service.get_or_create_customer_by_instagram(db, igsid, username)

                # Cache the profile picture once (reusing the profile we just fetched),
                # so the dashboard shows their real photo. Best-effort, missing-only.
                if profile and not customer.profile_picture_url:
                    pic_url = await fetch_instagram_profile_picture(channel, igsid, profile=profile)
                    if pic_url:
                        customer.profile_picture_url = pic_url
                conversation = await service.get_or_create_conversation(
                    db=db, customer_id=customer.id, channel_account=channel
                )

                # Manual-only inbox: every inbound message needs agent attention.
                conv_locked = (
                    await db.execute(
                        select(Conversation).where(Conversation.id == conversation.id).with_for_update()
                    )
                ).scalar_one_or_none()
                if conv_locked is None:
                    continue
                now = datetime.now(timezone.utc)
                conv_locked.last_customer_message_at = now
                if conv_locked.status not in [ConversationStatus.ACTIVE, ConversationStatus.ESCALATED]:
                    conv_locked.status = ConversationStatus.WAITING
                conv_locked.needs_attention = True

                # Decide first-touch within the lock; deliver after commit.
                greet_ctx = None
                if should_send_first_touch(channel, brand, conv_locked, now):
                    conv_locked.last_greeted_at = now
                    greet_ctx = (conversation.id, channel.id, customer.id)
                # Capture brand/channel primitives now (channel/brand objects must NOT be
                # touched post-commit) for the independent WhatsApp-redirect scheduling.
                sched_channel_type = channel.channel_type.value
                sched_brand_slug = brand.slug if brand is not None else None
                # Same reason: the brand owning this account, for ad attribution.
                attribution_brand_id = channel.brand_id

                incoming_msg = await service.save_message(
                    db=db,
                    conversation_id=conversation.id,
                    content=content,
                    sender_type=SenderType.CUSTOMER,
                    message_type=msg_type,
                    instagram_message_id=mid,
                    media_url=media_url,
                )

                # Ad attribution: click-to-Direct referral if Meta sent one, else
                # the [ad:<slug>] prefill in the text. Same session as the message
                # so the touch and the message land in one commit.
                #
                # This is the ONE place a broad `except Exception` is correct.
                # Message ingestion is the customer-facing path: losing a
                # customer's DM because a marketing field would not parse is a far
                # worse bug than losing one attribution row — and the raw payload
                # stays recoverable from Meta. The rollback clears the failed
                # statement so the commit below still runs (the message row itself
                # is already persisted by save_message).
                try:
                    await capture_attribution(
                        db,
                        conversation=conversation,
                        customer=customer,
                        message=incoming_msg,
                        brand_id=attribution_brand_id,
                        channel=sched_channel_type,
                        wamid=mid,
                        referral=ev.get("referral"),
                        content=content,
                        received_at=incoming_msg.created_at,
                    )
                except Exception as e:
                    await db.rollback()
                    logger.error("Ad attribution capture failed (IG)", wamid=mid, error=str(e))

                await db.commit()
                logger.info("IG message saved", message_id=str(incoming_msg.id), conversation_id=str(conversation.id))

                # Broadcast to the dashboard (same events as WhatsApp).
                try:
                    sender_name = customer.instagram_username or customer.name or "Instagram user"
                    ws_event = NewMessageEvent.create(
                        message_id=str(incoming_msg.id),
                        conversation_id=str(conversation.id),
                        customer_id=str(customer.id),
                        content=content,
                        message_type=msg_type.value,
                        direction="inbound",
                        sender_name=sender_name,
                        media_url=media_url,
                        created_at=incoming_msg.created_at.isoformat() if incoming_msg.created_at else None,
                        is_ai_generated=False,
                    )
                    ws_list_event = ConversationListUpdateEvent.create(
                        conversation_id=str(conversation.id),
                        last_message_preview=content or "[media]",
                        last_message_at=incoming_msg.created_at.isoformat()
                        if incoming_msg.created_at
                        else datetime.now(timezone.utc).isoformat(),
                        direction="inbound",
                        sender_name=sender_name,
                        is_ai_generated=False,
                    )
                    await connection_manager.broadcast_new_message(
                        conversation_id=conversation.id,
                        full_event=ws_event,
                        list_event=ws_list_event,
                        assigned_agent_id=conversation.assigned_to_id,
                    )
                except Exception as e:
                    logger.warning("Failed to broadcast IG message", error=str(e))

                # Lead scoring (channel-agnostic).
                try:
                    score_events = await LeadScoringService(db).process_message(
                        customer=customer, message=incoming_msg, conversation=conversation
                    )
                    if score_events:
                        logger.info("Lead score updated (IG)", customer_id=str(customer.id))
                except Exception as e:
                    logger.error("Lead scoring failed (IG)", error=str(e))

                # IG Lead Bridge: decide (and, outside shadow mode, queue) the reply.
                # Never allowed to break ingestion: the message is already stored.
                try:
                    from app.services import ig_bridge
                    await ig_bridge.plan_dm_isolated(channel.id, conversation.id, customer.id, incoming_msg.id,
                                                     attachment=attachments[0]["type"] if attachments else None)
                except Exception as e:
                    logger.error("IG bridge DM planning failed", mid=mid, error_type=type(e).__name__, error=str(e)[:200])

                # First-touch auto-response (best-effort) — catalogue welcome for
                # MetalExpress IG, else the per-channel text greeting. Never a human reply.
                if greet_ctx is not None:
                    await send_first_touch(*greet_ctx)

                # Schedule the delayed Instagram->WhatsApp redirect (both brands; runs
                # ~5 min later via the arq queue, independent of the greeting).
                await maybe_schedule_wa_redirect(conversation.id, sched_channel_type, sched_brand_slug)

        except Exception as e:
            failed += 1
            logger.error(
                "=== FAILED TO PROCESS IG MESSAGE ===",
                mid=ev.get("mid"),
                error=str(e),
                traceback=traceback.format_exc(),
            )
    return failed


async def process_incoming_instagram_comments(events: list) -> int:
    """
    Moderate incoming Instagram comments in real time (Comment Sentinel).

    The `comments` webhook fires within seconds of a new comment; we run the same
    ingest+moderate path as the periodic sweeper (dedup, store, fast-lane rules,
    auto-delete brand @-tags / spam / abuse). Nuanced cases are KEPT until the LLM
    stage adjudicates them. Idempotent on ig_comment_id, so a webhook + a sweep
    touching the same comment is safe.
    """
    from app.services.comment_moderation_service import CommentModerationService

    logger.info("=== STARTING IG COMMENT PROCESSING ===", count=len(events))
    service = WhatsAppService()
    failed = 0

    for ev in events:
        try:
            ig_account_id = ev.get("ig_account_id")
            # Skip the account's own comments (e.g. our own replies echoed back).
            if ev.get("from_id") and ev.get("from_id") == ig_account_id:
                continue
            async with async_session_maker() as db:
                channel = await service.get_channel_by_phone_number_id(db, ig_account_id)
                if channel is None or channel.channel_type.value != "instagram":
                    logger.error(
                        "Inbound IG comment for UNKNOWN/invalid account — dropping (fail-closed).",
                        ig_account_id=ig_account_id,
                        comment_id=ev.get("comment_id"),
                    )
                    continue
                comment = await CommentModerationService(db).ingest_and_moderate(
                    channel,
                    ig_comment_id=ev.get("comment_id"),
                    ig_media_id=ev.get("media_id") or "",
                    text=ev.get("text") or "",
                    author_ig_id=ev.get("from_id"),
                    author_username=ev.get("from_username"),
                    parent_ig_comment_id=ev.get("parent_id"),
                    is_reply=bool(ev.get("parent_id")),
                )
                try:
                    from app.services import ig_bridge
                    if comment is not None:
                        await ig_bridge.plan_comment_isolated(channel.id, comment.ig_comment_id)
                except Exception as e:
                    logger.error("IG bridge comment planning failed", comment_id=ev.get("comment_id"),
                                 error_type=type(e).__name__, error=str(e)[:200])
        except Exception as e:
            failed += 1
            logger.error(
                "=== FAILED TO PROCESS IG COMMENT ===",
                comment_id=ev.get("comment_id"),
                error=str(e),
                traceback=traceback.format_exc(),
            )
    return failed


async def process_instagram_echoes(events: list) -> int:
    """
    Record echoes that we did not send: a person replying from the Instagram app.

    An echo whose mid is already stored is our own API send (dashboard reply or
    automation) and is skipped. Anything else is saved as a human reply with no
    dashboard agent, and the conversation is marked as handled, exactly as a
    dashboard reply would. Returns the failure count.
    """
    service = WhatsAppService()
    failed = 0
    for ev in events:
        try:
            async with async_session_maker() as db:
                channel = await service.get_channel_by_phone_number_id(db, ev["ig_account_id"])
                if channel is None or channel.channel_type.value != "instagram":
                    continue
                known = (
                    await db.execute(
                        select(Message.id).where(Message.instagram_message_id == ev["mid"]).limit(1)
                    )
                ).first()
                if known is not None:
                    continue
                from app.services import ig_bridge
                if await ig_bridge.is_own_echo(db, ev["mid"], ev.get("igsid")):
                    continue

                types = [t for t in (ev.get("attachment_types") or []) if t]
                content = ev.get("text") or (f"[{types[0]}]" if types else "[message]")
                customer, _ = await service.get_or_create_customer_by_instagram(db, ev["igsid"])
                conversation = await service.get_or_create_conversation(
                    db=db, customer_id=customer.id, channel_account=channel
                )
                if ig_bridge.is_automation_echo(ev.get("text"), types):
                    # A Meta Business Suite automation, not a person: keep it in the
                    # thread, but it neither answers the customer nor silences the bridge.
                    await service.save_message(db=db, conversation_id=conversation.id, content=content,
                                               sender_type=SenderType.AI, message_type=MessageType.TEXT,
                                               instagram_message_id=ev["mid"], commit=False)
                    await db.commit()
                    logger.info("IG automation message recorded", conversation_id=str(conversation.id))
                    continue
                conv_locked = (
                    await db.execute(
                        select(Conversation).where(Conversation.id == conversation.id).with_for_update()
                    )
                ).scalar_one_or_none()
                if conv_locked is None:
                    continue
                now = datetime.now(timezone.utc)
                conv_locked.last_agent_reply_at = now
                if conv_locked.first_agent_response_at is None:
                    conv_locked.first_agent_response_at = now
                conv_locked.status = ConversationStatus.ACTIVE
                conv_locked.needs_attention = False
                reply = await service.save_message(
                    db=db,
                    conversation_id=conversation.id,
                    content=content,
                    sender_type=SenderType.AGENT,
                    message_type=MessageType.TEXT,
                    instagram_message_id=ev["mid"],
                    commit=False,
                )
                await db.commit()
                logger.info("IG app reply recorded", conversation_id=str(conversation.id))
                from app.services import ig_bridge
                await ig_bridge.on_human_reply(db, conversation.id)

                try:
                    created = reply.created_at.isoformat() if reply.created_at else now.isoformat()
                    await connection_manager.broadcast_new_message(
                        conversation_id=conversation.id,
                        full_event=NewMessageEvent.create(
                            message_id=str(reply.id),
                            conversation_id=str(conversation.id),
                            customer_id=str(customer.id),
                            content=content,
                            message_type=MessageType.TEXT.value,
                            direction="outbound",
                            sender_name=IG_APP_SENDER,
                            created_at=created,
                            is_ai_generated=False,
                        ),
                        list_event=ConversationListUpdateEvent.create(
                            conversation_id=str(conversation.id),
                            last_message_preview=content[:80],
                            last_message_at=created,
                            direction="outbound",
                            sender_name=IG_APP_SENDER,
                            is_ai_generated=False,
                        ),
                        assigned_agent_id=conversation.assigned_to_id,
                    )
                except Exception as e:
                    logger.warning("Failed to broadcast IG app reply", error=str(e))
        except Exception as e:
            failed += 1
            logger.error("=== FAILED TO RECORD IG ECHO ===", mid=ev.get("mid"), error_type=type(e).__name__)
    return failed


# How a reply typed in the Instagram app shows up as the sender in the inbox.
IG_APP_SENDER = "Instagram app"
