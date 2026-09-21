"""Bounded founder-only qualification preview. No background scheduler or live router.

Private SQLite is the authoritative preview ledger. Provider attempts are persisted
before dispatch; an interrupted/ambiguous attempt is never retried automatically.
"""
from __future__ import annotations

import asyncio
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat
import time
from uuid import UUID, uuid4


class PreviewError(RuntimeError):
    pass


def load_config(path):
    path = Path(path)
    if path.is_symlink() or not stat.S_ISREG(path.stat().st_mode) or path.stat().st_mode & 0o077:
        raise PreviewError("Private config must be a regular owner-only file")
    cfg = json.loads(path.read_text())
    required = {"recipient", "conversation_id", "channel_id", "trigger_message_id"}
    if not required <= cfg.keys():
        raise PreviewError("Private config missing binding")
    from app.utils.phone import normalize_whatsapp_id
    cfg["recipient"] = normalize_whatsapp_id(cfg["recipient"])
    for key in ("conversation_id", "channel_id", "trigger_message_id"):
        cfg[key] = str(UUID(cfg[key]))
    cfg["max_seconds"] = int(cfg.get("max_seconds", 7200))
    if not 1 <= cfg["max_seconds"] <= 7200:
        raise PreviewError("Preview duration must be between 1 and 7200 seconds")
    cfg["max_messages"] = int(cfg.get("max_messages", 80))
    if not 1 <= cfg["max_messages"] <= 100:
        raise PreviewError("Preview message limit must be between 1 and 100")
    return cfg


def validate_binding(cfg, observed):
    """Both recipient and exact routed entities must match on every dispatch."""
    expected = {"recipient": cfg["recipient"], "conversation_id": cfg["conversation_id"],
                "channel_id": cfg["channel_id"], "brand": "carboncraft", "active": True,
                "channel_type": "whatsapp", "brand_consistent": True}
    if any(observed.get(k) != v for k, v in expected.items()):
        raise PreviewError("Founder/channel binding failed")


