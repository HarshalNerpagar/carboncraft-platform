"""
Send the MetalExpress Instagram WELCOME (How It Works -> Catalogue) to all
conversations currently inside the 24h messaging window, throttled to respect
Instagram rate limits so the account isn't flagged.

Targets: the active MetalExpress IG channel; conversations with
last_customer_message_at within 24h; customer has an instagram_id; and NOT already
welcomed within the last 24h (avoids same-day double-sends — the main spam trigger).

Order: How It Works first, then the catalogue (production order). Each send uses
messaging_type RESPONSE (compliant, in-window) and is logged to the inbox thread so
agents see it. Rate-limit errors trigger escalating backoff; a circuit breaker stops
the run if rate-limits persist.

Run (source-mounted, no rebuild needed):
  docker compose run --rm --no-deps --user root \\
    -v /opt/carboncraft/backend:/app -e PYTHONPATH=/app -w /app -T backend \\
    python scripts/send_ig_welcome_backfill.py
"""

import asyncio
import random
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.core.database import async_session_maker
from app.integrations.instagram_client import instagram_client_for, InstagramAPIError
from app.models import Brand, Channel, Conversation, Customer, Message, MessageType, SenderType
from app.models.conversation import ConversationChannel
from app.services.catalogue import (
    build_howitworks_card,
    build_metalexpress_elements,
    howitworks_summary_text,
    catalogue_summary_text,
    CATALOGUE_IMAGE_ASPECT_RATIO,
)
from app.services.whatsapp_service import WhatsAppService

BRAND_SLUG = "metalexpress"
WINDOW_HOURS = 24
COOLDOWN_HOURS = 24

DELAY_MIN, DELAY_MAX = 2.0, 3.5     # seconds between conversations (jittered)
PER_CONVO_PAUSE = 1.5              # seconds between the two cards of one conversation
RATE_LIMIT_CODES = {4, 17, 32, 613, 80004, 80007}
BACKOFFS = [90, 180, 300, 600]    # escalating backoff on rate-limit (seconds)
MAX_CONSECUTIVE_RL_FAILS = 5      # circuit breaker: stop to protect the account


async def _send_with_backoff(client, igsid, elements):
    """('ok', resp) on success, ('skip', None) for benign errors, ('fail', None) if
    rate-limited past all backoffs."""
    attempt = 0
    while True:
        try:
            resp = await client.send_generic_template(
                to_igsid=igsid, elements=elements, image_aspect_ratio=CATALOGUE_IMAGE_ASPECT_RATIO,
            )
            return "ok", resp
        except InstagramAPIError as e:
            code = e.error_code
            if code in RATE_LIMIT_CODES:
                if attempt < len(BACKOFFS):
                    wait = BACKOFFS[attempt]
                    attempt += 1
                    print(f"    rate-limit code={code}; backoff {wait}s (#{attempt})", flush=True)
                    await asyncio.sleep(wait)
                    continue
                return "fail", None
            print(f"    skip — IG code={code}: {str(e)[:100]}", flush=True)
            return "skip", None
        except Exception as e:
            print(f"    skip — error: {str(e)[:100]}", flush=True)
            return "skip", None


async def _log(conv_id, content, ig_mid):
    async with async_session_maker() as db:
        svc = WhatsAppService()
        await svc.save_message(
            db=db, conversation_id=conv_id, content=content,
            sender_type=SenderType.AGENT, message_type=MessageType.TEXT,
            instagram_message_id=ig_mid,
        )
        await db.commit()


async def _mark_welcomed(conv_id):
    async with async_session_maker() as db:
        conv = (
            await db.execute(select(Conversation).where(Conversation.id == conv_id).with_for_update())
        ).scalar_one_or_none()
        if conv:
            conv.last_greeted_at = datetime.now(timezone.utc)
            await db.commit()


