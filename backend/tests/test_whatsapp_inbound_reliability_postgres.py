"""Real DB + signed HTTP ingress + worker tests; no customer/provider effects.

Run with --noconftest on disposable *_customer_pilot_test PostgreSQL.
"""
import asyncio
import hashlib
import hmac
import io
import json
from datetime import timedelta
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
import pytest_asyncio
from arq import Retry
from fastapi import FastAPI
from PIL import Image
from sqlalchemy import select, text

from app.core.database import Base, engine, async_session_maker
from app.models import Brand, Channel, Conversation, Customer, Message, MessageType
from app.models.conversation import ConversationChannel
from app.models.whatsapp_webhook import WhatsAppWebhookInbox as Inbox
from app.schemas.message import WhatsAppWebhookPayload
from app.api.webhooks import whatsapp as webhook
from app.queue import tasks, client as queue
from app.services import whatsapp_webhook_inbox as inbox, customer_pilot, qualification_live

_ISOLATED = bool(engine.url.database and engine.url.database.endswith("_customer_pilot_test"))
pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason="Disposable PostgreSQL required")]


@pytest_asyncio.fixture
async def inbound(monkeypatch, tmp_path):
    assert _ISOLATED
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(Base.metadata.create_all)
    async with async_session_maker() as db:
        brand = Brand(id=uuid4(), slug="inbound-"+uuid4().hex, name="Synthetic")
        db.add(brand); await db.flush()
        channel = Channel(id=uuid4(), brand_id=brand.id, phone_number_id=uuid4().hex,
                          is_active=True, channel_type=ConversationChannel.WHATSAPP)
        customer = Customer(id=uuid4(), phone="+919"+str(uuid4().int)[:9], name="Synthetic")
        db.add_all([channel, customer]); await db.flush()
        conv = Conversation(id=uuid4(), brand_id=brand.id, channel_id=channel.id,
            customer_id=customer.id, channel=ConversationChannel.WHATSAPP)
        db.add(conv); await db.commit()
    raw = io.BytesIO(); Image.new("RGB", (40, 30), "blue").save(raw, format="JPEG")
    state = NS(conv=conv, channel=channel, customer=customer, jobs=[], downloads=[], fail_media=False)
    async def download(url):
        state.downloads.append(url)
        return None if state.fail_media else raw.getvalue()
    def provider(**kwargs):
        assert kwargs["phone_number_id"] == channel.phone_number_id
        return NS(get_media_url=AsyncMock(return_value="https://media.invalid/image"), download_media=download)
    monkeypatch.setattr(webhook, "WhatsAppClient", provider)
    monkeypatch.setattr(webhook, "UPLOADS_DIR", tmp_path)
    monkeypatch.setattr(webhook, "should_send_first_touch", lambda *a: False)
    monkeypatch.setattr(webhook, "send_first_touch", AsyncMock(side_effect=AssertionError("No sends allowed")))
    monkeypatch.setattr(customer_pilot, "record_inbound", AsyncMock(return_value=True))
    monkeypatch.setattr(qualification_live, "record_inbound", AsyncMock(return_value=None))
    monkeypatch.setattr(webhook, "capture_attribution", AsyncMock())
    monkeypatch.setattr(webhook, "LeadScoringService", lambda db:NS(process_message=AsyncMock(return_value=[])))
    monkeypatch.setattr(webhook.connection_manager, "send_to_conversation_subscribers", AsyncMock())
    monkeypatch.setattr(webhook.connection_manager, "broadcast_to_all", AsyncMock())
    monkeypatch.setattr(webhook.deduplication_service, "_get_redis", AsyncMock(return_value=None))
    monkeypatch.setattr(webhook.settings, "whatsapp_app_secret", "synthetic-secret")
    monkeypatch.setattr(webhook.settings, "webhook_queue_enabled", True)
    async def enqueue(*args, **kwargs):
        state.jobs.append(args)
        return NS(job_id="synthetic-job")
    monkeypatch.setattr(queue, "enqueue", enqueue)
    app = FastAPI(); app.include_router(webhook.router)
    state.http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://synthetic.invalid")
    def message(kind="image", context=None, caption="Artwork and caption"):
        media = {"id": uuid4().hex, "mime_type": {"image":"image/jpeg","audio":"audio/ogg",
                 "video":"video/mp4","document":"application/pdf"}.get(kind, "text/plain"), "sha256":"synthetic"}
        if kind != "audio": media["caption"] = caption
        result = {"from":customer.phone[1:], "id":"wamid.synthetic."+uuid4().hex,
            "timestamp":str(int(inbox.now().timestamp())), "type":kind}
        result[kind] = {"body":caption} if kind == "text" else media
        if context is not None: result["context"] = context
        return result
    def body(*messages):
        return {"object":"whatsapp_business_account","entry":[{"id":"synthetic-waba","changes":[
            {"field":"messages","value":{"metadata":{"phone_number_id":channel.phone_number_id,
             "display_phone_number":"synthetic"},"contacts":[{"wa_id":customer.phone[1:],
             "profile":{"name":"Synthetic"}}],"messages":list(messages)}}]}]}
    async def post(value, signed=True):
        raw = json.dumps(value).encode()
        signature = "sha256="+hmac.new(b"synthetic-secret",raw,hashlib.sha256).hexdigest()
        return await state.http.post("/whatsapp",content=raw,
            headers={"X-Hub-Signature-256":signature if signed else "invalid"})
    async def stored():
        async with async_session_maker() as db:
            return list((await db.execute(select(Message).where(Message.conversation_id==conv.id))).scalars())
    async def due(receipt_id):
        async with async_session_maker() as db:
            row = await db.get(Inbox,receipt_id)
            row.available_at = inbox.now()-timedelta(seconds=1)
            await db.commit()
    state.message, state.body, state.post, state.stored, state.due = message, body, post, stored, due
    yield state
    await state.http.aclose()
    await engine.dispose()


