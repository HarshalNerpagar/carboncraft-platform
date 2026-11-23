"""Asynchronous concept previews with same-chat references and durable delivery."""
import base64
import hmac
import re
from io import BytesIO
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from fastapi import HTTPException
import httpx
from PIL import Image
from sqlalchemy import select, update
from sqlalchemy.orm import aliased

from app.models import Message, MessageType, SenderType
from app.models.customer_pilot import PilotDesignJob as Job, PilotRun as Run, PilotOutbound as Outbound, PilotTask as Task
from app.models.conversation import ConversationStatus
from app.services import customer_pilot as pilot
from app.services.customer_pilot_media import UPLOADS

ACTIVE = ("queued", "running", "ready")
RETRYABLE = {'design_visual_review_failed', 'design_timeout', 'design_generation_failed',
    'design_connection', 'design_review_failed', 'design_lease_expired', 'design_worker_failed'}

# Preview studio (system_settings.customer_pilot.design_studio). Absent or false means today's behaviour.
REAL_PHOTO = ('real_photo_laser', 'real_photo_colour')
FACE_WORDS = re.compile(r'\b(?:faces?|facial|likeness|portrait|eyes|nose|jaw|hairstyle)\b', re.I)
# A brief that asks for UV or colour gets the colour photo; anything else is laser. "Gold colour finish" is not an ask.
COLOUR_WORDS = re.compile(r'\buv\b|\bcolou?r(?:ed|ful)\b|natural[- ]colou?rs?|(?:full|true|real|original|actual|vibrant|multi)[- ]?colou?rs?'
    r'|\bin\s+(?:full\s+)?colou?rs?\b|\bwith\s+(?:its\s+|their\s+|the\s+)?(?:natural\s+|original\s+)?colou?rs\b'
    r'|\bcolou?r\s+(?:photo|portrait|print|printing|image|picture|version)\b|\brangee?n\b', re.I)
MEANINGS = {
    'design_source_low_res': 'The face in their photo is too small to look good on a card. Ask for a clearer, closer photo and say why.',
    'design_source_no_face': 'No clear face was found in their photo. Ask for a clear front-facing photo.',
    'design_source_group_photo': 'The real-photo version shows one person and this photo has several. Ask which person, or offer an AI version of the group.',
    'design_photo_unsuitable': 'The photo did not come out clean on the card. Ask for a plain photo of just them, or offer an AI version.',
    'design_studio_failed': 'The image system had a problem and was busy. Say so plainly; offer to try again.',
    'design_reference_unavailable': 'Their photo could not be opened. Ask them to send it again.'}
# Source problems: the same photo again would fail the same way, so a failure with one of these never offers it.
SOURCE_CODES = ('design_source_low_res', 'design_source_no_face', 'design_source_group_photo', 'design_photo_unsuitable')
MEANING_FACE_CHANGED = 'The AI version changed the face, so it was held back.'
MEANING_OTHER = 'The picture did not come out right, or the image system was slow. Say so plainly and offer the next best thing.'


def studio(cfg, name):
    """One preview-studio flag; anything but a literal true is off."""
    section = (cfg or {}).get('design_studio')
    return isinstance(section, dict) and section.get(name) is True


def face_changed(review):
    """The reviewer's own flag, or when it sent none the words of its issues."""
    if not isinstance(review, dict):
        return False
    if isinstance(review.get('face_changed'), bool):
        return review['face_changed']
    return any(FACE_WORDS.search(str(issue)) for issue in review.get('issues') or [])


def proposal_schema(cfg, model=None):
    """The model's schema for a customer turn: with the real-photo render off it is the schema from before the studio."""
    from app.services.customer_pilot_policy import PilotProposal, strip_render
    schema = (model or PilotProposal).model_json_schema()
    return schema if studio(cfg, 'real_photo') else strip_render(schema)


def delivered_real_photo(source):
    """True when the studio's own report says the finished picture is the customer's photo, whatever the flags say now."""
    reports = execution(source).get('render_reports') or []
    return bool(reports and str(reports[-1].get('render', '')).startswith('real_photo'))


