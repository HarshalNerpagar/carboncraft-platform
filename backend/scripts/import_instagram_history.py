"""
Importer for historical Instagram DMs into the dashboard.

Designed to backfill the COMPLETE message history across many re-runs without
wasting the (small) Instagram API rate-limit budget:

  Phase 1 — Discovery: page the Conversations API and create a customer +
            conversation row for every IGSID that has messaged us. Cheap (only
            the conversation-list pages), so even one run makes every contact
            appear on the dashboard. This is "fetch all the IDs first".

  Phase 2 — Messages: for each conversation NOT yet marked complete, page its
            messages newest-first to the end of available history, then set
            ``ig_history_complete = True``. Finished threads are skipped on
            re-runs, so the rate-limit budget always goes to threads that still
            need backfilling. New messages on finished threads arrive live via
            the webhook, so the importer never needs to revisit them.

  Phase 3 — Profile pictures: best-effort, for customers still missing one.

Rate limiting: each request is spaced out, and on Instagram's request-limit
error we back off and retry a few times before stopping. Stopping is safe — the
work done so far is committed and the next run resumes (idempotent).

Exit code: 0 when everything is fully backfilled (all threads complete + all
pictures cached), 75 (EX_TEMPFAIL) when more work remains (rate-limited or
partial) so a scheduler knows to run again.

Run inside the backend container:
    docker exec -e PYTHONPATH=/app -w /app carboncraft_backend \
        python scripts/import_instagram_history.py
"""

import asyncio
import logging
import sys
from datetime import datetime, timezone
from typing import Optional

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
MAX_CONVO_PAGES = 50            # safety cap on conversation-list pagination
MAX_MESSAGE_PAGES = 40         # safety cap on per-thread message pagination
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
        is_rate = '"code":4' in body or "request limit" in body.lower()
        if is_rate:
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


async def _existing_mids(db, mids: list) -> set:
    """Return the subset of mids already stored (single query, no uniqueness assumed)."""
    mids = [m for m in mids if m]
    if not mids:
        return set()
    rows = await db.execute(
        select(Message.instagram_message_id).where(Message.instagram_message_id.in_(mids))
    )
    return set(rows.scalars().all())


# --------------------------------------------------------------------------- #
# Phase 1 — discovery: every IGSID that has messaged us becomes a conversation
# --------------------------------------------------------------------------- #
async def discover_conversations(client, channel, token: str) -> list:
    """Create customer + conversation rows for every thread; return their refs."""
    ig_account_id = channel.phone_number_id
    service = WhatsAppService()
    discovered = []

    url = f"{API_BASE}/me/conversations"
    params = {"platform": "instagram", "fields": "id,participants", "access_token": token}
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

            async with async_session_maker() as db:
                customer, _ = await service.get_or_create_customer_by_instagram(db, igsid, username)
                conversation = await service.get_or_create_conversation(
                    db=db, customer_id=customer.id, channel_account=channel
                )
                await db.commit()
                discovered.append({
                    "cid": cid,
                    "conv_id": conversation.id,
                    "igsid": igsid,
                    "username": username,
                    "complete": conversation.ig_history_complete,
                    "has_pic": bool(customer.profile_picture_url),
                })
        url = (data.get("paging") or {}).get("next")
        params = {}
        page += 1

    log.info("Discovery: %s conversations known", len(discovered))
    return discovered


# --------------------------------------------------------------------------- #
# Phase 2 — messages for one conversation (full scan to the end of history)
# --------------------------------------------------------------------------- #
async def import_messages(client, token: str, ig_account_id: str, cid: str, conv_id) -> tuple:
    """Page all messages for a thread; return (new_count, reached_end)."""
    m_url = f"{API_BASE}/{cid}"
    m_params = {
        "fields": "messages.limit(50){id,created_time,from,to,message,is_unsupported}",
        "access_token": token,
    }
    mpage = 0
    new_count = 0
    reached_end = False
    latest_customer_at = None
    latest_overall_at = None
    latest_overall_from_customer = None

    async with async_session_maker() as db:
        while m_url and mpage < MAX_MESSAGE_PAGES:
            mdata = await _get(client, m_url, m_params)
            block = (mdata.get("messages") or mdata) if mpage == 0 else mdata
            page_msgs = block.get("data", [])
            if not page_msgs:
                reached_end = True
                break

            existing = await _existing_mids(db, [m.get("id") for m in page_msgs])
            page_new = 0
            for m in page_msgs:
                mid = m.get("id")
                if not mid or mid in existing:
                    continue
                text = m.get("message")
                if not text:
                    text = "[unsupported message]" if m.get("is_unsupported") else "[media]"
                from_id = str((m.get("from") or {}).get("id"))
                is_from_business = from_id == str(ig_account_id)
                created = _parse_time(m.get("created_time", ""))
                db.add(Message(
                    conversation_id=conv_id,
                    content=text,
                    sender_type=SenderType.AGENT if is_from_business else SenderType.CUSTOMER,
                    message_type=MessageType.TEXT,
                    instagram_message_id=mid,
                    created_at=created,
                ))
                page_new += 1
                if latest_overall_at is None or created > latest_overall_at:
                    latest_overall_at = created
                    latest_overall_from_customer = not is_from_business
                if not is_from_business and (latest_customer_at is None or created > latest_customer_at):
                    latest_customer_at = created

            if page_new:
                await db.commit()
                new_count += page_new

            nxt = (block.get("paging") or {}).get("next")
            if not nxt:
                reached_end = True
                break
            m_url = nxt
            m_params = {}
            mpage += 1

        # Persist thread metadata + completion flag (only reached here if not rate-limited).
        conv = await db.get(Conversation, conv_id)
        if conv:
            if latest_customer_at:
                conv.last_customer_message_at = latest_customer_at
            if latest_overall_from_customer:
                conv.status = ConversationStatus.WAITING
                conv.needs_attention = True
            if reached_end:
                conv.ig_history_complete = True
            await db.commit()

    return new_count, reached_end


async def import_channel(channel: Channel) -> None:
    ig_account_id = channel.phone_number_id
    token = channel.access_token or settings.instagram_access_token
    if not token:
        log.warning("Channel %s has no token — skipping", ig_account_id)
        return

    async with httpx.AsyncClient(timeout=30.0) as client:
        # --- Phase 1: discover every conversation/ID ---
        discovered = await discover_conversations(client, channel, token)

        # --- Phase 2: backfill messages for threads not yet complete ---
        pending = [d for d in discovered if not d["complete"]]
        log.info("Messages: %s thread(s) need backfill (%s already complete)",
                 len(pending), len(discovered) - len(pending))
        imported_msgs = 0
        imported_convos = 0
        for d in pending:
            new_count, _ = await import_messages(
                client, token, ig_account_id, d["cid"], d["conv_id"]
            )
            if new_count:
                imported_msgs += new_count
                imported_convos += 1
                log.info("  imported %s msgs for @%s", new_count, d["username"] or d["igsid"])
        log.info("Messages done: %s new across %s thread(s)", imported_msgs, imported_convos)

        # --- Phase 3: profile pictures (best-effort, missing only) ---
        need_pic = [d for d in discovered if not d["has_pic"]]
        if need_pic:
            log.info("Pictures: %s customer(s) missing a photo", len(need_pic))
            fetched = 0
            fail_streak = 0
            for d in need_pic:
                pic = await fetch_instagram_profile_picture(channel, d["igsid"])
                if pic:
                    async with async_session_maker() as db:
                        cust = (
                            await db.execute(select(Customer).where(Customer.instagram_id == d["igsid"]))
                        ).scalar_one_or_none()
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
