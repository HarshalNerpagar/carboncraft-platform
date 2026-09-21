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


def trigger_text_allowed(cfg, text):
    """An operator may enroll an explicitly authorized recipient with real inbound.

    This flag lives only in the owner-only binding file, never in inbound content.
    Conversation, sender, freshness and reply-window checks remain mandatory.
    """
    return (cfg.get("operator_enrolled") is True or
            (isinstance(text, str) and text.strip().lower() == "flow test"))


def message_payload(recipient, message, media_assets=None):
    """Build the reviewed private-test formats without transport or retries."""
    from urllib.parse import urlsplit
    body = message.get("body")
    if not isinstance(body, str) or not body or len(body) > 4096:
        raise PreviewError("Invalid message body")
    payload = {"messaging_product": "whatsapp", "recipient_type": "individual",
               "to": recipient.removeprefix("+")}
    buttons = message.get("buttons", [])
    if message.get("kind") == "image":
        media_id = (media_assets or {}).get(message.get("asset_key"))
        if buttons or len(body) > 1024 or not isinstance(media_id, str) or not media_id.isdecimal():
            raise PreviewError("Unconfigured preview image")
        payload.update(type="image", image={"id": media_id, "caption": body})
    elif message.get("kind") == "cta":
        if buttons or len(body) > 1024:
            raise PreviewError("CTA must have its own link action")
        label, url, image = message.get("button_text"), message.get("url"), message.get("image_url")
        if not isinstance(label, str) or not 1 <= len(label) <= 20:
            raise PreviewError("Invalid CTA label")
        allowed_links = {"https://www.youtube.com/watch?v=742ZIBOSYqs",
                         "https://youtu.be/742ZIBOSYqs", "https://carboncraft.in/designs", "https://metalexpress.in",
                         "https://carboncraft.in/faq",
                         "https://drive.google.com/file/d/14HNEfLAgZu2K-xHaTpue_uG5suqdKLiN/view"}
        if url not in allowed_links:
            raise PreviewError("Unreviewed CTA destination")
        interactive = {"type": "cta_url", "body": {"text": body},
            "action": {"name": "cta_url", "parameters": {"display_text": label, "url": url}}}
        if image:
            parsed = urlsplit(image)
            if (parsed.scheme != "https" or parsed.username or parsed.password or parsed.fragment or
                not ((parsed.netloc == "i.ytimg.com" and parsed.path == "/vi/742ZIBOSYqs/maxresdefault.jpg") or
                     (parsed.netloc in {"carboncraft.in", "metalexpress.in"} and parsed.path == "/images/catalogue.jpg"))):
                raise PreviewError("Unreviewed image source")
            interactive["header"] = {"type": "image", "image": {"link": image}}
        payload.update(type="interactive", interactive=interactive)
    elif message.get("kind") == "list":
        rows, label = message.get("rows"), message.get("button_text")
        if (buttons or len(body) > 1024 or not isinstance(rows,list) or not 1 <= len(rows) <= 10
            or not isinstance(label,str) or not 1 <= len(label) <= 20
            or any(not isinstance(r.get("id"),str) or not 1 <= len(r["id"]) <= 200
                   or not isinstance(r.get("title"),str) or not 1 <= len(r["title"]) <= 24 for r in rows)):
            raise PreviewError("Invalid private FAQ list")
        payload.update(type="interactive", interactive={"type":"list", "body":{"text":body},
            "action":{"button":label,"sections":[{"rows":rows}]}})
    elif buttons:
        if (len(body) > 1024 or len(buttons) > 3 or
            any(not isinstance(b.get("title"), str) or not 1 <= len(b["title"]) <= 20 or
                not isinstance(b.get("id"), str) or not 1 <= len(b["id"]) <= 256 for b in buttons)):
            raise PreviewError("Invalid interactive reply buttons")
        payload.update(type="interactive", interactive={"type": "button",
            "body": {"text": body}, "action": {"buttons": [
            {"type": "reply", "reply": {"id": b["id"], "title": b["title"]}} for b in buttons]}})
        if message.get("footer"):
            footer = message["footer"]
            if not isinstance(footer, str) or len(footer) > 60:
                raise PreviewError("Invalid private test footer")
            payload["interactive"]["footer"] = {"text": footer}
    else:
        payload.update(type="text", text={"body": body, "preview_url": False})
    if message.get("header_asset_key"):
        media_id = (media_assets or {}).get(message["header_asset_key"])
        if payload.get("type") != "interactive" or payload["interactive"]["type"] == "list" or not isinstance(media_id,str) or not media_id.isdecimal():
            raise PreviewError("Unconfigured private header image")
        payload["interactive"]["header"] = {"type":"image","image":{"id":media_id}}
    if message.get("footer") and payload.get("type") == "interactive":
        footer = message["footer"]
        if not isinstance(footer,str) or len(footer)>60:
            raise PreviewError("Invalid private test footer")
        payload["interactive"]["footer"] = {"text":footer}
    return payload