def wants_colour(brief):
    return bool(COLOUR_WORDS.search(brief or ''))


def effective_render(cfg, request, state):
    """The render this attempt uses: the ladder's override, else what Mira asked for, each only while its flag is on."""
    override = state.get('render_override')
    if override in REAL_PHOTO and studio(cfg, 'likeness_fallback'):
        return override
    render = (request or {}).get('render') or 'generated'
    return render if render in REAL_PHOTO and studio(cfg, 'real_photo') else 'generated'


def without_unavailable_photo_render(cfg, request):
    """No real-photo render unless the studio is on: the brief already describes the photo, so Mira has no dead end."""
    if request.render != 'generated' and not studio(cfg, 'real_photo'):
        return request.model_copy(update={'render': 'generated'})
    return request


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
            and before.get('mockup_layout', 'front_back') == request.mockup_layout
            and before.get('render', 'generated') == request.render):
            return
    await cancel(db, session, "design_replaced")
    if (run.proposal or {}).get('_design_failure_turn'):
        # A job that a failure turn asked for. If it fails too, its own failure turn cannot ask for another.
        save_execution(run, {**execution(run), 'from_failure_turn': True})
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
        item = {"brief": job.brief, "finish_id": job.finish_id,
            "status": 'failed' if job.status == 'failure_notice_pending' else job.status,
            "error": job.error, "job_id": str(job.id),
            "attempts": state.get('attempts', 0),
            "correction_issues": (failures[-1].get('review') or {}).get('issues', []) if failures and job.error else []}
        if any(studio(cfg, name) for name in ('real_photo', 'likeness_fallback', 'failure_turn')):
            request = (source.proposal or {}).get('design_request') or {}
            item['render'] = effective_render(cfg, request, state)
            item['reference_message_ids'] = list(request.get('reference_message_ids') or [])  # the photo a retry would use
            item['real_photo_available'] = bool(studio(cfg, 'real_photo') and request.get('reference_message_ids')
                and job.error not in SOURCE_CODES)
        if studio(cfg, 'failure_turn') and job.error:
            earlier = [f.get('review') for f in failures if f.get('code') == 'design_visual_review_failed']
            item['meaning'] = MEANINGS.get(job.error) or (MEANING_FACE_CHANGED if any(face_changed(r) for r in earlier)
                else MEANING_OTHER)
        result.append(item)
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
    cfg = await pilot.config(db)
    request = (source.proposal or {}).get('design_request') or {}
    render = effective_render(cfg, request, state)  # what the attempt that just failed used
    entry = {'code': code, 'at': pilot.now().isoformat(), 'review': review}
    if render != 'generated':
        entry['render'] = render
    failures.append(entry)
    state.update(failures=failures, attempts=max(1, state.get('attempts', 1)))
    job.error, job.lease_token = code, None
    if (render == 'generated' and code == 'design_visual_review_failed' and state['attempts'] < 3
        and studio(cfg, 'likeness_fallback') and face_changed(review) and len(request.get('reference_message_ids') or []) == 1):
        # The AI version changed their face: the next attempt is their real photo on the card, and it is the last.
        # Only with exactly one photo; with several, Mira picks one in the failure turn (real_photo_available).
        state['render_override'] = 'real_photo_colour' if wants_colour(job.brief) else 'real_photo_laser'
        job.status = 'queued'
        state['retry_at'] = pilot.now().isoformat()
        save_execution(source, state)
        return
    # A photo job gets one retry, and only when the renderer itself crashed. Source problems are not retried.
    studio_retry = code == 'design_studio_failed' and render != 'generated' and not state.get('render_override')
    if (code in RETRYABLE or studio_retry) and state['attempts'] < 2:
        job.status = 'queued'
        state['retry_at'] = (pilot.now() + timedelta(seconds=15)).isoformat()
        save_execution(source, state)
        return
    job.status = 'failure_notice_pending'
    save_execution(source, {**state, 'retry_at': None})
    conv.needs_attention = True
    from app.services.customer_pilot_tasks import record_task
    summary = ("Preview generation failed (" + code[:80] + "). This is not a finding that the design cannot be made. "
        "Continue normal design/quote help; do not claim the requested preview is ready. Brief: " + job.brief)
    if studio(cfg, 'failure_turn'):
        # Mira tells the customer herself and picks the next step; nobody has this unless a person is assigned.
        summary = ("Preview generation failed (" + code[:80] + "). Mira tells the customer and offers the next step herself; "
            "no person has this unless one is assigned. Do not claim the requested preview is ready. Brief: " + job.brief)
    await record_task(db, session, source, kind="design_review",
        title="Recover requested design preview", summary=summary)


