"""CarbonCraft tracked greeting and durable five-minute catalogue follow-up.

The rollout switch defaults off. Owner previews use the same send/task paths.
An ARQ job is reserved BEFORE sending the video so a process exit cannot leave
an accepted video with no follow-up job. Each card has an attempt claim: unknown
provider outcomes are never automatically resent.
"""

import asyncio
import json
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import structlog
from arq import Retry
from sqlalchemy import select

from app.core.database import async_session_maker
from app.integrations.whatsapp_client import whatsapp_client_for
from app.models import Brand, Channel, Conversation, Customer, Message, SenderType
from app.models.conversation import ConversationChannel, ConversationStatus
from app.queue.client import get_arq_pool
from app.services.catalogue import wa_welcome_for
from app.services.greeting_click_tracking import create_tracking_url, token_from_url, record_greeting_sent
from app.services.message_link_tracking import tracked_link
from app.utils.phone import to_wa_send_number

logger = structlog.get_logger(__name__)
ENABLED_KEY = "cc:greeting-sequence:enabled"
PREFIX = "cc:greeting-sequence:"
DELAY = 300
TTL = 7 * 86400
OWNER_PHONE = "918149804558"


async def sequence_enabled():
    try:
        async with asyncio.timeout(1):
            return await (await get_arq_pool()).get(ENABLED_KEY) == b"1"
    except Exception:
        return False


def window_open(conversation, now):
    last = conversation.last_customer_message_at
    return last is not None and 0 <= (now-last).total_seconds() < 86400


async def start_sequence(db, service, channel, customer, conversation, brand, *, preview=False):
    from app.services.welcome_service import _log_and_broadcast

    phone = to_wa_send_number(customer.phone or "")
    assert brand.slug == "carboncraft" and channel.brand_id == brand.id
    assert conversation.channel_id == channel.id and conversation.customer_id == customer.id
    assert channel.is_active and channel.channel_type == ConversationChannel.WHATSAPP
    assert window_open(conversation, datetime.now(timezone.utc))
    if preview:
        assert phone == OWNER_PHONE and channel.phone_number_id == "905436155992099"
    else:
        assert channel.greeting_enabled
    pool = await get_arq_pool()
    run_id = str(uuid4())
    # Normal greetings already have a row-locked cooldown; this also protects
    # duplicate invocations of the same greeting after queue retries.
    identity = run_id if preview else f"{conversation.id}:{conversation.last_greeted_at}"
    if not await pool.set(f"{PREFIX}claim:{identity}", run_id, nx=True, ex=TTL):
        return None
    cfg = wa_welcome_for("carboncraft")
    url = create_tracking_url(preview=preview, run_id=run_id)
    state = dict(run_id=run_id, conversation_id=str(conversation.id), channel_id=str(channel.id),
                 customer_id=str(customer.id), brand_id=str(brand.id), preview=preview,
                 created_at=datetime.now(timezone.utc).isoformat(), video_accepted_at=None,
                 video_wamid=None, tracking_url=url, status="reserved")
    key = PREFIX + run_id
    await pool.set(key, json.dumps(state), ex=TTL)
    job = await pool.enqueue_job("send_greeting_designs_task", run_id,
        _job_id=f"greeting-designs:{run_id}",
        _defer_until=datetime.now(timezone.utc)+timedelta(seconds=DELAY))
    if job is None:
        raise RuntimeError("Greeting follow-up reservation failed; video not sent")
    # No automatic resend after either transport ambiguity or a logging failure.
    response = await whatsapp_client_for(channel).send_cta_url_once(
        to=phone, body_text=cfg.hiw_body, button_text=cfg.hiw_button, url=url,
        header_image_url=cfg.hiw_image_url, footer_text=cfg.hiw_footer,
    )
    wamid = (response.get("messages") or [{}])[0].get("id")
    if not wamid:
        raise RuntimeError("Video greeting was not accepted by WhatsApp")
    state.update(video_accepted_at=datetime.now(timezone.utc).isoformat(),
                 video_wamid=wamid, status="waiting")
    await pool.set(key, json.dumps(state), ex=TTL)
    await _log_and_broadcast(db, service, conversation, customer,
        f"{cfg.hiw_body}\n\n[{cfg.hiw_button}] {url}\n[Greeting sequence: {run_id}]",
        wa_message_id=wamid)
    await record_greeting_sent(token_from_url(url), message_id=wamid)
    logger.info("Video greeting accepted; designs queued", run_id=run_id, preview=preview)
    return state


