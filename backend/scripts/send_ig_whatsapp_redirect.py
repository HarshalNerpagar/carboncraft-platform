"""
Deflect Instagram DMs to WhatsApp: send the "Contact us on WhatsApp" card to every
in-window (24h) unreplied IG conversation, throttled to respect Instagram rate limits
so the accounts aren't flagged, then mark each conversation resolved to clear it from
the agents' queue.

WHY: Instagram converts far worse than WhatsApp (~1-3 orders per 100 IG DMs vs ~1-2 per
10 on WhatsApp), and agent time is scarce. This funnels low-intent IG traffic to WhatsApp
where intent + conversion are high. Closing the thread is safe: a new inbound DM reopens
it (whatsapp_service.get_or_create_conversation -> WAITING + needs_attention).

Targets (per brand): the active Instagram channel; conversations with
last_customer_message_at within 24h; customer has an instagram_id; the conversation is
unreplied (no agent reply after the customer's last message) and not already CLOSED; and
NOT already redirected within the cooldown (dedup on the redirect summary line — the main
double-send / spam trigger).

Each send uses messaging_type RESPONSE (compliant, in-window) via the generic-template
card (works on the existing permission, no App Review). Rate-limit errors trigger
escalating backoff; a circuit breaker stops the run if rate-limits persist.

Run (source-mounted, no rebuild needed):
  docker compose run --rm --no-deps --user root \\
    -v /opt/carboncraft/backend:/app -e PYTHONPATH=/app -w /app -T backend \\
    python scripts/send_ig_whatsapp_redirect.py [--dry-run|--test] [--brand SLUG] [--limit N]

Flags:
  --dry-run        Print per-brand target counts and exit (sends nothing).
  --test           Send ONLY to @ethancole.tech (the owner's handle), no resolve, no
                   dedup mark, so it can be repeated. Use this first to eyeball the card.
  --brand SLUG     Scope to one brand (carboncraft | metalexpress). Default: both.
  --limit N        Cap sends per brand (canary batch). Default: no cap.
"""

import argparse
import asyncio
import random
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.core.database import async_session_maker
from app.integrations.instagram_client import instagram_client_for, InstagramAPIError
from app.models import Brand, Channel, Conversation, Customer, Message, MessageType, SenderType
from app.models.conversation import ConversationChannel, ConversationStatus
from app.services.catalogue import (
    build_whatsapp_redirect_card,
    whatsapp_redirect_summary_text,
    CONTACT_WHATSAPP_ASPECT_RATIO,
)
from app.services.whatsapp_service import WhatsAppService

BRAND_SLUGS = ["carboncraft", "metalexpress"]
TEST_USERNAME = "ethancole.tech"
WINDOW_HOURS = 24
COOLDOWN_HOURS = 24

DELAY_MIN, DELAY_MAX = 2.0, 3.5   # seconds between conversations (jittered)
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
                to_igsid=igsid, elements=elements, image_aspect_ratio=CONTACT_WHATSAPP_ASPECT_RATIO,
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


async def _mark_resolved(conv_id):
    """Close the conversation + clear it from the agent queue. Reopens on next inbound."""
    async with async_session_maker() as db:
        conv = (
            await db.execute(select(Conversation).where(Conversation.id == conv_id).with_for_update())
        ).scalar_one_or_none()
        if conv:
            now = datetime.now(timezone.utc)
            conv.status = ConversationStatus.CLOSED
            conv.needs_attention = False
            conv.last_greeted_at = now           # dedup marker for re-runs
            conv.ended_at = now
            conv.resolution_type = "deflected_whatsapp"
            await db.commit()


async def _targets_for_channel(channel, *, test_mode):
    """Return [(conv_id, igsid)] for one IG channel, newest-waiting first."""
    now = datetime.now(timezone.utc)
    window_start = now - timedelta(hours=WINDOW_HOURS)
    cooldown_start = now - timedelta(hours=COOLDOWN_HOURS)
    marker = whatsapp_redirect_summary_text()

    async with async_session_maker() as db:
        q = (
            select(Conversation.id, Customer.instagram_id)
            .join(Customer, Customer.id == Conversation.customer_id)
            .where(
                Conversation.channel_id == channel.id,
                Conversation.last_customer_message_at >= window_start,
                Customer.instagram_id.isnot(None),
            )
            .order_by(Conversation.last_customer_message_at.desc())
        )
        if test_mode:
            # Only the owner's handle; ignore the unreplied/closed/dedup filters so the
            # card always sends and the test can be repeated.
            q = q.where(Customer.instagram_username.ilike(TEST_USERNAME))
        else:
            already_sub = select(Message.conversation_id).where(
                Message.content == marker,
                Message.created_at >= cooldown_start,
            )
            q = q.where(
                Conversation.status != ConversationStatus.CLOSED,
                # unreplied: no agent reply, or the last agent reply predates the
                # customer's latest message (they're still waiting).
                (Conversation.last_agent_reply_at.is_(None))
                | (Conversation.last_agent_reply_at < Conversation.last_customer_message_at),
                Conversation.id.not_in(already_sub),
            )
        rows = (await db.execute(q)).all()
    return [(r[0], r[1]) for r in rows]


