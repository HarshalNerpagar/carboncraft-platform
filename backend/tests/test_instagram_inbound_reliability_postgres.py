"""Instagram ingress: durable receipts, echoes, taps, label-only comments, token life.

Real DB + signed HTTP ingress + worker tests; no customer/provider effects.
Run on disposable *_customer_pilot_test PostgreSQL.
"""
import hashlib
import hmac
import json
import logging
from datetime import timedelta
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
import pytest_asyncio
from arq import Retry
from fastapi import FastAPI
from sqlalchemy import select, text

from app.core.database import Base, engine, async_session_maker
from app.core.log_redaction import AccessTokenFilter
from app.models import Brand, Channel, Conversation, Customer, Message, SenderType
from app.models.comment import Comment, CommentStatus
from app.models.conversation import ConversationChannel
from app.models.error_log import ErrorLog
from app.models.instagram_webhook import InstagramWebhookInbox as Inbox
from app.api.webhooks import instagram as webhook
from app.queue import tasks, client as queue
from app.services import comment_moderation_service as moderation
from app.services import instagram_token_service as tokens
from app.services import instagram_webhook_inbox as inbox

_ISOLATED = bool(engine.url.database and engine.url.database.endswith("_customer_pilot_test"))
pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason="Disposable PostgreSQL required")]
WORKER = {"job_try": 1}


@pytest_asyncio.fixture
async def ig(monkeypatch):
    assert _ISOLATED
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(Base.metadata.create_all)
        # create_all does not add columns to a table an older test run created.
        await conn.execute(text("ALTER TABLE channels ADD COLUMN IF NOT EXISTS token_expires_at timestamptz"))
        await conn.execute(text("ALTER TABLE channels ADD COLUMN IF NOT EXISTS token_refreshed_at timestamptz"))
    account = "1784" + str(uuid4().int)[:13]
    async with async_session_maker() as db:
        brand = Brand(id=uuid4(), slug="ig-" + uuid4().hex, name="Synthetic")
        db.add(brand); await db.flush()
        channel = Channel(id=uuid4(), brand_id=brand.id, phone_number_id=account, is_active=True,
                          channel_type=ConversationChannel.INSTAGRAM, access_token="IGAA" + "x" * 150)
        db.add(channel); await db.commit()
    state = NS(account=account, channel=channel, jobs=[], igsid=str(uuid4().int)[:16])
    monkeypatch.setattr(webhook.settings, "instagram_app_secret", "synthetic-secret")
    monkeypatch.setattr(webhook.settings, "webhook_queue_enabled", True)
    monkeypatch.setattr(webhook, "instagram_client_for",
                        lambda ch: NS(get_user_profile=AsyncMock(return_value=None),
                                      download_media=AsyncMock(return_value=None)))
    monkeypatch.setattr(webhook, "should_send_first_touch", lambda *a: False)
    monkeypatch.setattr(webhook, "send_first_touch", AsyncMock(side_effect=AssertionError("No sends allowed")))
    monkeypatch.setattr(webhook, "maybe_schedule_wa_redirect", AsyncMock())
    monkeypatch.setattr(webhook, "capture_attribution", AsyncMock())
    monkeypatch.setattr(webhook, "LeadScoringService", lambda db: NS(process_message=AsyncMock(return_value=[])))
    monkeypatch.setattr(webhook.connection_manager, "broadcast_new_message", AsyncMock())
    monkeypatch.delenv("COMMENT_LLM_ENABLED", raising=False)

    async def enqueue(*args, **kwargs):
        state.jobs.append(args)
        return NS(job_id="synthetic-job")
    monkeypatch.setattr(queue, "enqueue", enqueue)
    app = FastAPI(); app.include_router(webhook.router)
    state.http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://synthetic.invalid")

    def dm(text="Price?", mid=None):
        return {"sender": {"id": state.igsid}, "recipient": {"id": account}, "timestamp": 1,
                "message": {"mid": mid or ("aWdfZAG1faXRlbToxOklHTWVzc2FnZAUlEOjE3ODQx" + str(uuid4().int) * 3 + "NgZDZD"), "text": text}}

    def echo(text="Hi from the phone", mid=None):
        return {"sender": {"id": account}, "recipient": {"id": state.igsid}, "timestamp": 1,
                "message": {"mid": mid or ("aWdfZAG1faXRlbToxOklHTWVzc2FnZAUlEOjE3ODQx" + str(uuid4().int) * 3 + "NgZDZD"), "text": text, "is_echo": True}}

    def tap(title="Details"):
        return {"sender": {"id": state.igsid}, "recipient": {"id": account}, "timestamp": 1,
                "postback": {"mid": ("aWdfZAG1faXRlbToxOklHTWVzc2FnZAUlEOjE3ODQx" + str(uuid4().int) * 3 + "NgZDZD"), "title": title, "payload": "DETAILS"}}

    def comment(text="Onix🔥"):
        return {"field": "comments", "value": {"id": str(uuid4().int)[:17], "text": text,
                "from": {"id": str(uuid4().int)[:16], "username": "synthetic"}, "media": {"id": "media-1"}}}

    def body(messaging=(), changes=()):
        entry = {"id": account, "time": 1}
        if messaging: entry["messaging"] = list(messaging)
        if changes: entry["changes"] = list(changes)
        return {"object": "instagram", "entry": [entry]}

    async def post(value, signed=True):
        raw = json.dumps(value).encode()
        sig = "sha256=" + hmac.new(b"synthetic-secret", raw, hashlib.sha256).hexdigest()
        return await state.http.post("/instagram", content=raw,
                                     headers={"X-Hub-Signature-256": sig if signed else "sha256=bad"})

    async def stored():
        async with async_session_maker() as db:
            cust = (await db.execute(select(Customer).where(Customer.instagram_id == state.igsid))).scalar_one_or_none()
            if cust is None:
                return []
            return list((await db.execute(select(Message).join(Conversation)
                         .where(Conversation.customer_id == cust.id).order_by(Message.created_at))).scalars())

    async def receipts():
        async with async_session_maker() as db:
            return list((await db.execute(select(Inbox).where(
                text("body::text LIKE :acct")).params(acct=f"%{account}%"))).scalars())

    async def due(receipt_id):
        async with async_session_maker() as db:
            row = await db.get(Inbox, receipt_id)
            row.available_at = inbox.now() - timedelta(seconds=1)
            await db.commit()

    state.dm, state.echo, state.tap, state.comment, state.body = dm, echo, tap, comment, body
    state.post, state.stored, state.receipts, state.due = post, stored, receipts, due
    yield state
    await state.http.aclose()
    await engine.dispose()


