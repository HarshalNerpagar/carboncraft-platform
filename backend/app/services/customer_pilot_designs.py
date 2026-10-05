"""Asynchronous concept previews with same-chat references and durable delivery."""
import base64
import hmac
import re
from io import BytesIO
from datetime import timedelta
from uuid import UUID, uuid4

from fastapi import HTTPException
import httpx
from PIL import Image
from sqlalchemy import select, update

from app.models import Message, MessageType
from app.models.customer_pilot import PilotDesignJob as Job, PilotRun as Run, PilotOutbound as Outbound, PilotTask as Task
from app.models.conversation import ConversationStatus
from app.services import customer_pilot as pilot
from app.services.customer_pilot_media import UPLOADS

ACTIVE = ("queued", "running", "ready")
RETRYABLE = {'design_visual_review_failed', 'design_timeout', 'design_generation_failed',
    'design_connection', 'design_review_failed', 'design_lease_expired', 'design_worker_failed'}


async def bind_request(db, conv, run, request):
    """Bind actual same-chat images, including old queued briefs with exact IDs.

    Never guess a portrait from the latest photo or retrieve another customer's
    file. New workers choose structured IDs; exact IDs in legacy briefs retain
    their meaning across deployment.
    """
    ids = list(request.reference_message_ids)
    if not ids:
        ids = list(dict.fromkeys(re.findall(
            r'\b[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\b', request.brief)))
    if len(ids) > 3:
        raise ValueError('design_reference_limit')
    for identifier in ids:
        message = await db.scalar(select(Message).where(Message.id == UUID(str(identifier)),
            Message.conversation_id == conv.id))
        if not message or message.message_type not in {MessageType.IMAGE, MessageType.DOCUMENT, MessageType.STICKER} or not message.media_url:
            raise ValueError('design_reference_not_in_chat')
    # Explicit labelled references without IDs cannot be turned into a made-up
    # portrait. Inference recovery asks the model to use the visible bindings.
    if not ids and re.search(r'\bimage_\d+\b', request.brief):
        raise ValueError('design_reference_ids_missing')
    return type(request).model_validate({**request.model_dump(mode='json'),
        'reference_message_ids': [str(x) for x in ids]})


def execution(source):
    return dict((source.proposal or {}).get('_design_execution') or {})


def save_execution(source, value):
    source.proposal = {**(source.proposal or {}), '_design_execution': value}


async def cancel(db, session, reason):
    await db.execute(update(Job).where(Job.session_id == session.id, Job.status.in_((*ACTIVE, 'failure_notice_pending')))
        .values(status="cancelled", error=reason, lease_token=None))


async def enqueue(db, session, run, request):
    # A second proposal for the same active brief does not consume another image.
    current = await db.scalar(select(Job).where(Job.session_id == session.id, Job.status.in_(ACTIVE))
        .order_by(Job.created_at.desc()).limit(1))
    if current and current.brief == request.brief and current.finish_id == request.finish_id:
        previous = await db.get(Run, current.run_id)
        before = (previous.proposal or {}).get('design_request') or {}
        if (before.get('reference_message_ids', []) == request.reference_message_ids
            and before.get('mockup_layout', 'front_back') == request.mockup_layout):
            return
    await cancel(db, session, "design_replaced")
    db.add(Job(id=uuid4(), session_id=session.id, run_id=run.id, status="queued",
        brief=request.brief, finish_id=request.finish_id))


async def context(db, session, cfg):
    jobs = (await db.scalars(select(Job).where(Job.session_id == session.id,
        Job.created_at >= pilot.context_start(cfg, session)).order_by(Job.created_at.desc()).limit(2))).all()
    result = []
    for job in jobs:
        source = await db.get(Run, job.run_id)
        state = execution(source)
        failures = state.get('failures') or []
        result.append({"brief": job.brief, "finish_id": job.finish_id,
            "status": 'failed' if job.status == 'failure_notice_pending' else job.status,
            "error": job.error, "job_id": str(job.id),
            "attempts": state.get('attempts', 0),
            "correction_issues": (failures[-1].get('review') or {}).get('issues', []) if failures and job.error else []})
    return result


async def allowed(db, cfg, conv, session, job):
    return (cfg.get("design_generation_enabled") is True and session.owner == "pilot"
        and session.status == "active" and conv.status != ConversationStatus.CLOSED
        and job.created_at >= pilot.context_start(cfg, session)
        and session.last_inbound_at and session.last_inbound_at > pilot.now() - timedelta(hours=23)
        and await pilot.scoped(db, cfg, conv))