async def _already_redirected(conv_id) -> bool:
    """Per-conversation re-check before sending (the live state may have changed during a long run)."""
    cooldown_start = datetime.now(timezone.utc) - timedelta(hours=COOLDOWN_HOURS)
    async with async_session_maker() as db:
        if (await db.execute(select(Conversation.id).where(Conversation.id == conv_id))).first() is None:
            return True  # gone — treat as skip
        hit = (
            await db.execute(
                select(Message.id).where(
                    Message.conversation_id == conv_id,
                    Message.content == whatsapp_redirect_summary_text(),
                    Message.created_at >= cooldown_start,
                ).limit(1)
            )
        ).first()
        return hit is not None


async def _run_brand(brand_slug, *, test_mode, dry_run, limit):
    async with async_session_maker() as db:
        brand = (await db.execute(select(Brand).where(Brand.slug == brand_slug))).scalar_one_or_none()
        if not brand:
            print(f"[{brand_slug}] no brand row; skip.", flush=True)
            return 0, 0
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
        print(f"[{brand_slug}] no active IG channel; skip.", flush=True)
        return 0, 0

    elements = build_whatsapp_redirect_card(brand_slug)
    if not elements:
        print(f"[{brand_slug}] no WhatsApp number configured; skip.", flush=True)
        return 0, 0

    targets = await _targets_for_channel(channel, test_mode=test_mode)
    if limit:
        targets = targets[:limit]
    total = len(targets)
    print(f"[{brand_slug}] {total} target conversation(s)"
          + (" (TEST)" if test_mode else "")
          + (f" (limited to {limit})" if limit else ""), flush=True)

    if dry_run or total == 0:
        return 0, 0

    client = instagram_client_for(channel)
    summary = whatsapp_redirect_summary_text()
    sent = skipped = 0
    rl_streak = 0

    for i, (conv_id, igsid) in enumerate(targets, 1):
        if not test_mode and await _already_redirected(conv_id):
            skipped += 1
            continue

        status, resp = await _send_with_backoff(client, igsid, elements)
        if status == "ok":
            await _log(conv_id, summary, resp.get("message_id") or resp.get("mid"))
            if not test_mode:
                await _mark_resolved(conv_id)
            sent += 1
            rl_streak = 0
        else:
            skipped += 1
            rl_streak = rl_streak + 1 if status == "fail" else 0

        if i % 20 == 0 or i == total:
            print(f"  [{brand_slug}] {i}/{total} — sent={sent} skipped={skipped}", flush=True)

        if rl_streak >= MAX_CONSECUTIVE_RL_FAILS:
            print(
                f"!!! [{brand_slug}] CIRCUIT BREAKER: {rl_streak} consecutive rate-limit "
                f"failures. Stopping at {i}/{total} (sent={sent}) to protect the account.",
                flush=True,
            )
            break

        await asyncio.sleep(random.uniform(DELAY_MIN, DELAY_MAX))

    print(f"[{brand_slug}] DONE: sent={sent} skipped={skipped} of {total}", flush=True)
    return sent, skipped


async def main(args):
    brands = [args.brand] if args.brand else BRAND_SLUGS
    mode = "DRY-RUN" if args.dry_run else ("TEST" if args.test else "LIVE")
    print(f"=== IG -> WhatsApp redirect [{mode}] brands={brands} ===", flush=True)

    total_sent = total_skipped = 0
    for slug in brands:
        s, k = await _run_brand(slug, test_mode=args.test, dry_run=args.dry_run, limit=args.limit)
        total_sent += s
        total_skipped += k

    print(f"=== ALL DONE: sent={total_sent} skipped={total_skipped} ===", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Send the Instagram -> WhatsApp redirect card.")
    p.add_argument("--dry-run", action="store_true", help="Print target counts, send nothing.")
    p.add_argument("--test", action="store_true", help=f"Send only to @{TEST_USERNAME}; no resolve/dedup.")
    p.add_argument("--brand", choices=BRAND_SLUGS, help="Scope to one brand (default: both).")
    p.add_argument("--limit", type=int, default=0, help="Cap sends per brand (canary batch).")
    asyncio.run(main(p.parse_args()))
