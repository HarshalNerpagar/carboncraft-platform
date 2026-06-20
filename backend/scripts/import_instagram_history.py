"""
One-time importer for historical Instagram DMs into the dashboard.

For each active Instagram channel, pulls recent conversations via the Instagram
Conversations API and imports their messages as a brand-tagged conversation in the
inbox. Idempotent: messages are deduped by instagram_message_id, so it is safe to
re-run (it just fills in anything new).

Run inside the backend container:
    docker exec -it carboncraft_backend python scripts/import_instagram_history.py

Notes / limits:
- Instagram only exposes recent conversations + a bounded message history (not a
  full archive), and only threads the connected account participates in.
- Best-effort and additive — it never deletes or overwrites existing data.
"""

import asyncio
import logging
from datetime import datetime, timezone

import httpx
from sqlalchemy import select

from app.core.config import settings
from app.core.database import async_session_maker
from app.models import Channel, Conversation, ConversationChannel, ConversationStatus, Message, MessageType, SenderType
from app.services.profile_picture_service import fetch_instagram_profile_picture
from app.services.whatsapp_service import WhatsAppService

logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger("ig_import")

API_BASE = (settings.instagram_api_base or "https://graph.instagram.com/v21.0").rstrip("/")
MAX_CONVO_PAGES = 20          # safety cap on conversation pagination
MAX_MESSAGES_PER_CONVO = 1000  # safety cap per thread
THROTTLE_SECONDS = 0.6        # gap between API calls to respect IG rate limits


class RateLimited(Exception):
    """Raised when Instagram returns its app request-limit error (code 4)."""


def _parse_time(s: str) -> datetime:
    """Parse Instagram created_time like '2026-06-19T23:19:40+0000'."""
    try:
        return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S%z")
    except Exception:
        return datetime.now(timezone.utc)


async def _get(client: httpx.AsyncClient, url: str, params: dict) -> dict:
    await asyncio.sleep(THROTTLE_SECONDS)
    r = await client.get(url, params=params)
    if r.status_code >= 400:
        body = r.text[:200]
        if '"code":4' in body or "request limit" in body.lower():
            raise RateLimited()
        log.warning("  API %s -> %s %s", url.split("/")[-1], r.status_code, body)
        return {}
    return r.json()