def handoff_summary(state):
    """Small structured agent context; never include arbitrary message text."""
    from app.services.qualification_flow import classification
    lead = classification(state)
    def label(key, allowed, fallback="unknown"):
        value = state.get(key)
        return value if value in allowed else fallback
    return {
        "language": label("lang", {"en", "hi"}),
        "stage": label("stage", {"ready_order", "payment_support", "order_support", "human_requested", "needs_advice"}),
        "readiness": lead["buying_readiness"],
        "queue": lead["queue"],
        "handoff_reason": lead["handoff_reason"],
        "evidence": lead["evidence"],
        "service": label("service", {"self", "full", "tap"}),
        "design_recorded": bool(state.get("design")),
        "quote_shown": state.get("shown_total") if state.get("shown_total") in (2999,3499,6999) else None,
        "price_accepted": state.get("price_accepted") is True,
        "payment_verified": False,
        "blocker": lead["blocker"],
    }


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
    if not 1 <= cfg["max_seconds"] <= 86400:
        raise PreviewError("Preview duration must be between 1 and 86400 seconds")
    cfg["max_messages"] = int(cfg.get("max_messages", 80))
    if not 1 <= cfg["max_messages"] <= 100:
        raise PreviewError("Preview message limit must be between 1 and 100")
    if "operator_enrolled" in cfg and type(cfg["operator_enrolled"]) is not bool:
        raise PreviewError("Operator enrollment must be explicit boolean")
    if "media_assets" in cfg:
        assets = cfg["media_assets"]
        if (not isinstance(assets, dict) or set(assets) - {"transfer_options", "price_en", "price_hi", "faq_cover"} or
            any(not isinstance(value, str) or not value.isdecimal() for value in assets.values())):
            raise PreviewError("Invalid private media binding")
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

    def reset(self, cfg, now):
        """Explicit operator-only restart; keep history and original time budget."""
        self.check_config(cfg)
        if self.get("status") == "running":
            raise PreviewError("Stop the previous runner before resetting")
        if self.db.execute("SELECT 1 FROM outbox WHERE status IN ('attempted','unknown') LIMIT 1").fetchone():
            raise PreviewError("Reconcile uncertain sends before reset")
        if self.get("deadline") is not None and now >= self.get("deadline"):
            raise PreviewError("Expired preview needs a fresh inbound and enrollment")
        from app.services.qualification_flow import initial_state
        with self.db:
            self.put("state", initial_state(uuid4().hex[:12]))
            self.put("run_start_outbox_id", self.db.execute("SELECT COALESCE(MAX(id),0) FROM outbox").fetchone()[0])
            self.put("reset_at", now)
            self.put("status", "prepared")
            self.db.execute("UPDATE outbox SET status='cancelled' WHERE status='pending'")
        return self.status()

    def resume(self, cfg, now):
        """Explicit operator maintenance resume, preserving the existing journey."""
        self.check_config(cfg)
        if self.get("status") != "stopped":
            raise PreviewError("Only an explicitly stopped preview can resume")
        if self.get("deadline") is None or now >= self.get("deadline"):
            raise PreviewError("Expired preview needs a fresh inbound and enrollment")
        if self.db.execute("SELECT 1 FROM outbox WHERE status IN ('attempted','unknown') LIMIT 1").fetchone():
            raise PreviewError("Reconcile uncertain sends before resume")
        with self.db:
            self.put("status", "running")

    def start(self, cfg, now, trigger_at):
        self.check_config(cfg)
        if self.get("status") == "prepared":
            with self.db:
                self.put("started", now)
                self.put("input_since", self.get("reset_at", trigger_at))
                deadline = min(now + cfg["max_seconds"], trigger_at + cfg["max_seconds"])
                self.put("deadline", min(deadline, self.get("deadline", deadline)))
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
            if state["run_id"] != prior["run_id"]:
                self.put("run_start_outbox_id", self.db.execute("SELECT COALESCE(MAX(id),0) FROM outbox").fetchone()[0])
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
        event = {k: v for k, v in event.items() if k != "verified_reply_id"}
        text = event.get("text", "")
        context = event.get("context_id")
        if not context and text.strip().casefold() in ("restart", "restart test", "टेस्ट फिर शुरू"):
            return event
        if not context and text.strip().casefold() in ("english", "hindi", "हिन्दी", "हिंदी"):
            return event
        rows = self.db.execute("SELECT wamid,payload FROM outbox WHERE status='sent'").fetchall()
        known_title = False
        for row in rows:
            payload = json.loads(row["payload"])
            for button in [*payload.get("buttons", []), *payload.get("rows", [])]:
                if text == button["title"]:
                    known_title = True
                    if context and context == row["wamid"]:
                        return {**event, "reply_id": button["id"],
                                "verified_reply_id": button["id"], "message_type": "interactive"}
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
                "messages": counts, "deadline": self.get("deadline"),
                "classification": handoff_summary(state)}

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
                not trigger_text_allowed(self.cfg, trigger.content)):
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
            payload = message_payload(self.cfg["recipient"], message, self.cfg.get("media_assets"))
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
            buttons = [*message.get("buttons", []), *message.get("rows", [])]
            body = message["body"] + ("\n\n" + " | ".join(b["title"] for b in buttons) if buttons else "")
            if message.get("kind") == "cta":
                body += f"\n[{message['button_text']}] {message['url']}"
            elif message.get("kind") == "image":
                body += "\n[Process illustration]"
            body += f"\n[Founder qualification preview: {run_id}]"
            await _log_and_broadcast(db, WhatsAppService(), conv, customer, body, wa_message_id=wamid)

    async def record_handoff(self, state):
        """Append a private note for this founder test only; never a WA send."""
        from sqlalchemy import select
        from app.core.database import async_session_maker
        from app.models import Brand, Channel, Conversation, Customer
        async with async_session_maker() as db:
            conv = (await db.execute(select(Conversation).where(
                Conversation.id == UUID(self.cfg["conversation_id"])).with_for_update())).scalar_one_or_none()
            channel = await db.get(Channel, UUID(self.cfg["channel_id"]))
            if not conv or not channel:
                raise PreviewError("Handoff binding missing")
            customer = (await db.execute(select(Customer).where(Customer.id == conv.customer_id).with_for_update())).scalar_one()
            brand = await db.get(Brand, channel.brand_id)
            validate_binding(self.cfg, {"recipient": customer.phone,
                "conversation_id": str(conv.id), "channel_id": str(conv.channel_id),
                "brand": brand.slug if brand else None, "active": channel.is_active,
                "channel_type": channel.channel_type.value,
                "brand_consistent": conv.brand_id == channel.brand_id})
            marker = f"[Private flow test {state['run_id']}: handoff]"
            if marker not in (customer.notes or ""):
                summary = handoff_summary(state)
                lines = [marker, "Test only — not a real sales lead.",
                    f"Route: {summary['queue']}; reason: {summary['handoff_reason']}.",
                    f"Language: {summary['language']}; stage: {summary['stage']}; readiness: {summary['readiness']}.",
                    f"Service: {summary['service']}; design recorded: {summary['design_recorded']}; blocker: {summary['blocker']}.",
                    f"Price shown: {summary['quote_shown'] or 'unknown'}; acceptance: {summary['price_accepted']}. Payment not verified.",
                    "Review the preceding conversation for the exact customer question. Automation has yielded."]
                customer.notes = ((customer.notes or "").rstrip() + "\n\n" + "\n".join(lines)).lstrip()
                conv.needs_attention = True
                test_tag = "preview_" + summary["stage"]
                conv.tags = list(dict.fromkeys([*(conv.tags or []), test_tag]))
                await db.commit()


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
        count = store.db.execute("SELECT count(*) FROM outbox WHERE id > ? AND status IN ('sent','attempted','unknown','abandoned_unknown')",
                                (store.get("run_start_outbox_id", 0),)).fetchone()[0]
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
        except Exception as error:
            with store.db:
                store.db.execute("UPDATE outbox SET status='unknown' WHERE id=?", (row["id"],))
                # Never save exception text: HTTP exceptions can contain credentials.
                store.put("last_send_error", {"outbox_id": row["id"], "type": type(error).__name__})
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
    max_trigger_age = 23 * 3600 if cfg.get("operator_enrolled") is True else 3600
    if trigger_at is None or not 0 <= now() - trigger_at <= max_trigger_age:
        raise PreviewError("Private test needs an eligible inbound trigger")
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
            state = store.get("state")
            if (store.get("status") == "running" and state.get("owner") == "human"
                    and state.get("stage") in {"human_requested", "ready_order", "payment_support", "order_support", "needs_advice"}
                    and store.get("handoff_recorded") != state["run_id"]):
                try:
                    await adapter.record_handoff(state)
                    with store.db:
                        store.put("handoff_recorded", state["run_id"])
                except Exception:
                    store.halt("handoff_note_failed")
                    break
            await sleep(2)
    except BaseException:
        store.halt("interrupted")
        raise