async def test_dm_is_stored_before_ack_and_retransmission_is_idempotent(ig):
    delivery = ig.body([ig.dm("Kitna padega?")])
    assert (await ig.post(delivery)).status_code == 200
    job = ig.jobs[-1]
    assert job[0] == "process_instagram_receipt_task"
    async with async_session_maker() as db:
        receipt = await db.get(Inbox, job[1])
        assert receipt.body == delivery and receipt.status == "received"  # durable before processing
    await tasks.process_instagram_receipt_task(WORKER, job[1])
    assert [m.content for m in await ig.stored()] == ["Kitna padega?"]
    assert (await ig.post(delivery)).status_code == 200  # Meta retransmits
    await tasks.process_instagram_receipt_task(WORKER, ig.jobs[-1][1])
    assert len(await ig.stored()) == 1 and len(await ig.receipts()) == 1


async def test_unsigned_delivery_is_rejected_and_not_stored(ig):
    assert (await ig.post(ig.body([ig.dm()]), signed=False)).status_code == 403
    assert await ig.receipts() == []


async def test_storage_failure_asks_meta_to_retry(ig, monkeypatch):
    monkeypatch.setattr(inbox, "receive", AsyncMock(side_effect=RuntimeError("db down")))
    assert (await ig.post(ig.body([ig.dm()]))).status_code == 503


async def test_reads_and_reactions_are_not_stored(ig):
    read = {"sender": {"id": ig.igsid}, "recipient": {"id": ig.account}, "read": {"mid": "x"}}
    assert (await ig.post(ig.body([read]))).status_code == 200
    assert await ig.receipts() == [] and ig.jobs == []