@pytest.mark.parametrize("kind", ["image","audio","video","document","text"])
@pytest.mark.parametrize("context", [{"forwarded":True}, {"frequently_forwarded":True}, {"forwarded":True,"id":"missing-original"}])
async def test_forwarded_media_caption_persists_and_retransmission_is_idempotent(inbound, kind, context):
    message = inbound.message(kind,context,caption="Caption must survive")
    body = inbound.body(message)
    assert (await inbound.post(body)).status_code == 200
    job = inbound.jobs[-1]
    assert job[0] == "process_whatsapp_webhook_task" and job[1] is None
    async with async_session_maker() as db:
        receipt = await db.get(Inbox, job[2])
        assert receipt.body == body and receipt.status == "received"  # durable before processing
    await tasks.process_whatsapp_webhook_task({},*job[1:])
    rows = await inbound.stored()
    assert len(rows)==1 and rows[0].message_type.value==kind
    assert rows[0].content == ("[Audio message]" if kind=="audio" else "Caption must survive")
    assert bool(rows[0].media_url)==(kind!="text")
    assert rows[0].reply_to_whatsapp_id == context.get("id")
    # Same provider ID inside a different envelope must not require CDN again.
    inbound.fail_media=True
    repeated=inbound.body(message)
    repeated["entry"][0]["id"]="different-envelope"
    assert (await inbound.post(repeated)).status_code==200
    await tasks.process_whatsapp_webhook_task({},*inbound.jobs[-1][1:])
    assert len(await inbound.stored())==1
    assert len(inbound.downloads)==(0 if kind=="text" else 1)


async def test_true_reply_resolves_original(inbound):
    original=inbound.message("text",caption="Original")
    assert (await inbound.post(inbound.body(original))).status_code==200
    await tasks.process_whatsapp_webhook_task({},*inbound.jobs[-1][1:])
    reply=inbound.message(context={"from":inbound.customer.phone[1:],"id":original["id"]})
    assert (await inbound.post(inbound.body(reply))).status_code==200
    await tasks.process_whatsapp_webhook_task({},*inbound.jobs[-1][1:])
    rows=await inbound.stored()
    orig=next(r for r in rows if r.whatsapp_message_id==original["id"])
    rep=next(r for r in rows if r.whatsapp_message_id==reply["id"])
    assert rep.reply_to_message_id==orig.id


async def test_media_failure_retries_failed_sibling_only(inbound):
    first=inbound.message("text",caption="Good sibling")
    image=inbound.message()
    assert (await inbound.post(inbound.body(first,image))).status_code==200
    job=inbound.jobs[-1]
    inbound.fail_media=True
    with pytest.raises(Retry):
        await tasks.process_whatsapp_webhook_task({},*job[1:])
    rows=await inbound.stored()
    assert len(rows)==1 and rows[0].content=="Good sibling"
    async with async_session_maker() as db:
        receipt=await db.get(Inbox,job[2])
        assert receipt.status=="retry" and receipt.body["entry"][0]["changes"][0]["value"]["messages"][1]==image
    inbound.fail_media=False
    await inbound.due(job[2])
    await tasks.process_whatsapp_webhook_task({},*job[1:])
    assert len(await inbound.stored())==2