async def send_greeting_designs_task(ctx, run_id):
    from app.services.welcome_service import _log_and_broadcast
    from app.services.whatsapp_service import WhatsAppService

    UUID(run_id)
    pool = ctx["redis"]
    raw = await pool.get(PREFIX+run_id)
    if not raw:
        return
    state = json.loads(raw)
    if state.get("status") in ("complete", "cancelled"):
        return
    accepted = state.get("video_accepted_at")
    if not accepted:
        # No proven acceptance: never continue an incomplete video attempt.
        return
    age = (datetime.now(timezone.utc)-datetime.fromisoformat(accepted)).total_seconds()
    if age < DELAY:
        raise Retry(defer=DELAY-age+0.1)
    if age > 3600:
        return
    async with async_session_maker() as db:
        conv = await db.get(Conversation, UUID(state["conversation_id"]))
        channel = await db.get(Channel, UUID(state["channel_id"]))
        customer = await db.get(Customer, UUID(state["customer_id"]))
        brand = await db.get(Brand, UUID(state["brand_id"]))
        if not all((conv,channel,customer,brand)):
            return
        if (conv.channel_id != channel.id or conv.customer_id != customer.id or
            channel.brand_id != brand.id or brand.slug != "carboncraft" or
            not channel.is_active or channel.channel_type != ConversationChannel.WHATSAPP or
            not window_open(conv,datetime.now(timezone.utc))):
            return
        phone = to_wa_send_number(customer.phone or "")
        if state["preview"]:
            if phone != OWNER_PHONE or channel.phone_number_id != "905436155992099":
                return
        elif (not await sequence_enabled() or not channel.greeting_enabled or
              conv.status == ConversationStatus.CLOSED):
            return
        video = (await db.execute(select(Message).where(
            Message.whatsapp_message_id == state["video_wamid"]))).scalar_one_or_none()
        if video and video.delivery_status == "failed":
            return
        cfg = wa_welcome_for("carboncraft")
        cards = [("designs",cfg.cat_body,cfg.cat_button,cfg.cat_url,cfg.cat_image_url,cfg.cat_summary),
                 *[("amex",c.body,c.button,c.url,c.image_url,c.summary) for c in cfg.extra_cards]]
        # Avoid repeating catalogue links already sent by an agent/AI during the wait.
        existing = (await db.execute(select(Message).where(
            Message.conversation_id == conv.id, Message.sender_type != SenderType.CUSTOMER,
            Message.created_at >= datetime.fromisoformat(accepted),
        ))).scalars().all()
        for part,body,button,url,image,summary in cards:
            if any(m.delivery_status != "failed" and
                   (url in m.content or summary in m.content or
                    ((link := tracked_link(m)) is not None and link.kind == part)) for m in existing):
                continue
            claim = f"{PREFIX}{run_id}:{part}"
            if not await pool.set(claim,"attempting",nx=True,ex=TTL):
                continue
            tracked_url = create_tracking_url(preview=state["preview"], run_id=run_id, kind=part)
            response = await whatsapp_client_for(channel).send_cta_url_once(
                to=phone,body_text=body,button_text=button,url=tracked_url,header_image_url=image)
            wamid = (response.get("messages") or [{}])[0].get("id")
            if not wamid:
                raise RuntimeError("Design greeting missing provider acceptance")
            await pool.set(claim,wamid,ex=TTL)
            await _log_and_broadcast(db,WhatsAppService(),conv,customer,
                f"{body}\n\n[{button}] {tracked_url}\n[Greeting sequence: {run_id}; {part}]",
                wa_message_id=wamid)
            await record_greeting_sent(token_from_url(tracked_url), message_id=wamid)
        state["status"] = "complete"
        await pool.set(PREFIX+run_id,json.dumps(state),ex=TTL)