async def fail_locked(db, conv, session, job, code, *, review=None):
    source = await db.get(Run, job.run_id)
    state = execution(source)
    failures = list(state.get('failures', []))[-1:]
    failures.append({'code': code, 'at': pilot.now().isoformat(), 'review': review})
    state.update(failures=failures, attempts=max(1, state.get('attempts', 1)))
    job.error, job.lease_token = code, None
    if code in RETRYABLE and state['attempts'] < 2:
        job.status = 'queued'
        state['retry_at'] = (pilot.now() + timedelta(seconds=15)).isoformat()
        save_execution(source, state)
        return
    job.status = 'failure_notice_pending'
    save_execution(source, {**state, 'retry_at': None})
    conv.needs_attention = True
    from app.services.customer_pilot_tasks import record_task
    await record_task(db, session, source, kind="design_review",
        title="Recover requested design preview",
        summary="Preview generation failed (" + code[:80] + "). This is not a finding that the design cannot be made. "
        "Continue normal design/quote help; do not claim the requested preview is ready. Brief: " + job.brief)


async def claim(db):
    cfg = await pilot.config(db)
    candidates = (await db.execute(select(Job.id, Job.session_id).where(Job.status.in_((*ACTIVE, "sending", 'failure_notice_pending')))
        .order_by(Job.created_at).limit(20))).all()
    for jid, sid in candidates:
        await db.commit()
        conv, session = await pilot.lock_session(db, sid)
        job = await db.get(Job, jid, populate_existing=True)
        if job.status not in (*ACTIVE, "sending", 'failure_notice_pending'):
            continue
        if job.status == "sending":
            delivery = await db.get(Run, job.delivery_run_id)
            if delivery.status in {"sent", "cancelled", "failed", "unknown"}:
                job.status = ('failed' if (delivery.proposal or {}).get('_design_failure_notice')
                    and delivery.status == 'sent' else delivery.status)
            elif delivery.status == 'sending':
                await db.commit()
                await pilot.dispatch(db, delivery.id)
                return None
            continue
        from app.services.customer_pilot_staff_control import dispatch_pending
        if await dispatch_pending(db, session):
            continue
        if not await allowed(db, cfg, conv, session, job):
            job.status, job.lease_token = "cancelled", None
            continue
        if job.status == "running":
            if job.leased_until < pilot.now():
                await fail_locked(db, conv, session, job, "design_lease_expired")
            continue
        source = await db.get(Run, job.run_id)
        if source.status in {"cancelled", "failed", "unknown"}:
            job.status = "cancelled"
            continue
        if source.status != "sent":
            continue
        if job.status in {'ready', 'failure_notice_pending'}:
            # New questions may arrive during image generation. Answer them first,
            # then deliver the image without replacing their chat run or memory.
            busy = await db.scalar(select(Run.id).where(Run.session_id == sid,
                Run.status.in_(["queued", "running", "sending"])).limit(1))
            if busy:
                continue
            ack = await db.scalar(select(Message).join(Outbound, Message.whatsapp_message_id == Outbound.provider_id)
                .where(Outbound.run_id == source.id, Outbound.status == "sent",
                    Message.conversation_id == conv.id, Outbound.payload["type"].astext == "text")
                .order_by(Outbound.ordinal).limit(1))
            if not ack:
                job.status, job.error = 'failed', 'design_ack_missing'
                continue
            failure_notice = job.status == 'failure_notice_pending'
            delivery = Run(id=uuid4(), session_id=sid, message_id=ack.id, revision=session.revision,
                status="sending", leased_until=pilot.now() + timedelta(seconds=180),
                proposal={"_source": "design_preview", "request_human": False,
                    '_design_job_id': str(job.id), '_design_failure_notice': failure_notice})
            db.add(delivery)
            await db.flush()
            payload = (pilot.reply_payload(
                "Your preview needs a correction before I can share it. I’ve saved the request for our team; "
                "you don’t need to send the photo or details again.", []) if failure_notice else
                {"_local_media": job.filename, "type": "image", "image": {
                    "caption": "🎨 *Your customised design: preview*\n\nGenerated concept for your metal card. We prepare the final layout for your approval before engraving."}})
            db.add(Outbound(id=uuid4(), run_id=delivery.id, ordinal=0, status="pending", payload=payload))
            job.status, job.delivery_run_id = "sending", delivery.id
            await db.commit()
            await pilot.dispatch(db, delivery.id)
            return None
        state = execution(source)
        from datetime import datetime
        if state.get('retry_at') and datetime.fromisoformat(state['retry_at']) > pilot.now():
            continue
        try:
            from app.services.customer_pilot_design_context import PrivateDesignRequest, resolve_references
            request = PrivateDesignRequest.model_validate({
                **((source.proposal or {}).get('design_request') or {}),
                'brief': job.brief, 'finish_id': job.finish_id})
            request = await bind_request(db, conv, source, request)
            references = await resolve_references(db, conv, session, request)
        except (ValueError, OSError, HTTPException, httpx.HTTPError, Image.DecompressionBombError, Image.DecompressionBombWarning):
            await fail_locked(db, conv, session, job, 'design_reference_unavailable')
            continue
        state.update(attempts=state.get('attempts', 0) + 1, retry_at=None,
            references=[{k: r[k] for k in ('source_id', 'source_kind', 'sha256', 'width', 'height')} for r in references])
        save_execution(source, state)
        job.status, job.lease_token = "running", uuid4().hex
        job.leased_until = pilot.now() + timedelta(seconds=480)
        await db.commit()
        return {"id": str(job.id), "lease_token": job.lease_token, "brief": job.brief,
            "finish_id": job.finish_id, "model": "gpt-6-astra", 'references': references,
            'attempt': state['attempts'],
            'mockup_layout': request.mockup_layout, 'output_kind': 'mockup',
            'repair_feedback': (state.get('failures', [{}])[-1].get('review') or {}).get('issues', [])}
    await db.commit()
    return None