async def test_rollback_does_not_poison_dedup(inbound,monkeypatch):
    fake=NS(get=AsyncMock(return_value="pending"),setex=AsyncMock())
    monkeypatch.setattr(webhook.deduplication_service,"_get_redis",AsyncMock(return_value=fake))
    customer_pilot.record_inbound.side_effect=RuntimeError("synthetic transaction rollback")
    assert (await inbound.post(inbound.body(inbound.message()))).status_code==200
    job=inbound.jobs[-1]
    with pytest.raises(Retry): await tasks.process_whatsapp_webhook_task({},*job[1:])
    assert await inbound.stored()==[]
    fake.setex.assert_not_awaited()  # no speculative reservation
    customer_pilot.record_inbound.side_effect=None
    await inbound.due(job[2])
    await tasks.process_whatsapp_webhook_task({},*job[1:])
    assert len(await inbound.stored())==1


async def test_queue_loss_and_worker_crash_are_recovered(inbound):
    assert (await inbound.post(inbound.body(inbound.message()))).status_code==200
    receipt_id=inbound.jobs[-1][2]
    claimed=await inbox.claim(receipt_id)
    assert claimed is not None  # worker dies here without finish
    assert await inbox.claim(receipt_id) is None
    await inbound.due(receipt_id)
    await inbox.recover_whatsapp_webhooks_task({})
    assert any(j==("process_whatsapp_webhook_task",None,receipt_id) for j in inbound.jobs)
    await tasks.process_whatsapp_webhook_task({},None,receipt_id)
    assert len(await inbound.stored())==1


async def test_concurrent_claims_and_stale_finish(inbound):
    rid=await inbox.receive(inbound.body(inbound.message()))
    claimed=await asyncio.gather(inbox.claim(rid),inbox.claim(rid))
    assert sum(c is not None for c in claimed)==1
    await inbound.due(rid)
    new=await inbox.claim(rid)
    await inbox.finish(rid,attempt=1)
    async with async_session_maker() as db:
        assert (await db.get(Inbox,rid)).status=="processing"
    await inbox.finish(rid,attempt=new[1])


async def test_invalid_signed_payload_is_retained_and_not_acked(inbound):
    body=inbound.body(inbound.message()); del body["entry"][0]["changes"][0]["value"]["messages"][0]["id"]
    response=await inbound.post(body)
    assert response.status_code==422
    assert inbound.jobs==[]
    async with async_session_maker() as db:
        row=(await db.execute(select(Inbox).where(Inbox.status=="rejected").order_by(Inbox.created_at.desc()))).scalars().first()
        assert row.body==body and row.last_error=="payload_validation"


