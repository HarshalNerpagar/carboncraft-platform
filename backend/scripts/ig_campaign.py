"""
cs-campaign: register ContentStudio reels as IG Lead Bridge campaigns.

Runs inside the backend container (the root-only wrapper /opt/carboncraft/scripts/cs-campaign
does `docker exec`). Prints exactly one JSON object; exit code 0 = ok, 2 = refused, 1 = error.

  register --media ID --keyword PHOTO --design "Billionaires Club" [--slug S] [--posted-at ISO]
           [--trial] [--catch-up-hours 48]
           [--fact "<one line about the design>"] [--aliases foto,fotos] [--image PATH|-]
  deactivate --media ID
  list

--fact     what the design looks like, one plain line (max 120 chars; no prices, amounts, links or promises).
           Said in the keyword DM. --fact "" removes it.
--aliases  extra words that mean the keyword (typos, other spellings), comma separated. --aliases "" clears.
--image    a JPEG/PNG of OUR card design (landscape or square, at least 600x300), NEVER a reel frame.
           PATH must be readable where this script runs (inside the container); "-" reads the bytes from
           stdin, which is what the host wrapper does with a host path. Stored on the uploads volume and
           served at /w/card/<design-slug>.jpg. Re-registering the same --media updates fact, aliases and image;
           leaving an option out keeps the stored value.
"""
import argparse
import asyncio
import json
import sys
from datetime import timedelta

sys.path.insert(0, "/app")


MAX_IMAGE_BYTES = 8_000_000


def _read_image(arg):
    """Bytes of --image (a path, or - for stdin); None when the option was not given."""
    from app.services.ig_bridge_campaigns import CampaignError
    if arg is None:
        return None
    try:
        if arg == "-":
            raw = sys.stdin.buffer.read(MAX_IMAGE_BYTES + 1)
        else:
            with open(arg, "rb") as fh:
                raw = fh.read(MAX_IMAGE_BYTES + 1)
    except OSError:
        raise CampaignError("image file could not be read (a path must exist inside the container; use - for stdin)")
    if not raw or len(raw) > MAX_IMAGE_BYTES:
        raise CampaignError("image must be a JPEG or PNG of at most 8 MB")
    return raw


async def run(args) -> dict:
    from app.core.database import async_session_maker
    from app.services import ig_bridge_campaigns as C
    async with async_session_maker() as db:
        if args.cmd == "register":
            return await C.register(db, media_id=args.media, keyword=args.keyword, design=args.design,
                                    slug=args.slug, posted_at=args.posted_at, trial=args.trial,
                                    actor="contentstudio", catch_up=timedelta(hours=args.catch_up_hours),
                                    fact=args.fact, aliases=args.aliases, image=_read_image(args.image))
        if args.cmd == "deactivate":
            return await C.deactivate(db, args.media)
        return await C.list_campaigns(db)


def main() -> int:
    p = argparse.ArgumentParser(prog="cs-campaign")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("register")
    r.add_argument("--media", required=True)
    r.add_argument("--keyword", required=True)
    r.add_argument("--design", required=True)
    r.add_argument("--slug")
    r.add_argument("--posted-at")
    r.add_argument("--trial", action="store_true")
    r.add_argument("--catch-up-hours", type=float, default=48)
    r.add_argument("--fact", default=None)
    r.add_argument("--aliases", default=None)
    r.add_argument("--image", default=None)
    d = sub.add_parser("deactivate")
    d.add_argument("--media", required=True)
    sub.add_parser("list")
    args = p.parse_args()
    import contextlib
    real_stdout = sys.stdout
    with contextlib.redirect_stdout(sys.stderr):  # app logs go to stderr; stdout is only the JSON
        out, code = _run_safely(args)
    print(json.dumps(out, ensure_ascii=False, default=str), file=real_stdout)
    return code


def _run_safely(args):
    from app.services.ig_bridge_campaigns import CampaignError
    try:
        return asyncio.run(run(args)), 0
    except CampaignError as e:
        return {"ok": False, "error": str(e)}, 2
    except Exception as e:  # never a traceback (or a token) on stdout
        return {"ok": False, "error": f"{type(e).__name__}: {str(e)[:200]}"}, 1


if __name__ == "__main__":
    sys.exit(main())
