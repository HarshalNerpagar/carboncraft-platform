"""
Importer for historical Instagram DMs into the dashboard.

Optimised to backfill the COMPLETE message history using as few Instagram API
calls as possible (the messaging API rate limit is small):

  Phase 1 — Discovery + inline messages: page the Conversations API requesting
            each thread's recent messages INLINE via nested field expansion. One
            page returns ~25 threads *with* up to 50 of their messages each, so
            the common case (short DM threads) is fully imported with zero
            per-thread calls. Every IGSID also gets a customer + conversation row
            immediately, so all contacts appear on the dashboard at once. A
            thread whose messages fit inline is marked ``ig_history_complete``.

  Phase 2 — Deep pagination: only threads with MORE messages than fit inline
            need follow-up calls; continue paging just those to the end.

  Phase 3 — Profile pictures: best-effort, for customers still missing one.

Re-runs are cheap and idempotent: finished threads are skipped, messages are
deduped, and new messages on finished threads arrive live via the webhook.

Rate limiting: requests are spaced out and backed off/retried on Instagram's
request-limit error; stopping is safe (work so far is committed, next run
resumes).

Exit code: 0 when everything is fully backfilled, 75 (EX_TEMPFAIL) when more
work remains, so a scheduler knows to run again.

Run inside the backend container:
    docker exec -e PYTHONPATH=/app -w /app carboncraft_backend \
        python scripts/import_instagram_history.py
"""

import asyncio
import logging
import sys
from datetime import datetime, timezone

import httpx
from sqlalchemy import func, select

from app.core.config import settings
from app.core.database import async_session_maker
from app.models import (
    Channel,
    Conversation,
    ConversationChannel,
    ConversationStatus,
    Customer,
    Message,
    MessageType,
    SenderType,
)
from app.services.profile_picture_service import fetch_instagram_profile_picture
from app.services.whatsapp_service import WhatsAppService

logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger("ig_import")

API_BASE = (settings.instagram_api_base or "https://graph.instagram.com/v21.0").rstrip("/")
CONVO_PAGE_SIZE = 25           # threads per conversations-list page
MSG_INLINE_LIMIT = 50         # messages fetched inline per thread
MAX_CONVO_PAGES = 80           # safety cap on conversation-list pagination
MAX_DEEP_PAGES = 60           # safety cap on per-thread deep pagination
MSG_FIELDS = "{id,created_time,from,to,message,is_unsupported}"
THROTTLE_SECONDS = 0.6        # gap between API calls to spread out request bursts
RATE_LIMIT_BACKOFF = [30, 60, 120]  # seconds to wait on rate-limit before retrying
PIC_FAIL_STREAK_STOP = 6      # stop fetching pictures after this many failures in a row


class RateLimited(Exception):
    """Raised when Instagram's app request-limit (code 4) persists through backoff."""


def _parse_time(s: str) -> datetime:
    """Parse Instagram created_time like '2026-06-19T23:19:40+0000'."""
    try:
        return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S%z")
    except Exception:
        return datetime.now(timezone.utc)


async def _get(client: httpx.AsyncClient, url: str, params: dict) -> dict:
    """GET with throttling + rate-limit backoff. Raises RateLimited if it persists."""
    for attempt in range(len(RATE_LIMIT_BACKOFF) + 1):
        await asyncio.sleep(THROTTLE_SECONDS)
        r = await client.get(url, params=params)
        if r.status_code < 400:
            return r.json()
        body = r.text[:200]
        if '"code":4' in body or "request limit" in body.lower():
            if attempt < len(RATE_LIMIT_BACKOFF):
                wait = RATE_LIMIT_BACKOFF[attempt]
                log.warning("  rate limited — backing off %ss (retry %s/%s)",
                            wait, attempt + 1, len(RATE_LIMIT_BACKOFF))
                await asyncio.sleep(wait)
                continue
            raise RateLimited()
        log.warning("  API %s -> %s %s", url.split("/")[-1], r.status_code, body)
        return {}
    return {}