async def test_failed_event_retries_and_recovery_completes_it(ig, monkeypatch):
    assert (await ig.post(ig.body([ig.dm()]))).status_code == 200
    rid = ig.jobs[-1][1]
    real = webhook.WhatsAppService.get_or_create_conversation
    monkeypatch.setattr(webhook.WhatsAppService, "get_or_create_conversation",
                        AsyncMock(side_effect=RuntimeError("synthetic")))
    with pytest.raises(Retry):
        await tasks.process_instagram_receipt_task(WORKER, rid)
    async with async_session_maker() as db:
        assert (await db.get(Inbox, rid)).status == "retry"
    monkeypatch.setattr(webhook.WhatsAppService, "get_or_create_conversation", real)
    await ig.due(rid)
    await inbox.recover_instagram_webhooks_task({})
    assert ("process_instagram_receipt_task", rid) in ig.jobs
    await tasks.process_instagram_receipt_task(WORKER, rid)
    assert len(await ig.stored()) == 1


async def test_in_process_fallback_does_not_raise(ig, monkeypatch):
    assert (await ig.post(ig.body([ig.dm()]))).status_code == 200
    monkeypatch.setattr(webhook, "process_instagram_body", AsyncMock(side_effect=RuntimeError("x")))
    await tasks.process_instagram_receipt_task({}, ig.jobs[-1][1])  # recovery retries it later


async def test_button_tap_is_kept_as_customer_message(ig):
    assert (await ig.post(ig.body([ig.tap("Details")]))).status_code == 200
    await tasks.process_instagram_receipt_task(WORKER, ig.jobs[-1][1])
    rows = await ig.stored()
    assert [(m.content, m.sender_type) for m in rows] == [("Details", SenderType.CUSTOMER)]


async def test_phone_app_reply_is_recorded_as_human_after_settling(ig):
    assert (await ig.post(ig.body([ig.dm("Price?")]))).status_code == 200
    await tasks.process_instagram_receipt_task(WORKER, ig.jobs[-1][1])
    jobs_before = len(ig.jobs)
    assert (await ig.post(ig.body([ig.echo("Bhai WhatsApp karo")]))).status_code == 200
    assert len(ig.jobs) == jobs_before  # echo-only: not woken immediately
    echo_receipt = next(r for r in await ig.receipts() if r.body["entry"][0]["messaging"][0]["message"].get("is_echo"))
    assert await inbox.claim(echo_receipt.id) is None  # still settling
    await ig.due(echo_receipt.id)
    await inbox.recover_instagram_webhooks_task({})
    await tasks.process_instagram_receipt_task(WORKER, echo_receipt.id)
    rows = await ig.stored()
    reply = rows[-1]
    assert reply.content == "Bhai WhatsApp karo" and reply.sender_type == SenderType.AGENT and reply.agent_id is None
    async with async_session_maker() as db:
        conv = await db.get(Conversation, reply.conversation_id)
        assert conv.needs_attention is False and conv.last_agent_reply_at is not None


async def test_business_suite_automation_is_not_mistaken_for_a_person(ig):
    assert (await ig.post(ig.body([ig.dm("Price?")]))).status_code == 200
    await tasks.process_instagram_receipt_task(WORKER, ig.jobs[-1][1])
    auto = ig.echo("⚡ FOR INSTANT REPLIES - TEXT US ON WHATSAPP\n\n👉 +91 8999010753")
    card = ig.echo(None)
    card["message"]["attachments"] = [{"type": "template", "payload": {}}]
    assert (await ig.post(ig.body([auto, card]))).status_code == 200
    for r in await ig.receipts():
        await ig.due(r.id)
        await tasks.process_instagram_receipt_task(WORKER, r.id)
    rows = await ig.stored()
    assert [m.sender_type for m in rows] == [SenderType.CUSTOMER, SenderType.AI, SenderType.AI]
    async with async_session_maker() as db:
        conv = await db.get(Conversation, rows[0].conversation_id)
        assert conv.needs_attention is True and conv.last_agent_reply_at is None