class PreviewStore:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.path.parent.stat().st_mode & 0o077:
            raise PreviewError("State directory must be owner-only")
        if self.path.is_symlink():
            raise PreviewError("Symlink state path refused")
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600)
        os.fchmod(fd, 0o600)
        os.close(fd)
        self.db = sqlite3.connect(self.path, timeout=5)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
          PRAGMA synchronous=FULL;
          CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS processed (id TEXT PRIMARY KEY);
          CREATE TABLE IF NOT EXISTS outbox (
            id INTEGER PRIMARY KEY, event_id TEXT NOT NULL, payload TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending', wamid TEXT, created REAL NOT NULL);
        """)

    def get(self, key, default=None):
        row = self.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def put(self, key, value):
        self.db.execute("INSERT INTO meta VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                        (key, json.dumps(value)))

    def prepare(self, cfg):
        digest = hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest()
        if self.get("binding_digest") not in (None, digest):
            raise PreviewError("State belongs to a different private binding")
        with self.db:
            self.put("binding_digest", digest)
            if self.get("state") is None:
                from app.services.qualification_flow import initial_state
                self.put("state", initial_state(uuid4().hex[:12]))
                self.put("status", "prepared")
        return self.status()

    def check_config(self, cfg):
        digest = hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest()
        if self.get("binding_digest") != digest:
            raise PreviewError("Private binding differs from prepared configuration")

    def start(self, cfg, now, trigger_at):
        self.check_config(cfg)
        if self.get("status") == "prepared":
            with self.db:
                self.put("started", now)
                self.put("input_since", trigger_at)
                self.put("deadline", min(now + cfg["max_seconds"], trigger_at + 7200))
                self.put("status", "running")
        if self.get("status") != "running":
            raise PreviewError("This run cannot start; prepare a new private state file")
        if self.db.execute("SELECT 1 FROM outbox WHERE status IN ('attempted','unknown') LIMIT 1").fetchone():
            self.halt("unknown_attempt")
            raise PreviewError("Interrupted provider attempt requires manual reconciliation")

    def halt(self, reason):
        with self.db:
            self.put("status", reason)
            self.db.execute("UPDATE outbox SET status='cancelled' WHERE status='pending'")

    def apply(self, event):
        from app.services.qualification_flow import transition
        if self.get("status") != "running":
            return False
        with self.db:
            if self.db.execute("SELECT 1 FROM processed WHERE id=?", (event["id"],)).fetchone():
                return False
            prior = self.get("state")
            state, messages = transition(prior, event)
            if messages or state.get("owner") != prior.get("owner") or state.get("suppression") != prior.get("suppression"):
                self.db.execute("UPDATE outbox SET status='cancelled' WHERE status='pending'")
            self.put("state", state)
            self.db.execute("INSERT INTO processed VALUES (?)", (event["id"],))
            for message in messages:
                self.db.execute("INSERT INTO outbox(event_id,payload,created) VALUES (?,?,?)",
                                (event["id"], json.dumps(message), time.time()))
        return True

    def decode(self, event):
        """Only bind a saved label to a reply ID through its exact sent context."""
        text = event.get("text", "")
        context = event.get("context_id")
        if not context and text.strip().casefold() in ("english", "hindi", "हिन्दी", "हिंदी"):
            return event
        rows = self.db.execute("SELECT wamid,payload FROM outbox WHERE status='sent'").fetchall()
        known_title = False
        for row in rows:
            for button in json.loads(row["payload"]).get("buttons", []):
                if text == button["title"]:
                    known_title = True
                    if context and context == row["wamid"]:
                        return {**event, "reply_id": button["id"], "message_type": "interactive"}
        if known_title:
            # Context may have been lost because a very fast reply preceded CRM log.
            # We refuse to invent an ID from a label or another message's context.
            return {**event, "reply_id": "invalid-context", "text": ""}
        return event

    def status(self):
        state = self.get("state", {})
        counts = dict(self.db.execute("SELECT status,count(*) FROM outbox GROUP BY status").fetchall())
        return {"status": self.get("status", "unprepared"), "run_id": state.get("run_id"),
                "stage": state.get("stage"), "language": state.get("lang"),
                "owner": state.get("owner"), "suppressed": state.get("suppression"),
                "messages": counts, "deadline": self.get("deadline")}

    def lock(self):
        lock_path = str(self.path) + ".lock"
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(fd)
            raise PreviewError("Another preview process owns this state") from None
        return fd


class CrmAdapter:
    def __init__(self, cfg):
        self.cfg = cfg

    async def snapshot(self, since):
        from sqlalchemy import select
        from datetime import datetime, timezone
        from app.core.database import async_session_maker
        from app.models import Brand, Channel, Conversation, Customer, Message, SenderType
        async with async_session_maker() as db:
            conv = await db.get(Conversation, UUID(self.cfg["conversation_id"]))
            channel = await db.get(Channel, UUID(self.cfg["channel_id"]))
            if not conv or not channel:
                raise PreviewError("Bound conversation or channel missing")
            customer = await db.get(Customer, conv.customer_id)
            brand = await db.get(Brand, channel.brand_id)
            observed = {"recipient": customer.phone if customer else None,
                        "conversation_id": str(conv.id), "channel_id": str(conv.channel_id),
                        "brand": brand.slug if brand else None, "active": channel.is_active,
                        "channel_type": channel.channel_type.value,
                        "brand_consistent": conv.brand_id == channel.brand_id}
            validate_binding(self.cfg, observed)
            trigger = await db.get(Message, UUID(self.cfg["trigger_message_id"]))
            if (trigger is None or trigger.conversation_id != conv.id or
                trigger.sender_type != SenderType.CUSTOMER or
                trigger.content.strip().lower() != "flow test"):
                raise PreviewError("Authorized fresh test trigger missing")
            messages = (await db.execute(select(Message).where(
                Message.conversation_id == conv.id,
                Message.created_at >= datetime.fromtimestamp(since, timezone.utc)
            ).order_by(Message.created_at, Message.id))).scalars().all()
            events = []
            for msg in messages:
                if msg.sender_type != SenderType.CUSTOMER:
                    continue
                context = await db.get(Message, msg.reply_to_message_id) if msg.reply_to_message_id else None
                events.append({"id": msg.whatsapp_message_id or str(msg.id), "text": msg.content,
                               "message_type": msg.message_type.value,
                               "context_id": context.whatsapp_message_id if context and context.conversation_id == conv.id else None})
            return {"binding": observed, "window_at": conv.last_customer_message_at.timestamp()
                    if conv.last_customer_message_at else None,
                    "human": any(m.agent_id is not None for m in messages), "events": events,
                    "trigger_at": trigger.created_at.timestamp()}

    async def send_once(self, message):
        """Single request through the channel-bound client, with no retry wrapper."""
        from app.core.database import async_session_maker
        from app.models import Brand, Channel, Conversation, Customer
        from app.integrations.whatsapp_client import whatsapp_client_for
        from app.integrations.http_pool import pooled_client
        async with async_session_maker() as db:
            channel = await db.get(Channel, UUID(self.cfg["channel_id"]))
            conv = await db.get(Conversation, UUID(self.cfg["conversation_id"]))
            if channel is None or conv is None:
                raise PreviewError("Final send binding disappeared")
            customer = await db.get(Customer, conv.customer_id)
            brand = await db.get(Brand, channel.brand_id)
            validate_binding(self.cfg, {"recipient": customer.phone if customer else None,
                "conversation_id": str(conv.id), "channel_id": str(conv.channel_id),
                "brand": brand.slug if brand else None, "active": channel.is_active,
                "channel_type": channel.channel_type.value,
                "brand_consistent": conv.brand_id == channel.brand_id})
            client = whatsapp_client_for(channel)
            payload = {"messaging_product": "whatsapp", "recipient_type": "individual",
                       "to": self.cfg["recipient"][1:]}
            buttons = message.get("buttons", [])
            if buttons:
                if len(buttons) > 3 or any(len(b["title"]) > 20 for b in buttons):
                    raise PreviewError("Invalid interactive reply buttons")
                payload.update(type="interactive", interactive={"type": "button",
                    "body": {"text": message["body"]}, "action": {"buttons": [
                    {"type": "reply", "reply": {"id": b["id"], "title": b["title"]}} for b in buttons]}})
            else:
                payload.update(type="text", text={"body": message["body"], "preview_url": True})
            async with pooled_client(timeout=20.0) as http:
                response = await http.post(f"{client.base_url}/messages", headers=client._get_headers(), json=payload)
            if response.status_code >= 400:
                raise PreviewError("Provider rejected private preview attempt")
            try:
                result = response.json()
                wamid = (result.get("messages") or [{}])[0].get("id")
            except (ValueError, TypeError, AttributeError, IndexError):
                raise PreviewError("Provider acceptance not established") from None
            if not isinstance(wamid, str) or not wamid:
                raise PreviewError("Provider acceptance not established")
            return wamid

    async def log_sent(self, message, wamid, run_id):
        from app.core.database import async_session_maker
        from app.models import Conversation, Customer
        from app.services.welcome_service import _log_and_broadcast
        from app.services.whatsapp_service import WhatsAppService
        async with async_session_maker() as db:
            conv = await db.get(Conversation, UUID(self.cfg["conversation_id"]))
            customer = await db.get(Customer, conv.customer_id)
            buttons = message.get("buttons", [])
            body = message["body"] + ("\n\n" + " | ".join(b["title"] for b in buttons) if buttons else "")
            body += f"\n[Founder qualification preview: {run_id}]"
            await _log_and_broadcast(db, WhatsAppService(), conv, customer, body, wa_message_id=wamid)


def eligible_window(snapshot, now):
    # Reserve one hour from the 24-hour boundary because only CRM receipt time is available.
    at = snapshot.get("window_at")
    return at is not None and 0 <= now - at < 23 * 3600


async def dispatch_pending(store, cfg, adapter, *, now=time.time):
    rows = store.db.execute("SELECT * FROM outbox WHERE status='pending' ORDER BY id").fetchall()
    for row in rows:
        if store.get("status") != "running":
            return
        if now() >= store.get("deadline", 0):
            store.halt("expired")
            return
        snapshot = await adapter.snapshot(store.get("input_since", store.get("started")))
        validate_binding(cfg, snapshot["binding"])
        if snapshot["human"]:
            store.halt("human_takeover")
            return
        for event in snapshot["events"]:
            store.apply(store.decode(event))
        current = store.db.execute("SELECT status FROM outbox WHERE id=?", (row["id"],)).fetchone()
        if not current or current[0] != "pending":
            continue
        if not eligible_window(snapshot, now()):
            store.halt("window_closed")
            return
        count = store.db.execute("SELECT count(*) FROM outbox WHERE status IN ('sent','attempted','unknown')").fetchone()[0]
        if count >= cfg["max_messages"]:
            store.halt("message_limit")
            return
        # --stop can race a snapshot; recheck transactionally before claiming.
        with store.db:
            if store.get("status") != "running":
                return
            changed = store.db.execute("UPDATE outbox SET status='attempted' WHERE id=? AND status='pending'", (row["id"],)).rowcount
        if not changed:
            continue
        message = json.loads(row["payload"])
        try:
            wamid = await adapter.send_once(message)
        except Exception:
            with store.db:
                store.db.execute("UPDATE outbox SET status='unknown' WHERE id=?", (row["id"],))
            store.halt("unknown_attempt")
            return
        with store.db:
            store.db.execute("UPDATE outbox SET status='sent',wamid=? WHERE id=?", (wamid, row["id"]))
        try:
            await adapter.log_sent(message, wamid, store.get("state")["run_id"])
        except Exception:
            store.halt("crm_log_failed")
            return


async def run_preview(store, cfg, adapter, *, now=time.time, sleep=asyncio.sleep):
    initial = await adapter.snapshot(now())
    validate_binding(cfg, initial["binding"])
    trigger_at = initial.get("trigger_at")
    if trigger_at is None or not 0 <= now() - trigger_at <= 3600:
        raise PreviewError("Fresh founder test trigger required within the last hour")
    store.start(cfg, now(), trigger_at)
    try:
        while store.get("status") == "running":
            if now() >= store.get("deadline"):
                store.halt("expired")
                break
            snapshot = await adapter.snapshot(store.get("input_since", store.get("started")))
            validate_binding(cfg, snapshot["binding"])
            if snapshot["human"]:
                store.halt("human_takeover")
                break
            if not eligible_window(snapshot, now()):
                await sleep(2)
                continue
            for event in snapshot["events"]:
                store.apply(store.decode(event))
            if store.get("state").get("stage") == "start":
                run_id = store.get("state")["run_id"]
                store.apply({"id": f"bootstrap:{run_id}", "text": "", "message_type": "text"})
            await dispatch_pending(store, cfg, adapter, now=now)
            await sleep(2)
    except BaseException:
        store.halt("interrupted")
        raise
