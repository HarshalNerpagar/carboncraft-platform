"""Ops Hub Telegram admin CLI (orchestrator only). Runs inside the backend container:

    docker exec -i carboncraft_backend python scripts/ops_telegram.py info
    ... set-webhook --url https://api-dashboard.carboncraft.in/webhooks/telegram [--drop-pending]
    ... delete-webhook [--drop-pending]
    ... commands                      # publish the command menus (needs hub.chat_id for the group menus)
    ... enable | disable              # ops_config.hub.enabled
    ... seed-staff                    # idempotent ops_staff seed
    ... link --key founder --tg 8372390253 --username harshal_nerpagar
    ... set-chat --chat-id -1004398189595

Reads TELEGRAM_OPS_BOT_TOKEN and TELEGRAM_OPS_WEBHOOK_SECRET from the environment. Never prints either.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path
from typing import Any, Optional, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # /app, so `import app` works from scripts/


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ops_telegram", description="Mira Ops Hub Telegram admin")
    sub = p.add_subparsers(dest="cmd", required=True)
    sw = sub.add_parser("set-webhook", help="register the webhook with the secret from env")
    sw.add_argument("--url", required=True)
    sw.add_argument("--drop-pending", action="store_true")
    sw.add_argument("--max-connections", type=int, default=10)
    sub.add_parser("info", help="bot, webhook and hub summary")
    dw = sub.add_parser("delete-webhook")
    dw.add_argument("--drop-pending", action="store_true")
    sub.add_parser("commands", help="publish command menus")
    sub.add_parser("enable", help="hub.enabled = true")
    sub.add_parser("disable", help="hub.enabled = false")
    sub.add_parser("seed-staff", help="insert the seed staff (idempotent)")
    lk = sub.add_parser("link", help="link a Telegram account to a staff key")
    lk.add_argument("--key", required=True)
    lk.add_argument("--tg", required=True, type=int)
    lk.add_argument("--username")
    sc = sub.add_parser("set-chat", help="bind the ops supergroup")
    sc.add_argument("--chat-id", required=True, type=int)
    return p


def validate(args: argparse.Namespace) -> Optional[str]:
    """Error text, or None. Pure (no IO besides env lookups)."""
    if args.cmd == "set-webhook":
        if not args.url.startswith("https://"):
            return "--url must be https://"
        if not os.environ.get("TELEGRAM_OPS_WEBHOOK_SECRET"):
            return "TELEGRAM_OPS_WEBHOOK_SECRET is not set"
        if not 1 <= args.max_connections <= 100:
            return "--max-connections must be 1..100"
    if args.cmd == "set-chat" and args.chat_id >= 0:
        return "--chat-id must be a negative supergroup id (e.g. -100…)"
    if args.cmd == "link" and args.tg <= 0:
        return "--tg must be a positive Telegram user id"
    if args.cmd in ("set-webhook", "info", "delete-webhook", "commands") and not os.environ.get("TELEGRAM_OPS_BOT_TOKEN"):
        return "TELEGRAM_OPS_BOT_TOKEN is not set"
    return None


async def run(args: argparse.Namespace) -> int:
    from app.core.database import async_session_maker
    from app.services.ops import config, staff
    from app.services.ops.telegram.client import TelegramClient, TelegramError, redact
    from app.services.ops.telegram.webhook import ALLOWED_UPDATES

    bot: Optional[TelegramClient] = None
    if args.cmd in ("set-webhook", "info", "delete-webhook", "commands"):
        bot = TelegramClient.from_env()
    try:
        async with async_session_maker() as db:
            if args.cmd == "set-webhook":
                assert bot is not None
                await bot.set_webhook(args.url, secret_token=os.environ["TELEGRAM_OPS_WEBHOOK_SECRET"],
                                      allowed_updates=ALLOWED_UPDATES, max_connections=args.max_connections,
                                      drop_pending_updates=args.drop_pending or None)
                print(f"OK webhook set: {args.url} · updates: {', '.join(ALLOWED_UPDATES)}")
            elif args.cmd == "delete-webhook":
                assert bot is not None
                await bot.call("deleteWebhook", drop_pending_updates=args.drop_pending or None)
                print("OK webhook deleted")
            elif args.cmd == "info":
                assert bot is not None
                me = await bot.get_me()
                info = await bot.get_webhook_info()
                hub = await config.hub(db)
                print(f"bot: @{me.get('username')} (id {me.get('id')})")
                print(f"webhook: {info.get('url') or '(none)'} · pending {info.get('pending_update_count', 0)}"
                      f" · updates {info.get('allowed_updates')}")
                if info.get("last_error_message"):
                    print(f"last webhook error: {redact(info['last_error_message'])}")
                print(f"hub: enabled={hub.enabled} chat_id={hub.chat_id} "
                      f"topics={sum(1 for v in hub.topics.values() if v is not None)}/9")
                linked = [f"{s.key}{'✓' if s.telegram_user_id else '·'}" for s in await staff.list_active(db)]
                print("staff: " + (" ".join(linked) or "(none seeded)"))
            elif args.cmd == "commands":
                assert bot is not None
                from app.services.ops import engine
                from app.services.ops.telegram import dispatcher, setup
                engine.load_plugins()
                dispatcher.register()
                hub = await config.hub(db)
                print("OK commands:", await setup.publish_commands(db, bot, hub.chat_id))
            elif args.cmd in ("enable", "disable"):
                await config.patch(db, "hub", {"enabled": args.cmd == "enable"}, updated_by="cli")
                print(f"OK hub.enabled = {args.cmd == 'enable'} (web/worker caches refresh within 30 s)")
            elif args.cmd == "seed-staff":
                print("OK staff:", [s.key for s in await staff.seed_staff(db)])
            elif args.cmd == "link":
                row = await staff.get_by_key(db, args.key)
                if row is None:
                    print(f"FAILED no staff with key {args.key!r} (run seed-staff first)")
                    return 1
                await staff.link_telegram(db, row, args.tg, args.username)
                print(f"OK linked {row.key} → tg {args.tg}" + (f" (@{args.username})" if args.username else ""))
            elif args.cmd == "set-chat":
                await config.patch(db, "hub", {"chat_id": args.chat_id}, updated_by="cli")
                print(f"OK hub.chat_id = {args.chat_id}")
    except TelegramError as e:
        print(f"FAILED Telegram: {redact(e)}")
        return 1
    except ValueError as e:
        print(f"FAILED {redact(e)}")
        return 1
    finally:
        if bot is not None:
            await bot.aclose()
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    err = validate(args)
    if err:
        print(f"FAILED {err}")
        return 2
    return asyncio.run(run(args))


if __name__ == "__main__":
    sys.exit(main())