PREVIEW_TURN_DELAY_SECONDS = 20  # let the picture land and be seen before Mira writes
TAKEOVER_REQUEUE_WINDOW = timedelta(hours=1)
# Deploy order: this backend first (it accepts face_changed and render_report; the old one answers 422 to the new
# worker), then the worker (it accepts attempt 3 and the render field), then the flags. Roll back in reverse.
# An old worker refuses attempt 3, so the ladder only reaches it for a job the backend escalated itself.
PHOTO_CAPTION = ("🎨 *Your photo on the card: preview*\n\nThis is your own photo placed on the card, face unchanged. "
    "We prepare the final layout for your approval before we make it.")
FAILURE_NOTICE = ("Your preview needs a correction before I can share it. I\u2019ve saved the request for our team; "
    "you don\u2019t need to send the photo or details again.")
# The owner brain does not promise the team: the task is not pushed to anyone yet, and Mira carries on herself.
OWNER_FAILURE_NOTICE = ("I couldn\u2019t get your preview ready this time. You don\u2019t need to send the photo or "
    "details again, and I\u2019m still here to help with your card.")


async def enqueue_preview_turn(db, cfg, conv, session, delivery):
    """Owner brain: a delivered preview starts a turn, so it ends in a total and one next step.

    Copies the intro run in customer_pilot_onboarding. Skipped when the customer has written since (that message
    has its own run), when another run is active, or when this preview message already has one. A newer message
    cancels it as newer_inbound, which is right.
    """
    from app.services import customer_pilot_brain as brain
    if brain.brain_for(cfg, conv.id, session) != 'owner' or session.owner != 'pilot' or session.status != 'active':
        return False
    message = await db.scalar(select(Message).join(Outbound, Message.whatsapp_message_id == Outbound.provider_id)
        .where(Outbound.run_id == delivery.id, Outbound.status == 'sent', Message.conversation_id == conv.id)
        .order_by(Outbound.ordinal).limit(1))
    if (not message or not session.last_inbound_at
        or await db.scalar(select(Message.id).where(Message.conversation_id == conv.id,
            Message.sender_type == SenderType.CUSTOMER, Message.created_at > message.created_at).limit(1))
        or await db.scalar(select(Run.id).where(Run.session_id == session.id,
            Run.status.in_(['queued', 'running', 'sending'])).limit(1))
        or await db.scalar(select(Run.id).where(Run.message_id == message.id))
        # One preview turn per customer silence, so previews can never chain on their own.
        or await db.scalar(select(Run.id).where(Run.session_id == session.id,
            Run.proposal['_preview_turn'].astext == 'true',
            Run.created_at >= session.last_inbound_at).limit(1))):
        return False
    db.add(Run(id=uuid4(), session_id=session.id, message_id=message.id, revision=session.revision, status='queued',
        proposal={'_preview_turn': True,
            '_turn_due_at': (pilot.now() + timedelta(seconds=PREVIEW_TURN_DELAY_SECONDS)).isoformat()}))
    return True


FAILURE_TURN_DELAY_SECONDS = 5


