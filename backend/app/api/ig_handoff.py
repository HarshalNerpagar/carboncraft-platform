"""Public IG → WhatsApp handoff link: /w/<code> counts the click, then opens WhatsApp."""
import re
from urllib.parse import quote

from fastapi import APIRouter, Depends
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.services import ig_bridge

router = APIRouter(tags=["Instagram handoff"])
_FALLBACK = (f"https://api.whatsapp.com/send?phone={ig_bridge.WA_NUMBER}"
             f"&text={quote('Hi CarbonCraft! I saw you on Instagram and would like the details of your metal cards.')}")


@router.get("/w/{code}", include_in_schema=False)
async def open_whatsapp(code: str, db: AsyncSession = Depends(get_db)):
    url = None
    if re.fullmatch(r"[A-Z0-9]{4,8}", code or ""):
        url = await ig_bridge.record_click(db, code)
    # An unknown or mistyped code still gets the person to WhatsApp.
    return RedirectResponse(url or _FALLBACK, status_code=302, headers={"Cache-Control": "no-store"})