async def test_echo_of_our_own_send_is_not_duplicated(ig):
    assert (await ig.post(ig.body([ig.dm()]))).status_code == 200
    await tasks.process_instagram_receipt_task(WORKER, ig.jobs[-1][1])
    sent_mid = ("aWdfZAG1faXRlbToxOklHTWVzc2FnZAUlEOjE3ODQx" + str(uuid4().int) * 3 + "NgZDZD")
    conv_id = (await ig.stored())[0].conversation_id
    async with async_session_maker() as db:  # a dashboard reply already saved under its mid
        db.add(Message(id=uuid4(), conversation_id=conv_id, content="From dashboard",
                       sender_type=SenderType.AGENT, instagram_message_id=sent_mid))
        await db.commit()
    assert (await ig.post(ig.body([ig.echo("From dashboard", mid=sent_mid)]))).status_code == 200
    for r in await ig.receipts():
        await ig.due(r.id)
        await tasks.process_instagram_receipt_task(WORKER, r.id)
    assert [m.content for m in await ig.stored()].count("From dashboard") == 1


async def test_mixed_delivery_processes_customer_now_and_echo_later(ig):
    delivery = ig.body([ig.dm("Hi"), ig.echo("Hello!")])
    assert (await ig.post(delivery)).status_code == 200
    rows = await ig.receipts()
    assert len(rows) == 2
    await tasks.process_instagram_receipt_task(WORKER, ig.jobs[-1][1])
    assert [m.content for m in await ig.stored()] == ["Hi"]
    delayed = next(r for r in rows if r.id != ig.jobs[-1][1])
    assert delayed.available_at > inbox.now()


async def test_comment_is_stored_durably_and_waits_for_a_label(ig):
    assert (await ig.post(ig.body(changes=[ig.comment("Onix🔥")]))).status_code == 200
    await tasks.process_instagram_receipt_task(WORKER, ig.jobs[-1][1])
    async with async_session_maker() as db:
        row = (await db.execute(select(Comment).where(Comment.channel_id == ig.channel.id))).scalar_one()
        assert row.text == "Onix🔥" and row.status == CommentStatus.PENDING and row.action_taken == "awaiting_llm"


def _llm(monkeypatch, verdict):
    calls = []
    def classify(*args):
        calls.append(args)
        return verdict
    monkeypatch.setenv("COMMENT_LLM_ENABLED", "true")
    monkeypatch.setattr(moderation.CommentModerationService, "_classifier", lambda self: NS(classify=classify))
    return calls


async def _moderate(ig, text, monkeypatch, delete):
    monkeypatch.setattr(moderation, "instagram_client_for", lambda ch: NS(delete_comment=delete, hide_comment=delete))
    async with async_session_maker() as db:
        return await moderation.CommentModerationService(db).ingest_and_moderate(
            ig.channel, ig_comment_id=str(uuid4().int)[:17], ig_media_id="m", text=text)


async def test_llm_label_never_deletes_by_default(ig, monkeypatch):
    calls = _llm(monkeypatch, {"category": "LEGAL_THREAT", "confidence": 0.99, "reason": "synthetic"})
    delete = AsyncMock()
    row = await _moderate(ig, "Bro ye chiz legal hai", monkeypatch, delete)
    assert row.status == CommentStatus.REVIEW and row.classified_by == "llm"
    delete.assert_not_awaited()
    # A labelled comment waiting for a human is not sent to the LLM again.
    async with async_session_maker() as db:
        await moderation.CommentModerationService(db).ingest_and_moderate(
            ig.channel, ig_comment_id=row.ig_comment_id, ig_media_id="m", text=row.text)
    assert len(calls) == 1


async def test_llm_auto_actions_restore_the_old_policy(ig, monkeypatch):
    _llm(monkeypatch, {"category": "SPAM", "confidence": 0.99})
    monkeypatch.setenv("COMMENT_LLM_AUTO_ACTIONS", "true")
    delete = AsyncMock()
    row = await _moderate(ig, "cheap followers here", monkeypatch, delete)
    assert row.status == CommentStatus.DELETED
    delete.assert_awaited_once()


async def test_failing_llm_is_paused_after_three_failures(ig, monkeypatch):
    calls = _llm(monkeypatch, None)
    monkeypatch.setattr(moderation, "_LLM_FAILS", {"streak": 0, "off_until": 0.0})
    async with async_session_maker() as db:
        svc = moderation.CommentModerationService(db)
        for _ in range(5):
            await svc.ingest_and_moderate(ig.channel, ig_comment_id=str(uuid4().int)[:17], ig_media_id="m", text="hmm")
    assert len(calls) == 3