async def enqueue_failure_turn(db, conv, session, job, source, ack):
    """Flag design_studio.failure_turn: a failed preview starts a Mira turn instead of a fixed notice.

    Same safety as enqueue_preview_turn, and the job ends 'failed' either way. No turn when the customer has written
    since the failure (that message has its own run, which saw the failure in its context) or when this message
    already has a run. One turn per job, so a failure cannot chain on its own; a job that a failure turn asked
    for gets a turn that may not ask for another (_design_failure_chained).

    Returns why: 'queued', 'customer_wrote' or 'not_active' (the job ends 'failed', somebody else has the customer), or
    'run_exists' (the job is left as it was, so claim can still deliver the fixed notice and nobody is left in silence).
    """
    state = execution(source)
    failures = state.get('failures') or []
    try:
        failed_at = datetime.fromisoformat(failures[-1]['at'])
    except (IndexError, KeyError, TypeError, ValueError):
        failed_at = job.created_at
    if session.owner != 'pilot' or session.status != 'active':
        job.status = 'failed'
        return 'not_active'
    if await db.scalar(select(Message.id).where(Message.conversation_id == conv.id,
            Message.sender_type == SenderType.CUSTOMER, Message.created_at > failed_at).limit(1)):
        job.status = 'failed'
        return 'customer_wrote'
    if await db.scalar(select(Run.id).where(Run.message_id == ack.id).limit(1)):
        return 'run_exists'
    job.status = 'failed'
    db.add(Run(id=uuid4(), session_id=session.id, message_id=ack.id, revision=session.revision, status='queued',
        proposal={'_design_failure_turn': str(job.id),
            **({'_design_failure_chained': True} if state.get('from_failure_turn') else {}),
            '_turn_due_at': (pilot.now() + timedelta(seconds=FAILURE_TURN_DELAY_SECONDS)).isoformat()}))
    return 'queued'


async def unused_anchor(db, conv, source):
    """A message of ours that no run is anchored to yet (a run's message is unique), to carry a fixed notice."""
    used = select(Run.message_id)
    return (await db.scalar(select(Message).join(Outbound, Message.whatsapp_message_id == Outbound.provider_id)
            .where(Outbound.run_id == source.id, Outbound.status == 'sent', Message.conversation_id == conv.id,
                Message.id.not_in(used)).order_by(Outbound.ordinal).limit(1))
        or await db.scalar(select(Message).where(Message.conversation_id == conv.id, Message.sender_type != SenderType.CUSTOMER,
            Message.id.not_in(used)).order_by(Message.created_at.desc()).limit(1)))


async def requeue_after_takeover(db, cfg, limit=5):
    """Owner brain: a preview cancelled because a person took over is prepared once, when Mira is back.

    Hooked to the design claim rather than to the hand-back, so ownership code stays untouched. Within the hour,
    with no later preview, and never twice.
    """
    from app.models.customer_pilot import PilotSession
    from app.services import customer_pilot_brain as brain
    later = aliased(Job)
    rows = (await db.execute(select(Job.id, Job.session_id).join(Run, Run.id == Job.run_id)
        .join(PilotSession, PilotSession.id == Job.session_id).where(
            Job.status == 'cancelled', Job.error == 'human_takeover',
            Job.created_at >= pilot.now() - TAKEOVER_REQUEUE_WINDOW,
            PilotSession.owner == 'pilot', PilotSession.status == 'active',
            Run.proposal['_design_execution']['requeued_after_takeover'].astext.is_distinct_from('true'),
            ~select(later.id).where(later.session_id == Job.session_id, later.created_at > Job.created_at).exists())
        .order_by(Job.created_at).limit(limit))).all()
    for jid, sid in rows:
        await db.commit()
        conv, session = await pilot.lock_session(db, sid)
        job = await db.get(Job, jid, populate_existing=True)
        source = await db.get(Run, job.run_id)
        state = execution(source)
        if (job.status != 'cancelled' or job.error != 'human_takeover' or state.get('requeued_after_takeover')
            or session.owner != 'pilot' or session.status != 'active' or brain.brain_for(cfg, conv.id, session) != 'owner'):
            continue
        save_execution(source, {**state, 'requeued_after_takeover': True, 'retry_at': None})
        job.status, job.error, job.lease_token, job.leased_until = 'queued', None, None, None
    await db.commit()