async def import_channel(channel: Channel) -> None:
    ig_account_id = channel.phone_number_id
    token = channel.access_token or settings.instagram_access_token
    if not token:
        log.warning("Channel %s has no token — skipping", ig_account_id)
        return

    service = WhatsAppService()
    imported_msgs = 0
    imported_convos = 0

    async with httpx.AsyncClient(timeout=30.0) as client:
        # --- page through conversations ---
        url = f"{API_BASE}/me/conversations"
        params = {"platform": "instagram", "fields": "id,participants", "access_token": token}
        page = 0
        while url and page < MAX_CONVO_PAGES:
            data = await _get(client, url, params)
            convos = data.get("data", [])
            for convo in convos:
                cid = convo.get("id")
                participants = (convo.get("participants") or {}).get("data", [])
                # the participant that is NOT the business is the customer
                customer_p = next((p for p in participants if str(p.get("id")) != str(ig_account_id)), None)
                if not customer_p or not cid:
                    continue
                igsid = str(customer_p["id"])
                username = customer_p.get("username")

                # Fetch ALL messages for this conversation in ONE call (nested field
                # expansion) — far fewer API calls than per-message fetches, so we can
                # import the whole inbox without burning the rate limit. Paginate the
                # nested messages edge for long threads.
                messages = []
                m_url = f"{API_BASE}/{cid}"
                m_params = {
                    "fields": "messages.limit(50){id,created_time,from,to,message,is_unsupported}",
                    "access_token": token,
                }
                mpage = 0
                while m_url and len(messages) < MAX_MESSAGES_PER_CONVO and mpage < 30:
                    mdata = await _get(client, m_url, m_params)
                    block = (mdata.get("messages") or mdata) if mpage == 0 else mdata
                    page_msgs = block.get("data", [])
                    messages.extend(page_msgs)
                    m_url = (block.get("paging") or {}).get("next")
                    m_params = {}  # 'next' is a full URL
                    mpage += 1

                if not messages:
                    continue

                async with async_session_maker() as db:
                    customer, _ = await service.get_or_create_customer_by_instagram(db, igsid, username)
                    conversation = await service.get_or_create_conversation(
                        db=db, customer_id=customer.id, channel_account=channel
                    )

                    # Backfill the profile picture once (best-effort) so the dashboard
                    # shows real photos for historical Instagram customers too.
                    pic_set = False
                    if not customer.profile_picture_url:
                        pic_url = await fetch_instagram_profile_picture(channel, igsid)
                        if pic_url:
                            customer.profile_picture_url = pic_url
                            pic_set = True

                    conv_imported = 0
                    latest_customer_at = None
                    latest_overall_from_customer = None
                    latest_overall_at = None

                    # oldest first so created_at ordering reads naturally
                    for m in reversed(messages):
                        mid = m.get("id")
                        if not mid:
                            continue
                        # Existence probe only — tolerate any pre-existing duplicate
                        # rows for this mid (don't assume uniqueness; it isn't enforced).
                        exists = (
                            await db.execute(
                                select(Message.id).where(Message.instagram_message_id == mid).limit(1)
                            )
                        ).first()
                        if exists:
                            continue
                        text = m.get("message")
                        if not text:
                            text = "[unsupported message]" if m.get("is_unsupported") else "[media]"
                        from_id = str((m.get("from") or {}).get("id"))
                        is_from_business = from_id == str(ig_account_id)
                        created = _parse_time(m.get("created_time", ""))

                        msg = Message(
                            conversation_id=conversation.id,
                            content=text,
                            sender_type=SenderType.AGENT if is_from_business else SenderType.CUSTOMER,
                            message_type=MessageType.TEXT,
                            instagram_message_id=mid,
                            created_at=created,
                        )
                        db.add(msg)
                        conv_imported += 1
                        if latest_overall_at is None or created > latest_overall_at:
                            latest_overall_at = created
                            latest_overall_from_customer = not is_from_business
                        if not is_from_business and (latest_customer_at is None or created > latest_customer_at):
                            latest_customer_at = created

                    if conv_imported:
                        # reflect unreplied state so old threads surface for agents
                        if latest_customer_at:
                            conversation.last_customer_message_at = latest_customer_at
                        if latest_overall_from_customer:
                            conversation.status = ConversationStatus.WAITING
                            conversation.needs_attention = True
                        await db.commit()
                        imported_msgs += conv_imported
                        imported_convos += 1
                        log.info("  imported %s msgs for @%s", conv_imported, username or igsid)
                    elif pic_set:
                        # No new messages, but we filled in the profile picture.
                        await db.commit()

            url = (data.get("paging") or {}).get("next")
            params = {}
            page += 1

    log.info("Channel %s done: %s conversations, %s messages imported",
             channel.display_phone_number or ig_account_id, imported_convos, imported_msgs)


async def main() -> None:
    async with async_session_maker() as db:
        channels = (
            await db.execute(
                select(Channel).where(
                    Channel.channel_type == ConversationChannel.INSTAGRAM,
                    Channel.is_active.is_(True),
                )
            )
        ).scalars().all()

    if not channels:
        log.info("No active Instagram channels to import.")
        return
    log.info("Importing history for %s Instagram channel(s)...", len(channels))
    for ch in channels:
        try:
            await import_channel(ch)
        except RateLimited:
            log.warning(
                "Rate limited by Instagram on channel %s — stopping. "
                "Re-run this script later to resume (it's idempotent and skips what's already imported).",
                ch.phone_number_id,
            )


if __name__ == "__main__":
    asyncio.run(main())
