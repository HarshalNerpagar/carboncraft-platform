"""Ops Board API: /api/v1/ops/* (ARCHITECTURE §6). Telegram Mini App + plain web.

Auth: ops JWT (Bearer; from Telegram initData or a one-time login link) or the existing dashboard JWT (cookie/Bearer).
Reads use read models (queries.py + services/ops/board.py). Writes go ONLY through the engine:
engine.apply / undo / adopt / record, always with source="board". Every error body is {"code", "message"}; the
message is the user-facing text (ApplyResult.message for refused transitions).
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any, Callable, Coroutine, Optional
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.routing import APIRoute
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.ops import OpsFile, OpsOrderEvent, OpsStaff
from app.models.order import Order
from app.services.ops import board
from app.services.ops import config as ops_config
from app.services.ops import engine, queries, stages
from app.services.ops import staff as staff_mod
from app.services.ops.engine import Actor, ApplyResult
from app.services.ops.stages import FOUNDER

logger = structlog.get_logger(__name__)

ADMIN_COOKIE = "carboncraft_token"   # same name as app.api.deps.COOKIE_NAME (the dashboard login cookie)
STATUS_FOR_CODE = {"stale": 409, "forbidden": 403, "not_found": 404, "not_live": 404, "unknown_transition": 422,
                   "wrong_stage": 409, "missing_param": 422, "guard_failed": 422, "undo_expired": 409,
                   "undo_invalid": 409}
PARAM_KEYS = ("reason", "awb", "courier", "cod_amount", "photo_file_id")


class OpsError(Exception):
    """Rendered as {"code", "message", **extra} with `status`."""

    def __init__(self, status: int, code: str, message: str, **extra: Any):
        super().__init__(message)
        self.status, self.code, self.message, self.extra = status, code, message, extra


class _OpsRoute(APIRoute):
    """Turns OpsError and request validation errors into the board's {code, message} JSON and marks every JSON
    answer no-store (order data must not sit in shared caches)."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handler = super().get_route_handler()

        async def wrapped(request: Request) -> Response:
            try:
                response = await handler(request)
            except OpsError as e:
                response = JSONResponse({"code": e.code, "message": e.message, **e.extra}, status_code=e.status)
            except RequestValidationError as e:
                errs = e.errors()
                where = ".".join(str(x) for x in (errs[0].get("loc") or ())[1:]) if errs else ""
                response = JSONResponse({"code": "invalid", "message": f"Check {where or 'the form'} and try again"},
                                        status_code=422)
            if not isinstance(response, FileResponse):
                response.headers.setdefault("Cache-Control", "no-store")
            return response

        return wrapped


router = APIRouter(prefix="/api/v1/ops", tags=["ops-board"], route_class=_OpsRoute)


# ---------------------------------------------------------------- auth
def _bearer(request: Request) -> Optional[str]:
    h = request.headers.get("authorization") or ""
    return h[7:].strip() if h[:7].lower() == "bearer " else None


async def _principal_or_none(request: Request, db: AsyncSession) -> Optional[board.Principal]:
    bearer = _bearer(request)
    if bearer:
        claims = board.decode_token(bearer)
        if claims is not None:
            try:
                staff = await db.get(OpsStaff, UUID(str(claims["sub"])))
            except ValueError:
                staff = None
            if staff is None or not staff.active:
                raise OpsError(401, "signed_out", "Your board access was removed. Ask the founder")
            return board.Principal(staff=staff, via=str(claims.get("via") or "telegram"))
    token = request.cookies.get(ADMIN_COOKIE) or bearer
    if not token:
        return None
    from app.services.auth_service import auth_service
    payload = auth_service.verify_token(token)
    if not payload or not payload.get("sub"):
        return None
    try:
        agent = await auth_service.get_agent_by_id(db, UUID(str(payload["sub"])))
    except ValueError:
        return None
    if agent is None or not agent.is_active:
        return None
    staff = await staff_mod.get_by_agent_id(db, agent.id)
    if staff is not None and staff.active:
        return board.Principal(staff=staff, via="admin", agent_id=agent.id)
    return board.Principal(staff=board.ViewerStaff(display_name=agent.name or "Admin"), via="admin", agent_id=agent.id)


async def _gate(db: AsyncSession, roles: Any) -> None:
    """The board is open to the founder always (setup, triage) and to everyone once hub.flags.board is on."""
    hub = await ops_config.hub(db)
    if hub.flag("board") or FOUNDER in set(roles or ()):
        return
    raise OpsError(403, "board_off", "The board isn't switched on yet. Ask the founder")