async def test_invalid_signature_creates_no_receipt(inbound):
    body=inbound.body(inbound.message())
    assert (await inbound.post(body,signed=False)).status_code==403
    rid=hashlib.sha256(json.dumps(body,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    async with async_session_maker() as db: assert await db.get(Inbox,rid) is None


async def test_storage_outage_is_not_acknowledged(inbound,monkeypatch):
    monkeypatch.setattr(inbox,"receive",AsyncMock(side_effect=RuntimeError("synthetic outage")))
    assert (await inbound.post(inbound.body(inbound.message()))).status_code==503
    assert inbound.jobs==[]


async def test_queue_outage_uses_durable_fallback(inbound,monkeypatch):
    monkeypatch.setattr(queue,"enqueue",AsyncMock(side_effect=RuntimeError("synthetic Redis outage")))
    assert (await inbound.post(inbound.body(inbound.message()))).status_code==200
    assert len(await inbound.stored())==1


async def test_exhaustion_keeps_payload_and_operator_error(inbound):
    from app.models.error_log import ErrorLog
    body=inbound.body(inbound.message()); rid=await inbox.receive(body)
    for _ in range(inbox.MAX_ATTEMPTS):
        await inbound.due(rid)
        _, attempt=await inbox.claim(rid)
        await inbox.finish(rid,attempt=attempt,error=RuntimeError("private synthetic data"))
    assert await inbox.claim(rid) is None
    async with async_session_maker() as db:
        row=await db.get(Inbox,rid)
        assert row.status=="failed" and row.body==body and row.attempts==5
        error=(await db.execute(select(ErrorLog).where(ErrorLog.correlation_id==rid))).scalar_one()
        assert error.error_code=="WA_INBOUND_EXHAUSTED" and "private" not in error.error_message


async def test_completed_body_cleanup_preserves_dedup_id(inbound):
    rid=await inbox.receive(inbound.body(inbound.message()))
    await inbox.finish(rid)
    async with async_session_maker() as db:
        row=await db.get(Inbox,rid); row.updated_at=inbox.now()-timedelta(days=8); await db.commit()
    await inbox.recover_whatsapp_webhooks_task({})
    async with async_session_maker() as db:
        row=await db.get(Inbox,rid); assert row.body=={} and row.status=="complete"


async def test_dashboard_listing_and_original_image_endpoint(inbound, monkeypatch):
    from app.api.admin import conversations as api
    from app.api.deps import get_current_agent
    from app.core.database import get_db
    from app.models import Agent, AgentRole
    body=inbound.body(inbound.message(context={"forwarded":True},caption="Customer caption"))
    assert (await inbound.post(body)).status_code==200
    await tasks.process_whatsapp_webhook_task({},*inbound.jobs[-1][1:])
    message=(await inbound.stored())[0]
    async with async_session_maker() as db:
        agent=Agent(id=uuid4(),name="Synthetic",email=uuid4().hex+"@example.invalid",
                    password_hash="unused",role=AgentRole.ADMIN)
        db.add(agent); await db.commit()
    app=FastAPI(); app.include_router(api.router,prefix="/conversations")
    async def actor(): return agent
    async def session():
        async with async_session_maker() as db: yield db
    app.dependency_overrides[get_current_agent]=actor
    app.dependency_overrides[get_db]=session
    monkeypatch.setattr(api,"UPLOADS_DIR",webhook.UPLOADS_DIR)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test") as http:
        listing=await http.get(f"/conversations/{inbound.conv.id}/messages")
        assert listing.status_code==200, listing.text
        assert listing.json()["items"][0]["content"]=="Customer caption"
        assert listing.json()["items"][0]["media_url"]==message.media_url
        original=await http.get(f"/conversations/media/{message.id}")
        assert original.status_code==200 and original.headers["content-type"].startswith("image/")
        file=webhook.UPLOADS_DIR/message.media_url.removeprefix("local:")
        assert original.content==file.read_bytes()
        preview=await http.get(f"/conversations/media/{message.id}?variant=preview")
        assert preview.status_code==200 and preview.headers["content-type"]=="image/webp"
        assert Image.open(io.BytesIO(preview.content)).size==(40,30)
    app.dependency_overrides.clear()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test") as http:
        assert (await http.get(f"/conversations/media/{message.id}")).status_code==401


async def test_durable_payment_batch_keeps_each_sender_and_is_idempotent(inbound, monkeypatch):
    from app.services import message_status_service
    payment=AsyncMock()
    monkeypatch.setattr(webhook,"process_payment_status_update",payment)
    monkeypatch.setattr(message_status_service,"process_message_statuses",AsyncMock())
    changes=[]
    refs=[]
    for sender in ("sender-A","sender-B"):
        reference=uuid4().hex; refs.append(reference)
        changes.append({"value":{"metadata":{"display_phone_number":"synthetic","phone_number_id":sender},
            "statuses":[{"id":uuid4().hex,"status":"sent","timestamp":"1","recipient_id":"synthetic",
                         "payment":{"reference_id":reference,"currency":"INR"}}]}})
    body={"entry":[{"id":uuid4().hex,"changes":changes}]}
    assert (await inbound.post(body)).status_code==200
    job=inbound.jobs[-1]
    await tasks.process_whatsapp_webhook_task({},*job[1:])
    assert [call.args[1] for call in payment.call_args_list]==["sender-A","sender-B"]
    assert [call.args[0]["reference_id"] for call in payment.call_args_list]==refs
    await tasks.process_whatsapp_webhook_task({},*job[1:])
    assert payment.await_count==2


async def test_durable_payment_failure_exhausts_five_attempts_without_loss(inbound, monkeypatch):
    from app.services import message_status_service
    payment=AsyncMock(side_effect=RuntimeError("synthetic payment database failure"))
    monkeypatch.setattr(webhook,"process_payment_status_update",payment)
    monkeypatch.setattr(message_status_service,"process_message_statuses",AsyncMock())
    body={"entry":[{"id":uuid4().hex,"changes":[{"value":{"metadata":{
        "display_phone_number":"synthetic","phone_number_id":"sender-A"},"statuses":[{
        "id":uuid4().hex,"status":"sent","timestamp":"1","recipient_id":"synthetic",
        "payment":{"reference_id":uuid4().hex}}]}}]}]}
    assert (await inbound.post(body)).status_code==200
    job=inbound.jobs[-1]
    for _ in range(inbox.MAX_ATTEMPTS):
        await inbound.due(job[2])
        with pytest.raises(Retry):
            await tasks.process_whatsapp_webhook_task({},*job[1:])
    await tasks.process_whatsapp_webhook_task({},*job[1:])
    assert payment.await_count==inbox.MAX_ATTEMPTS
    async with async_session_maker() as db:
        row=await db.get(Inbox,job[2])
        assert row.body==body and row.status=="failed"