async def main():
    now = datetime.now(timezone.utc)
    window_start = now - timedelta(hours=WINDOW_HOURS)
    cooldown_start = now - timedelta(hours=COOLDOWN_HOURS)

    async with async_session_maker() as db:
        brand = (await db.execute(select(Brand).where(Brand.slug == BRAND_SLUG))).scalar_one_or_none()
        if not brand:
            print("No metalexpress brand; abort.", flush=True)
            return
        channel = (
            await db.execute(
                select(Channel).where(
                    Channel.brand_id == brand.id,
                    Channel.channel_type == ConversationChannel.INSTAGRAM,
                    Channel.is_active.is_(True),
                )
            )
        ).scalars().first()
        if not channel:
            print("No active ME IG channel; abort.", flush=True)
            return
        # Dedup on the CATALOGUE specifically (not the old text greeting): skip only
        # conversations that already received the catalogue summary within the cooldown.
        catalogue_marker = catalogue_summary_text()
        already_sub = select(Message.conversation_id).where(
            Message.content == catalogue_marker,
            Message.created_at >= cooldown_start,
        )
        rows = (
            await db.execute(
                select(Conversation.id, Customer.instagram_id)
                .join(Customer, Customer.id == Conversation.customer_id)
                .where(
                    Conversation.channel_id == channel.id,
                    Conversation.last_customer_message_at >= window_start,
                    Customer.instagram_id.isnot(None),
                    Conversation.id.not_in(already_sub),
                )
                .order_by(Conversation.last_customer_message_at.desc())
            )
        ).all()

    targets = [(r[0], r[1]) for r in rows]
    total = len(targets)
    print(f"=== IG welcome backfill: {total} in-window, not-yet-welcomed ===", flush=True)
    print(f"    pacing ~{DELAY_MIN}-{DELAY_MAX}s/convo; rough est ~{int(total * 6 / 60)} min", flush=True)

    client = instagram_client_for(channel)
    howitworks = build_howitworks_card()
    catalogue = build_metalexpress_elements()

    sent = skipped = 0
    rl_streak = 0

    for i, (conv_id, igsid) in enumerate(targets, 1):
        # Re-check: skip if this conversation already got the catalogue (e.g. the live
        # auto-welcome fired for it during this long run).
        async with async_session_maker() as db:
            if (await db.execute(select(Conversation.id).where(Conversation.id == conv_id))).first() is None:
                continue
            already = (
                await db.execute(
                    select(Message.id)
                    .where(
                        Message.conversation_id == conv_id,
                        Message.content == catalogue_marker,
                        Message.created_at >= (datetime.now(timezone.utc) - timedelta(hours=COOLDOWN_HOURS)),
                    )
                    .limit(1)
                )
            ).first()
            if already is not None:
                skipped += 1
                continue

        s1, r1 = await _send_with_backoff(client, igsid, howitworks)
        if s1 == "ok":
            await _log(conv_id, howitworks_summary_text(), r1.get("message_id") or r1.get("mid"))
        await asyncio.sleep(PER_CONVO_PAUSE)
        s2, r2 = await _send_with_backoff(client, igsid, catalogue)
        if s2 == "ok":
            await _log(conv_id, catalogue_summary_text(), r2.get("message_id") or r2.get("mid"))

        if s1 == "ok" or s2 == "ok":
            await _mark_welcomed(conv_id)
            sent += 1
        else:
            skipped += 1

        rl_streak = rl_streak + 1 if ("fail" in (s1, s2)) else 0

        if i % 20 == 0 or i == total:
            print(f"  {i}/{total} — sent={sent} skipped={skipped}", flush=True)

        if rl_streak >= MAX_CONSECUTIVE_RL_FAILS:
            print(
                f"!!! CIRCUIT BREAKER: {rl_streak} consecutive rate-limit failures. "
                f"Stopping at {i}/{total} (sent={sent}) to protect the account.",
                flush=True,
            )
            break

        await asyncio.sleep(random.uniform(DELAY_MIN, DELAY_MAX))

    print(f"=== DONE: sent={sent} skipped={skipped} of {total} ===", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