async def get_principal(request: Request, db: AsyncSession = Depends(get_db)) -> board.Principal:
    p = await _principal_or_none(request, db)
    if p is None:
        raise OpsError(401, "signed_out", "Open the board from Telegram, or use /board for a login link")
    await _gate(db, p.staff.roles)
    if not p.can("view"):
        raise OpsError(403, "forbidden", "Your account can't view the board")
    return p


async def _overrides(db: AsyncSession) -> dict[str, frozenset[str]]:
    return await ops_config.role_overrides(db)


def _need(p: board.Principal, permission: str, overrides: dict[str, frozenset[str]]) -> None:
    if not p.can(permission, overrides):
        raise OpsError(403, "forbidden", staff_mod.denied_message(permission, overrides))


def _need_staff(p: board.Principal) -> OpsStaff:
    if not p.is_staff:
        raise OpsError(403, "forbidden", "Viewers can't change orders. Ask the founder to add you to the team")
    return p.staff


class TelegramAuthIn(BaseModel):
    init_data: str = Field(min_length=1, max_length=8192)


class LinkAuthIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)


async def _session_out(db: AsyncSession, staff: OpsStaff, via: str, **extra: Any) -> dict[str, Any]:
    await _gate(db, staff.roles)
    token, exp = board.issue_token(staff, via)
    p = board.Principal(staff=staff, via=via)
    return {"token": token, "expires_at": exp.isoformat(), "staff": board.describe_principal(p, await _overrides(db)),
            **extra}


