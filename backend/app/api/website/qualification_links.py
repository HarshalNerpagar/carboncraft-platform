"""Public fixed-destination redirects; no customer information is exposed."""
from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from fastapi.responses import RedirectResponse
from app.services.greeting_click_tracking import classify_request
from app.services.qualification_tracking import DESTINATIONS, record_request, verify_link

router = APIRouter(prefix="/flow-links", tags=["Flow links"])


@router.api_route("/{token}", methods=["GET", "HEAD"])
async def flow_link(token: str, request: Request, background_tasks: BackgroundTasks):
    try:
        session_id, outbox_id, kind = verify_link(token)
    except ValueError:
        raise HTTPException(404, "Link not found") from None
    background_tasks.add_task(record_request, session_id, outbox_id, kind,
                             classify_request(request.method, request.headers))
    return RedirectResponse(DESTINATIONS[kind], status_code=302, headers={
        "Cache-Control": "no-store, max-age=0", "Referrer-Policy": "no-referrer",
        "X-Robots-Tag": "noindex, nofollow"})