async def _insert_messages(db, conv_id, ig_account_id: str, page_msgs: list) -> int:
    """Insert any new messages from a page (deduped). Returns new-row count."""
    mids = [m.get("id") for m in page_msgs if m.get("id")]
    if not mids:
        return 0
    existing = set((await db.execute(
        select(Message.instagram_message_id).where(Message.instagram_message_id.in_(mids))
    )).scalars().all())
    new_count = 0
    for m in page_msgs:
        mid = m.get("id")
        if not mid or mid in existing:
            continue
        text = m.get("message")
        if not text:
            text = "[unsupported message]" if m.get("is_unsupported") else "[media]"
        from_id = str((m.get("from") or {}).get("id"))
        is_from_business = from_id == str(ig_account_id)
        db.add(Message(
            conversation_id=conv_id,
            content=text,
            sender_type=SenderType.AGENT if is_from_business else SenderType.CUSTOMER,
            message_type=MessageType.TEXT,
            instagram_message_id=mid,
            created_at=_parse_time(m.get("created_time", "")),
        ))
        new_count += 1
    return new_count


def _newest_meta(page_msgs: list, ig_account_id: str):
    """From a newest-first page, return (last_customer_at, newest_is_from_customer)."""
    last_customer_at = None
    newest_at = None
    newest_from_customer = None
    for m in page_msgs:
        created = _parse_time(m.get("created_time", ""))
        is_from_business = str((m.get("from") or {}).get("id")) == str(ig_account_id)
        if newest_at is None or created > newest_at:
            newest_at = created
            newest_from_customer = not is_from_business
        if not is_from_business and (last_customer_at is None or created > last_customer_at):
            last_customer_at = created
    return last_customer_at, newest_from_customer


