"""Owner-only five-minute greeting experiment on a dedicated Redis queue.

Run a separate arq worker with this module's WorkerSettings, then call --start.
This never registers tasks with the live worker or changes production timing.
Run-specific send claims prevent worker retries from repeating accepted/ambiguous
sends. Inspect --status RUN_ID for the provider IDs and actual send times.
"""

import argparse
import asyncio
import json
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from arq import create_pool
from arq.connections import RedisSettings
from sqlalchemy import select

from app.core.config import settings
from app.core.database import async_session_maker
from app.integrations.whatsapp_client import whatsapp_client_for
from app.models import Brand, Channel, Conversation, Customer, Message
from app.services.catalogue import wa_welcome_for
from app.services.whatsapp_service import WhatsAppService

QUEUE = "arq:carboncraft:owner-greeting-preview"
CONVERSATION = UUID("f6fbacd8-c15b-42b4-9d1c-7bcf436336c4")
RECIPIENT = "918149804558"
PREFIX = "cc:owner-greeting-preview:"


async def send_card(pool, run_id, part):
    async with async_session_maker() as db:
        conv = await db.get(Conversation, CONVERSATION)
        channel = await db.get(Channel, conv.channel_id)
        customer = await db.get(Customer, conv.customer_id)
        brand = await db.get(Brand, channel.brand_id)
        assert brand.slug == "carboncraft" and channel.phone_number_id == "905436155992099"
        assert customer.phone == "8149804558" and channel.is_active
        now = datetime.now(timezone.utc)
        assert conv.last_customer_message_at and 0 <= (now-conv.last_customer_message_at).total_seconds() < 86400
        cfg = wa_welcome_for("carboncraft")
        if part == "video":
            body,button,url,image,footer = cfg.hiw_body,cfg.hiw_button,cfg.hiw_url,cfg.hiw_image_url,cfg.hiw_footer
        elif part == "designs":
            body,button,url,image,footer = cfg.cat_body,cfg.cat_button,cfg.cat_url,cfg.cat_image_url,None
        else:
            assert part == "amex"
            card = cfg.extra_cards[0]
            body,button,url,image,footer = card.body,card.button,card.url,card.image_url,None
        key = f"{PREFIX}{run_id}:{part}"
        if not await pool.set(key, "attempting", nx=True, ex=86400):
            raise RuntimeError(f"{part}: already attempted; inspect receipt before any resend")
        response = await whatsapp_client_for(channel).send_cta_url(
            to=RECIPIENT, body_text=body, button_text=button, url=url,
            header_image_url=image, footer_text=footer,
        )
        accepted_at = datetime.now(timezone.utc)
        wamid = response["messages"][0]["id"]
        result = {"part":part, "wamid":wamid, "accepted_at":accepted_at.isoformat()}
        # Persist acceptance before logging so a logging failure never repeats a send.
        await pool.set(key, json.dumps(result), ex=86400)
        record = await WhatsAppService().log_outbound_message(
            db, customer_id=customer.id, brand_id=brand.id, whatsapp_message_id=wamid,
            content=f"{body}\n\n[{button}] {url}\n[Owner timing test: {run_id}; {part}]",
        )
        result["crm_id"] = str(record.id) if record else None
        await pool.set(key, json.dumps(result), ex=86400)
        print(json.dumps(result), flush=True)
        return result


async def delayed_design_preview(ctx, run_id):
    UUID(run_id)
    pool = ctx["redis"]
    raw = await pool.get(f"{PREFIX}{run_id}:video")
    assert raw and raw != b"attempting", "Video must have been accepted first"
    video = json.loads(raw)
    age = (datetime.now(timezone.utc)-datetime.fromisoformat(video["accepted_at"])).total_seconds()
    assert 300 <= age < 1800, "Run only after five minutes; do not send a stale preview"
    await send_card(pool,run_id,"designs")
    await send_card(pool,run_id,"amex")
    await pool.set(f"{PREFIX}{run_id}:complete",datetime.now(timezone.utc).isoformat(),ex=86400)


class WorkerSettings:
    functions = [delayed_design_preview]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    queue_name = QUEUE
    max_jobs = 1
    max_tries = 1
    retry_jobs = False
    job_timeout = 120
    keep_result = 86400


async def main(args):
    pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
    try:
        if args.start:
            # Prevent accidentally starting overlapping owner tests.
            run_id = str(uuid4())
            assert await pool.set(f"{PREFIX}active",run_id,nx=True,ex=1800), "An owner test is already active"
            print(json.dumps({"run_id":run_id}),flush=True)
            video = await send_card(pool,run_id,"video")
            due = datetime.fromisoformat(video["accepted_at"])+timedelta(seconds=300)
            job = await pool.enqueue_job("delayed_design_preview",run_id,
                _queue_name=QUEUE,_job_id=f"owner-greeting:{run_id}",_defer_until=due)
            assert job is not None
            print(json.dumps({"run_id":run_id,"due_at":due.isoformat(),"job_id":job.job_id}),flush=True)
        else:
            run_id = str(UUID(args.status))
            records = {}
            async with async_session_maker() as db:
                for part in ("video","designs","amex"):
                    raw = await pool.get(f"{PREFIX}{run_id}:{part}")
                    item = json.loads(raw) if raw and raw != b"attempting" else {"state":str(raw)}
                    if item.get("wamid"):
                        m=(await db.execute(select(Message).where(Message.whatsapp_message_id==item["wamid"]))).scalar_one_or_none()
                        if m:
                            item.update(status=m.delivery_status,delivered_at=str(m.delivered_at),failure_reason=m.failure_reason)
                    records[part]=item
            print(json.dumps({"run_id":run_id,"records":records,"complete":bool(await pool.get(f"{PREFIX}{run_id}:complete"))}),flush=True)
    finally:
        await pool.aclose()


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--start",action="store_true")
    mode.add_argument("--status")
    asyncio.run(main(parser.parse_args()))
