"""
Set up WhatsApp payment approval: the approver's ADMIN agent and the config block.

  docker exec carboncraft_backend python scripts/setup_payment_approver.py \
      --name "Father" --phone +919876543210 --mode shadow

Reuses payment-approver@carboncraft.internal if it exists. Its password is random and
discarded, so nobody can log in as it; it only names the approver on verified payments.
Config is written with an atomic jsonb_set under the settings row lock. last_inbound_at
is kept unless the phone number changes.
"""
import argparse
import asyncio
import json
import re
import secrets
import sys
from datetime import datetime, timezone

from sqlalchemy import select, text

from app.core.database import async_session_maker
from app.models import Agent, AgentRole
from app.models.settings import SystemSettings
from app.services.auth_service import auth_service
from app.utils.phone import normalize_whatsapp_id

EMAIL = "payment-approver@carboncraft.internal"
DEFAULT_SINCE = "2026-10-27T18:30:00+00:00"
DEFAULTS = {"hours_ist": [8, 22], "resend_minutes": 180, "max_asks": 2, "later_minutes": 120, "max_later": 3}


async def main(args):
    try:
        phone = normalize_whatsapp_id(re.sub(r"[ ()\-]", "", args.phone))
        since = datetime.fromisoformat(args.since)
    except ValueError:
        print("FAILED phone must be E.164 (e.g. +919876543210) and --since an ISO timestamp")
        return 2
    since = since if since.tzinfo else since.replace(tzinfo=timezone.utc)
    async with async_session_maker() as db:
        current = await db.scalar(select(SystemSettings.customer_pilot).where(SystemSettings.id == 1).with_for_update())
        if not isinstance(current, dict):
            print("FAILED settings row has no customer_pilot config")
            return 1
        agent = await db.scalar(select(Agent).where(Agent.email == EMAIL))
        if agent is None:
            agent = Agent(email=EMAIL, password_hash=auth_service.hash_password(secrets.token_urlsafe(48)), name=args.name)
            db.add(agent)
        agent.name, agent.role, agent.is_active = args.name, AgentRole.ADMIN, True
        await db.flush()
        block = dict(current.get("payment_approval") or {})
        if block.get("approver_phone") != phone:
            block.pop("last_inbound_at", None)
        block = {**DEFAULTS, **block, "mode": args.mode, "approver_phone": phone, "approver_name": args.name,
                 "approver_agent_id": str(agent.id), "since": since.isoformat()}
        await db.execute(text("UPDATE system_settings SET customer_pilot = jsonb_set(COALESCE(customer_pilot, '{}'::jsonb), "
            "'{payment_approval}', CAST(:v AS jsonb), true) WHERE id = 1"), {"v": json.dumps(block)})
        await db.commit()
        if not current.get("channel_id"):
            print("WARNING customer_pilot.channel_id is not set; nothing can be sent")
    print(f"mode={args.mode} approver=...{phone[-4:]}")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", required=True)
    parser.add_argument("--phone", required=True, help="E.164, e.g. +919876543210")
    parser.add_argument("--mode", required=True, choices=["off", "shadow", "live"])
    parser.add_argument("--since", default=DEFAULT_SINCE)
    sys.exit(asyncio.run(main(parser.parse_args())))