@router.post("/auth/telegram")
async def auth_telegram(body: TelegramAuthIn, db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    try:
        init = board.validate_init_data(body.init_data, board.bot_token_from_env())
    except board.InitDataError as e:
        raise OpsError(503 if e.code == "not_configured" else 401, e.code, e.message) from None
    staff = await staff_mod.get_by_telegram_id(db, init.user_id)
    if staff is None:
        hub = await ops_config.hub(db)
        raise OpsError(403, "not_linked", f"Your Telegram account isn't on the team yet. Ask the founder to add you, "
                                          f"then open @{hub.bot_username} again")
    logger.info("ops board sign-in", via="telegram", staff=staff.key)
    return await _session_out(db, staff, "telegram", start_param=init.start_param)


@router.post("/auth/link")
async def auth_link(body: LinkAuthIn, db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    staff = await board.consume_login_link(db, body.token)
    if staff is None:
        raise OpsError(401, "link_invalid", "This login link has expired or was already used. Send /board for a new one")
    logger.info("ops board sign-in", via="link", staff=staff.key)
    return await _session_out(db, staff, "link")


# ---------------------------------------------------------------- reads
@router.get("/me")
async def me(p: board.Principal = Depends(get_principal), db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    hub = await ops_config.hub(db)
    return {"staff": board.describe_principal(p, await _overrides(db)), "stages": board.stage_meta(),
            "hub": {"enabled": hub.enabled, "board": hub.flag("board"), "bot_username": hub.bot_username},
            "server_time": board.utcnow().isoformat()}


@router.get("/summary")
async def summary(p: board.Principal = Depends(get_principal), db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    return await board.summary(db, p, overrides=await _overrides(db))


@router.get("/orders")
async def list_orders(stage: Optional[str] = Query(None, max_length=32), q: Optional[str] = Query(None, max_length=100),
                      mine: bool = False, p: board.Principal = Depends(get_principal),
                      db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    if stage and stage not in stages.ALL_STAGES:
        raise OpsError(422, "invalid", "Unknown stage")
    if q and q.strip():
        return {"items": await board.search_items(db, q.strip(), limit=30), "query": q.strip()}
    if mine:
        return {"items": await board.my_items(db, p)}
    return {"items": await board.live_items(db, stage=stage)}


@router.get("/resolve")
async def resolve(text: str = Query(..., min_length=1, max_length=300), p: board.Principal = Depends(get_principal),
                  db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    """A scanned QR / AWB / typed code → one order number, or candidate matches."""
    return await board.resolve_scan(db, text)


async def _order(db: AsyncSession, order_number: str) -> Order:
    order = await queries.order_by_number(db, order_number[:40])
    if order is None:
        raise OpsError(404, "not_found", f"No order {order_number.upper()[:40]}")
    return order


async def _detail(db: AsyncSession, order: Order, p: board.Principal) -> dict[str, Any]:
    return await board.order_detail(db, order, p, overrides=await _overrides(db))


@router.get("/orders/{order_number}")
async def get_order(order_number: str, p: board.Principal = Depends(get_principal),
                    db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    return await _detail(db, await _order(db, order_number), p)


@router.get("/orders/{order_number}/card-details")
async def card_details(order_number: str, p: board.Principal = Depends(get_principal),
                       db: AsyncSession = Depends(get_db)) -> JSONResponse:
    ov = await _overrides(db)
    _need(p, "card_details", ov)
    staff = _need_staff(p)
    order = await _order(db, order_number)
    if order.card_details_submitted_at is None:
        raise OpsError(404, "no_details", "The customer hasn't sent card details yet")
    out = board.card_details_payload(order)
    await engine.record(db, order.id, "card_details_viewed", Actor.of(staff), source="board",
                        payload={"via": p.via})
    logger.info("ops card details viewed", order=order.order_number, staff=staff.key, source="board")
    return JSONResponse(out, headers={"Cache-Control": "no-store, private"})


@router.get("/files/{file_id}")
async def get_file(file_id: UUID, request: Request, exp: Optional[int] = None, sig: Optional[str] = None,
                   size: Optional[str] = None, db: AsyncSession = Depends(get_db)) -> FileResponse:
    thumb = size == "thumb"
    if not (exp and sig and board.verify_file_signature(file_id, exp, sig, thumb)):
        p = await _principal_or_none(request, db)
        if p is None:
            raise OpsError(401, "signed_out", "Sign in to see this file")
        await _gate(db, p.staff.roles)
        _need(p, "view", await _overrides(db))
    f = await db.get(OpsFile, file_id)
    path = board.local_file(f, thumb=thumb) if f is not None else None
    if f is None or path is None:
        raise OpsError(404, "not_found", "File not found")
    mime = "image/jpeg" if thumb and path.name.endswith(".thumb.jpg") else (f.mime or "application/octet-stream")
    return FileResponse(path, media_type=mime, headers={"Cache-Control": "private, max-age=3600",
                                                        "X-Content-Type-Options": "nosniff",
                                                        "Content-Disposition": "inline"})


# ---------------------------------------------------------------- writes (engine only)
def _clean_params(raw: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k in PARAM_KEYS:
        v = raw.get(k)
        if v is None or v == "":
            continue
        if k == "cod_amount":
            try:
                amt = Decimal(str(v))
            except (InvalidOperation, ValueError):
                raise OpsError(422, "invalid", "COD amount must be a number") from None
            if amt < 0 or amt > Decimal("10000000"):
                raise OpsError(422, "invalid", "COD amount looks wrong")
            out[k] = amt
        else:
            s = " ".join(str(v).split())[:200]
            if k == "awb":
                s = s.replace(" ", "").upper()[:40]
            if s:
                out[k] = s
    return out


def _refused(res: ApplyResult, **extra: Any) -> OpsError:
    return OpsError(STATUS_FOR_CODE.get(res.code, 422), res.code, res.message, **extra)


def _result(res: ApplyResult) -> dict[str, Any]:
    return {"ok": res.ok, "code": res.code, "message": res.message, "transition": res.transition,
            "from_stage": res.from_stage, "to_stage": res.to_stage, "version": res.version, "event_id": res.event_id,
            "undo_until": res.undo_until.isoformat() if res.undo_until else None}


class TransitionIn(BaseModel):
    transition: str = Field(min_length=1, max_length=24)
    params: dict[str, Any] = Field(default_factory=dict)
    expected_version: Optional[int] = None
    note: Optional[str] = Field(None, max_length=1000)


@router.post("/orders/{order_number}/transition")
async def transition(order_number: str, body: TransitionIn, p: board.Principal = Depends(get_principal),
                     db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    staff = _need_staff(p)
    order = await _order(db, order_number)
    params = _clean_params(body.params)
    note = (body.note or "").strip() or None
    res = await engine.apply(db, order.id, body.transition, Actor.of(staff), params=params, source="board",
                             expected_version=body.expected_version, note=note, overrides=await _overrides(db))
    if not res.ok:
        extra = {"order": await _detail(db, order, p)} if res.code in ("stale", "wrong_stage") else {}
        raise _refused(res, **extra)
    return {"ok": True, "message": res.message, "result": _result(res), "order": await _detail(db, order, p)}


class UndoIn(BaseModel):
    event_id: int = Field(gt=0)


@router.post("/orders/{order_number}/undo")
async def undo(order_number: str, body: UndoIn, p: board.Principal = Depends(get_principal),
               db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    staff = _need_staff(p)
    order = await _order(db, order_number)
    ev_order = await db.scalar(select(OpsOrderEvent.order_id).where(OpsOrderEvent.id == body.event_id))
    if ev_order != order.id:
        raise OpsError(404, "undo_invalid", "Nothing to undo on this order")
    res = await engine.undo(db, body.event_id, Actor.of(staff), source="board", overrides=await _overrides(db))
    if not res.ok:
        raise _refused(res)
    return {"ok": True, "message": res.message, "result": _result(res), "order": await _detail(db, order, p)}


class NoteIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


@router.post("/orders/{order_number}/note")
async def note(order_number: str, body: NoteIn, p: board.Principal = Depends(get_principal),
               db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    ov = await _overrides(db)
    _need(p, "note", ov)
    staff = _need_staff(p)
    order = await _order(db, order_number)
    text = body.text.strip()
    if not text:
        raise OpsError(422, "invalid", "Write something first")
    event_id = await engine.record(db, order.id, "note", Actor.of(staff), source="board", note=text)
    return {"ok": True, "message": "Note added", "event_id": event_id, "order": await _detail(db, order, p)}


@router.post("/orders/{order_number}/photo")
async def photo(order_number: str, file: UploadFile = File(...), kind: str = Form("proof_photo"),
                mark_made: bool = Form(False), expected_version: Optional[int] = Form(None),
                p: board.Principal = Depends(get_principal), db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    ov = await _overrides(db)
    _need(p, "photo", ov)
    staff = _need_staff(p)
    if kind not in board.PHOTO_KINDS:
        raise OpsError(422, "invalid", "Unknown photo kind")
    order = await _order(db, order_number)
    data = await file.read(board.MAX_PHOTO_BYTES + 1)
    try:
        mime = board.check_photo(data, file.content_type)
    except board.PhotoRejected as e:
        raise OpsError(e.status, e.code, e.message) from None
    staff_id, order_id = staff.id, order.id
    row, created = await board.store_photo(db, order, staff, data, mime=mime, kind=kind)
    file_id = row.id
    if created:
        await engine.record(db, order_id, "photo", Actor.of(staff), source="board",
                            payload={"file_id": str(file_id), "kind": kind, "bytes": len(data)})
    made: Optional[dict[str, Any]] = None
    if mark_made:
        staff = await db.get(OpsStaff, staff_id) or staff
        res = await engine.apply(db, order_id, "made", Actor.of(staff), params={"photo_file_id": str(file_id)},
                                 source="board", expected_version=expected_version, overrides=ov)
        made = _result(res)
    order = await _order(db, order_number)
    f = await db.get(OpsFile, file_id)
    return {"ok": True, "message": "Photo added" if created else "Photo was already attached",
            "file": board.file_view(f) if f is not None else None, "created": created, "made": made,
            "order": await _detail(db, order, p)}


# ---------------------------------------------------------------- triage (founder / 'setup')
@router.get("/triage")
async def triage(p: board.Principal = Depends(get_principal), db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    _need(p, "setup", await _overrides(db))
    items = await board.triage_candidates(db)
    return {"items": items, "total": len(items)}


class AdoptIn(BaseModel):
    order_number: str = Field(min_length=3, max_length=40)
    stage: Optional[str] = Field(None, max_length=32)


@router.post("/triage/adopt")
async def triage_adopt(body: list[AdoptIn], p: board.Principal = Depends(get_principal),
                       db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    _need(p, "setup", await _overrides(db))
    staff = _need_staff(p)
    staff_id = staff.id
    if len(body) > 100:
        raise OpsError(422, "invalid", "At most 100 orders at a time")
    results = []
    for item in body:
        if item.stage and item.stage not in stages.ALL_STAGES:
            results.append({"order_number": item.order_number, "ok": False, "code": "wrong_stage",
                            "message": "Unknown stage"})
            continue
        order = await queries.order_by_number(db, item.order_number)
        if order is None:
            results.append({"order_number": item.order_number, "ok": False, "code": "not_found",
                            "message": f"No order {item.order_number}"})
            continue
        try:
            res = await engine.adopt(db, order.id, Actor.of(staff), stage=item.stage, source="board")
        except Exception as e:  # noqa: BLE001 - one bad order must not sink the batch (adopt rolled back)
            logger.warning("ops board adopt failed", order=item.order_number, error=type(e).__name__)
            staff = (await db.execute(select(OpsStaff).where(OpsStaff.id == staff_id)
                                      .execution_options(populate_existing=True))).scalar_one()
            results.append({"order_number": item.order_number, "ok": False, "code": "error",
                            "message": "Could not add this order; try again"})
            continue
        results.append({"order_number": res.order_number or item.order_number, "ok": res.ok, "code": res.code,
                        "message": res.message, "stage": res.to_stage})
    done = sum(1 for r in results if r["ok"])
    return {"ok": True, "message": f"Added {done} of {len(results)} to the board", "results": results}


class DismissIn(BaseModel):
    order_numbers: list[str] = Field(min_length=1, max_length=200)


@router.post("/triage/dismiss")
async def triage_dismiss(body: DismissIn, p: board.Principal = Depends(get_principal),
                         db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    _need(p, "setup", await _overrides(db))
    n = await board.dismiss_triage(db, body.order_numbers, by=p.staff.key)
    return {"ok": True, "message": f"Skipped {n}", "count": n}