async def import_channel(channel: Channel) -> None:
    ig_account_id = channel.phone_number_id
    token = channel.access_token or settings.instagram_access_token
    if not token:
        log.warning("Channel %s has no token — skipping", ig_account_id)
        return

    service = WhatsAppService()
    deep_threads = []   # threads with more messages than fit inline: {conv_id, next, label}
    pic_needed = []     # igsids still missing a profile picture
    convo_count = 0
    new_msgs = 0

    async with httpx.AsyncClient(timeout=40.0) as client:
        # --- Phase 1: discovery + inline messages ---
        url = f"{API_BASE}/me/conversations"
        params = {
            "platform": "instagram",
            "fields": f"id,participants,messages.limit({MSG_INLINE_LIMIT}){MSG_FIELDS}",
            "limit": str(CONVO_PAGE_SIZE),
            "access_token": token,
        }
        page = 0
        while url and page < MAX_CONVO_PAGES:
            data = await _get(client, url, params)
            for convo in data.get("data", []):
                cid = convo.get("id")
                participants = (convo.get("participants") or {}).get("data", [])
                customer_p = next(
                    (p for p in participants if str(p.get("id")) != str(ig_account_id)), None
                )
                if not customer_p or not cid:
                    continue
                igsid = str(customer_p["id"])
                username = customer_p.get("username")
                msgs_block = convo.get("messages") or {}
                page_msgs = msgs_block.get("data", [])
                next_url = (msgs_block.get("paging") or {}).get("next")
                # A full inline page means there *may* be more; a short page is
                # definitively the end (Instagram returns a `next` cursor even for
                # short threads, so we can't rely on its absence alone).
                has_more = len(page_msgs) >= MSG_INLINE_LIMIT and bool(next_url)

                async with async_session_maker() as db:
                    customer, _ = await service.get_or_create_customer_by_instagram(db, igsid, username)
                    conversation = await service.get_or_create_conversation(
                        db=db, customer_id=customer.id, channel_account=channel
                    )
                    already_complete = conversation.ig_history_complete

                    n = await _insert_messages(db, conversation.id, ig_account_id, page_msgs)
                    new_msgs += n

                    if page_msgs:
                        last_cust_at, newest_from_cust = _newest_meta(page_msgs, ig_account_id)
                        if last_cust_at:
                            conversation.last_customer_message_at = last_cust_at
                        if newest_from_cust:
                            conversation.status = ConversationStatus.WAITING
                            conversation.needs_attention = True

                    # Mark complete when all messages fit inline; otherwise queue deep paging.
                    if not already_complete and not has_more:
                        conversation.ig_history_complete = True
                    await db.commit()

                    if has_more and not already_complete:
                        deep_threads.append({
                            "conv_id": conversation.id,
                            "next": next_url,
                            "label": username or igsid,
                        })
                    if not customer.profile_picture_url:
                        pic_needed.append(igsid)
                convo_count += 1

            url = (data.get("paging") or {}).get("next")
            params = {}
            page += 1

        log.info("Discovery: %s threads, %s new messages inline, %s thread(s) need deep paging",
                 convo_count, new_msgs, len(deep_threads))

        # --- Phase 2: deep pagination for long threads only ---
        for t in deep_threads:
            d_url = t["next"]
            dpage = 0
            deep_new = 0
            reached_end = False
            async with async_session_maker() as db:
                while d_url and dpage < MAX_DEEP_PAGES:
                    block = await _get(client, d_url, {})
                    page_msgs = block.get("data", [])
                    if not page_msgs:
                        reached_end = True
                        break
                    deep_new += await _insert_messages(db, t["conv_id"], ig_account_id, page_msgs)
                    d_url = (block.get("paging") or {}).get("next")
                    if not d_url:
                        reached_end = True
                        break
                    dpage += 1
                if deep_new:
                    await db.commit()
                if reached_end:
                    conv = await db.get(Conversation, t["conv_id"])
                    if conv:
                        conv.ig_history_complete = True
                        await db.commit()
            if deep_new:
                new_msgs += deep_new
                log.info("  deep-imported %s msgs for @%s", deep_new, t["label"])

        log.info("Messages done: %s new this run", new_msgs)

        # --- Phase 3: profile pictures (best-effort, missing only) ---
        if pic_needed:
            log.info("Pictures: %s customer(s) missing a photo", len(pic_needed))
            fetched = 0
            fail_streak = 0
            for igsid in pic_needed:
                pic = await fetch_instagram_profile_picture(channel, igsid)
                if pic:
                    async with async_session_maker() as db:
                        cust = (await db.execute(
                            select(Customer).where(Customer.instagram_id == igsid)
                        )).scalar_one_or_none()
                        if cust and not cust.profile_picture_url:
                            cust.profile_picture_url = pic
                            await db.commit()
                    fetched += 1
                    fail_streak = 0
                else:
                    fail_streak += 1
                    if fail_streak >= PIC_FAIL_STREAK_STOP:
                        log.warning("Pictures: %s failures in a row — likely rate limited, stopping", fail_streak)
                        break
                await asyncio.sleep(THROTTLE_SECONDS)
            log.info("Pictures done: %s fetched", fetched)


async def _remaining_work() -> tuple:
    """Return (incomplete_threads, customers_without_pic) for IG."""
    async with async_session_maker() as db:
        incomplete = (await db.execute(
            select(func.count()).select_from(Conversation).where(
                Conversation.channel == ConversationChannel.INSTAGRAM,
                Conversation.ig_history_complete.is_(False),
            )
        )).scalar() or 0
        no_pic = (await db.execute(
            select(func.count()).select_from(Customer).where(
                Customer.instagram_id.isnot(None),
                Customer.profile_picture_url.is_(None),
            )
        )).scalar() or 0
    return incomplete, no_pic


async def main() -> int:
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
        return 0

    log.info("Importing history for %s Instagram channel(s)...", len(channels))
    rate_limited = False
    for ch in channels:
        try:
            await import_channel(ch)
        except RateLimited:
            rate_limited = True
            log.warning(
                "Rate limited by Instagram on channel %s — stopping. "
                "Re-run later to resume (idempotent; finished threads are skipped).",
                ch.phone_number_id,
            )

    incomplete, no_pic = await _remaining_work()
    log.info("Remaining: %s thread(s) incomplete, %s customer(s) without a photo", incomplete, no_pic)
    if rate_limited or incomplete or no_pic:
        return 75  # EX_TEMPFAIL — more to do, run again
    log.info("Instagram backfill COMPLETE — all threads imported, all photos cached.")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