async def leased(db, jid, token):
    initial = await db.get(Job, jid)
    if not initial:
        raise HTTPException(404, "Preview job missing")
    conv, session = await pilot.lock_session(db, initial.session_id)
    job = await db.get(Job, jid, populate_existing=True)
    if (job.status != "running" or not job.lease_token or not hmac.compare_digest(job.lease_token, token)
        or job.leased_until < pilot.now()):
        raise HTTPException(409, "Preview job superseded")
    if not await allowed(db, await pilot.config(db), conv, session, job):
        job.status, job.lease_token = "cancelled", None
        await db.commit()
        raise HTTPException(409, "Preview job superseded")
    return conv, session, job


def validated_png(encoded):
    try:
        raw = base64.b64decode(encoded, validate=True)
        if not 0 < len(raw) <= 5_000_000:
            raise ValueError()
        with Image.open(BytesIO(raw)) as image:
            if image.format not in {"PNG", "JPEG"} or not (256 <= image.width <= 4096 and 256 <= image.height <= 4096):
                raise ValueError()
            image.load()
            out = BytesIO()
            image.convert("RGB").save(out, format="PNG")
        result = out.getvalue()
        if len(result) > 5_000_000:
            raise ValueError()
        return result
    except Exception:
        raise HTTPException(422, "Invalid preview image") from None


async def complete(db, jid, token, encoded, *, visual_review=None):
    conv, session, job = await leased(db, jid, token)
    content = validated_png(encoded)
    if visual_review and (visual_review.get('matches_request') is False or visual_review.get('severity') == 'reject'):
        await fail_locked(db, conv, session, job, 'design_visual_review_failed', review=visual_review)
        await db.commit()
        return {'status': 'retry_queued' if job.status == 'queued' else 'failed'}
    UPLOADS.mkdir(exist_ok=True)
    filename = "pilot-preview-" + uuid4().hex + ".png"
    (UPLOADS / filename).write_bytes(content)
    job.status, job.filename, job.lease_token = "ready", filename, None
    job.error = None  # Previous failures remain in the run's execution history.
    if visual_review:
        source = await db.get(Run, job.run_id)
        source.proposal = {**(source.proposal or {}), '_design_visual_review': visual_review}
    await db.commit()
    return {"status": "ready"}


async def fail(db, jid, token, code):
    conv, session, job = await leased(db, jid, token)
    await fail_locked(db, conv, session, job, code)
    await db.commit()
    return {"status": 'retry_queued' if job.status == 'queued' else 'failed'}
