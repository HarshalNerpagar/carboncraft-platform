"""Founder-only preview: private config binds recipient/channel/conversation.

Prepare never sends. Start runs at most 24 hours and sends only in-window.
No scheduler is created. Do not place config/state inside the source repository.
"""
import argparse
import asyncio
import json
import os
from pathlib import Path

from app.services.qualification_preview import (
    CrmAdapter, PreviewError, PreviewStore, load_config, run_preview,
)


async def main(args):
    os.umask(0o077)
    config_path = Path(args.config).absolute()
    cfg = load_config(config_path)
    state_path = config_path.with_suffix(".sqlite")
    store = PreviewStore(state_path)
    if args.status:
        store.check_config(cfg)
        print(json.dumps(store.status()), flush=True)
        return
    if args.stop:
        store.check_config(cfg)
        store.halt("stopped")
        print(json.dumps(store.status()), flush=True)
        return
    lock = store.lock()
    try:
        adapter = CrmAdapter(cfg)
        await adapter.snapshot(__import__("time").time())  # identity verification only; never sends
        if args.prepare:
            print(json.dumps(store.prepare(cfg)), flush=True)
        elif args.reset:
            print(json.dumps(store.reset(cfg, __import__("time").time())), flush=True)
        else:
            if args.resume:
                store.resume(cfg, __import__("time").time())
            try:
                await run_preview(store, cfg, adapter)
            except BaseException:
                if store.get("status") == "running":
                    store.halt("interrupted")
                raise
            print(json.dumps(store.status()), flush=True)
    finally:
        os.close(lock)
        store.db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, help="Path to owner-only private JSON; never a recipient value")
    action = parser.add_mutually_exclusive_group(required=True)
    for name in ("prepare", "start", "status", "stop", "reset", "resume"):
        action.add_argument(f"--{name}", action="store_true")
    try:
        asyncio.run(main(parser.parse_args()))
    except Exception:
        print(json.dumps({"status": "failed", "reason": "preview_configuration_or_binding_error"}), flush=True)
        raise SystemExit(1)
