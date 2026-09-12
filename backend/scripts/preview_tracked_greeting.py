"""Send the staged/live tracked five-minute sequence only to the owner's number.

--send exercises the production sender and registered deferred worker, bypassing
only the customer rollout flag. --status RUN_ID shows receipts and preview opens.
"""
import argparse
import asyncio
import json
from uuid import UUID

from sqlalchemy import select
from app.core.database import async_session_maker
from app.models import Brand, Channel, Conversation, Customer, Message
from app.queue.client import get_arq_pool, close_arq_pool
from app.services.greeting_sequence import start_sequence, PREFIX
from app.services.greeting_click_tracking import aggregate_report
from app.services.whatsapp_service import WhatsAppService

CONVERSATION_ID=UUID("f6fbacd8-c15b-42b4-9d1c-7bcf436336c4")


async def main(args):
    pool=await get_arq_pool()
    try:
        async with async_session_maker() as db:
            if args.send:
                conv=await db.get(Conversation,CONVERSATION_ID)
                channel=await db.get(Channel,conv.channel_id)
                customer=await db.get(Customer,conv.customer_id)
                brand=await db.get(Brand,channel.brand_id)
                assert await pool.set(PREFIX+"owner-preview-active","1",nx=True,ex=600), "Owner preview already active"
                state=await start_sequence(db,WhatsAppService(),channel,customer,conv,brand,preview=True)
                print(json.dumps({k:state[k] for k in ("run_id","video_accepted_at","video_wamid","status")}),flush=True)
            else:
                run_id=str(UUID(args.status))
                raw=await pool.get(PREFIX+run_id)
                assert raw,"Preview state not found"
                state=json.loads(raw)
                assert state["preview"]
                messages=(await db.execute(select(Message).where(
                    Message.conversation_id==CONVERSATION_ID,
                    Message.content.contains(run_id),
                ).order_by(Message.created_at))).scalars().all()
                report=await aggregate_report(db,include_preview=True,run_id=run_id)
                print(json.dumps({"run_id":run_id,"state":state["status"],"messages":[
                    {"id":str(m.id),"created_at":str(m.created_at),"delivered_at":str(m.delivered_at),
                     "status":m.delivery_status,"failure_reason":m.failure_reason} for m in messages],
                    "click_report":report}),flush=True)
    finally:
        await close_arq_pool()


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    action=parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--send",action="store_true")
    action.add_argument("--status")
    asyncio.run(main(parser.parse_args()))