async def claim(db):
    cfg = await pilot.config(db)
    await requeue_after_takeover(db, cfg)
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
                if job.status == 'sent':
                    await enqueue_preview_turn(db, cfg, conv, session, delivery)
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
            if failure_notice and studio(cfg, 'failure_turn'):
                if await enqueue_failure_turn(db, conv, session, job, source, ack) != 'run_exists':
                    continue
                # The ack already has a run, so the turn cannot be anchored there. The customer still hears from us:
                # the fixed notice goes out the old way, on another message of ours.
                ack = await unused_anchor(db, conv, source)
                if not ack:
                    job.status, job.error = 'failed', 'design_ack_missing'
                    continue
            delivery = Run(id=uuid4(), session_id=sid, message_id=ack.id, revision=session.revision,
                status="sending", leased_until=pilot.now() + timedelta(seconds=180),
                proposal={"_source": "design_preview", "request_human": False,
                    '_design_job_id': str(job.id), '_design_failure_notice': failure_notice})
            db.add(delivery)
            await db.flush()
            from app.services import customer_pilot_brain as brain
            payload = (pilot.reply_payload(OWNER_FAILURE_NOTICE if (brain.brain_for(cfg, conv.id, session) == 'owner' or studio(cfg, 'failure_turn'))
                else FAILURE_NOTICE, []) if failure_notice else
                {"_local_media": job.filename, "type": "image", "image": {
                    "caption": PHOTO_CAPTION if delivered_real_photo(source) else
                    "🎨 *Your customised design: preview*\n\nGenerated concept for your metal card. We prepare the final layout for your approval before engraving."}})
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
        render = effective_render(cfg, request.model_dump(mode='json'), state)
        state.update(attempts=state.get('attempts', 0) + 1, retry_at=None,
            references=[{k: r[k] for k in ('source_id', 'source_kind', 'sha256', 'width', 'height')} for r in references])
        # What this attempt was told to make, so a picture that comes back without the studio's report is not trusted.
        state['claimed_render'] = render
        if render == 'generated':
            state.pop('claimed_render')
        state.pop('render_reports', None)  # a caption can only come from this attempt's own report
        save_execution(source, state)
        job.status, job.lease_token = "running", uuid4().hex
        job.leased_until = pilot.now() + timedelta(seconds=480)
        await db.commit()
        if render != 'generated':
            # Their photos, in order, and nothing else: the studio takes the first one with a single clear face.
            references = [r for r in references if r['source_kind'] == 'message'][:3]
        job_payload = {"id": str(job.id), "lease_token": job.lease_token, "brief": job.brief,
            "finish_id": job.finish_id, "model": cfg["model"], 'references': references,
            'attempt': state['attempts'],
            'mockup_layout': request.mockup_layout, 'output_kind': 'mockup',
            'repair_feedback': [] if render != 'generated' else
                (state.get('failures', [{}])[-1].get('review') or {}).get('issues', [])}
        if studio(cfg, 'real_photo') or studio(cfg, 'likeness_fallback'):
            job_payload['render'] = render
        if studio(cfg, 'likeness_fallback'):
            job_payload['likeness_fallback'] = True  # the worker forces a reject on a changed face only then
        return job_payload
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


def designs_claimed_render(source):
    return execution(source).get('claimed_render') or 'generated'


async def complete(db, jid, token, encoded, *, visual_review=None, render_report=None):
    conv, session, job = await leased(db, jid, token)
    content = validated_png(encoded)
    if not render_report and designs_claimed_render(await db.get(Run, job.run_id)) != 'generated':
        # A real-photo picture without the studio's report is not the studio's work.
        await fail_locked(db, conv, session, job, 'design_studio_failed')
        await db.commit()
        return {'status': 'retry_queued' if job.status == 'queued' else 'failed'}
    if render_report:
        # What the studio measured, kept with the other facts about this job. The last three are enough.
        source = await db.get(Run, job.run_id)
        state = execution(source)
        save_execution(source, {**state, 'render_reports': [*(state.get('render_reports') or []), render_report][-3:]})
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