async def test_llm_budget_bounds_a_backlog(ig, monkeypatch):
    calls = _llm(monkeypatch, {"category": "LEAD", "confidence": 0.9})
    monkeypatch.setenv("COMMENT_LLM_MAX_PER_RUN", "1")
    async with async_session_maker() as db:
        svc = moderation.CommentModerationService(db)
        first = await svc.ingest_and_moderate(ig.channel, ig_comment_id=str(uuid4().int)[:17], ig_media_id="m", text="Price")
        second = await svc.ingest_and_moderate(ig.channel, ig_comment_id=str(uuid4().int)[:17], ig_media_id="m", text="Onyx")
    assert first.status == CommentStatus.KEPT and second.action_taken == "awaiting_llm" and len(calls) == 1


async def test_token_refresh_rotates_due_tokens(ig, monkeypatch):
    monkeypatch.setattr(tokens, "_call_refresh", AsyncMock(return_value={"access_token": "IGAA" + "y" * 150,
                                                                         "expires_in": 5184000}))
    counts = await tokens.refresh_instagram_tokens()
    assert counts["refreshed"] >= 1
    async with async_session_maker() as db:
        ch = await db.get(Channel, ig.channel.id)
        assert ch.access_token.startswith("IGAAy") and ch.token_expires_at - ch.token_refreshed_at == timedelta(days=60)
    tokens._call_refresh.reset_mock()
    await tokens.refresh_instagram_tokens()  # refreshed today: not due again
    assert all(c.args[0] != ch.access_token for c in tokens._call_refresh.await_args_list)


async def test_failed_refresh_near_expiry_leaves_a_reviewable_alert(ig, monkeypatch):
    async with async_session_maker() as db:
        ch = await db.get(Channel, ig.channel.id)
        ch.token_refreshed_at = inbox.now() - timedelta(days=50)
        ch.token_expires_at = inbox.now() + timedelta(days=10)
        await db.commit()
    monkeypatch.setattr(tokens, "_call_refresh", AsyncMock(side_effect=RuntimeError("refresh_failed code=190")))
    await tokens.refresh_instagram_tokens()
    async with async_session_maker() as db:
        codes = set((await db.execute(select(ErrorLog.error_code).where(
            ErrorLog.correlation_id == str(ig.channel.id)))).scalars())
        assert {"IG_TOKEN_REFRESH_FAILED", "IG_TOKEN_EXPIRING"} <= codes
        assert (await db.get(Channel, ig.channel.id)).access_token == "IGAA" + "x" * 150  # unchanged


async def test_install_refuses_a_token_for_another_account(ig, monkeypatch):
    monkeypatch.setattr(tokens, "verify_token", AsyncMock(return_value={"user_id": "999", "username": "other"}))
    with pytest.raises(ValueError):
        await tokens.install_token(ig.account, "IGAA" + "z" * 150)
    monkeypatch.setattr(tokens, "verify_token", AsyncMock(return_value={"user_id": ig.account, "username": "cc"}))
    assert (await tokens.install_token(ig.account, "IGAA" + "z" * 150))["username"] == "cc"


async def test_access_tokens_never_reach_the_log():
    record = logging.LogRecord("httpx", logging.INFO, __file__, 1, 'HTTP Request: %s %s "%s"',
                               ("GET", "https://graph.instagram.com/v21.0/me/media?fields=id&access_token=IGAAsecret&limit=25",
                                "HTTP/1.1 400"), None)
    assert AccessTokenFilter().filter(record)
    out = record.getMessage()
    assert "IGAAsecret" not in out and "access_token=REDACTED&limit=25" in out


async def test_instagram_login_tokens_use_the_instagram_host():
    from app.integrations.instagram_client import DEFAULT_INSTAGRAM_API_BASE
    from app.core.config import Settings
    assert DEFAULT_INSTAGRAM_API_BASE.startswith("https://graph.instagram.com/")
    assert Settings.model_fields["instagram_api_base"].default.startswith("https://graph.instagram.com/")
