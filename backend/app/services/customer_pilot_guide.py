"""Mira's tracked order-guide cards: the founder's 11:25 video and its chapters.

Every send is an interactive link card with its own signed, customer-free URL
(`greeting_click_tracking`), so the inbox can show a tapped / not tapped badge and
the weekly review can count opens per brain. A tap is an estimated open of the
link, never proof that anyone watched. Nothing here is model-controlled text.
"""
import asyncio
from datetime import datetime, timezone
from uuid import uuid4

import structlog
from sqlalchemy import func, select

from app.models.customer_pilot import PilotOutbound as Outbound, PilotRun as Run
from app.models.website_event import WebsiteEvent
from app.services.greeting_click_tracking import (
    BRAND_ID, CAMPAIGN, REQUEST_EVENT, create_tracking_url, record_greeting_sent, token_from_url,
)
from app.services.message_link_tracking import marker_for
from app.services.order_guide_chapters import CHAPTERS, THUMBNAIL_URL, stamp

logger = structlog.get_logger(__name__)

GUIDE = 'order_guide'
CHAPTER_KEYS = tuple(CHAPTERS)
GUIDE_KEYS = (GUIDE, *CHAPTER_KEYS)
GUIDE_BODY = ("\U0001F3A5 *How to order your card*\n\n"
              "Our founder explains the whole process, from choosing a design to delivery.")
GUIDE_BUTTON = 'Watch video'
CHAPTER_BUTTON = 'Watch this part'
CHAPTER_NOTE = "From our founder's order guide."


def tracked_payload(key, *, run_id=None):
    """A fresh card for one send: a new run id gives it its own signed URL and click identity."""
    if key not in GUIDE_KEYS:
        raise ValueError('Unknown approved resource')
    identity = str(run_id or uuid4())
    kind = 'video' if key == GUIDE else key
    url = create_tracking_url(preview=False, run_id=identity, kind=kind)
    if key == GUIDE:
        body, button = GUIDE_BODY, GUIDE_BUTTON
    else:
        start, title = CHAPTERS[key]
        body, button = f"\U0001F3A5 *{title}* ({stamp(start)})\n{CHAPTER_NOTE}", CHAPTER_BUTTON
    interactive = {'type': 'cta_url'}
    if key == GUIDE:
        interactive['header'] = {'type': 'image', 'image': {'link': THUMBNAIL_URL}}
    interactive['body'] = {'text': body}
    interactive['action'] = {'name': 'cta_url', 'parameters': {'display_text': button, 'url': url}}
    # _track and _log_suffix are private: dispatch never sends underscore keys to Meta.
    return {'_resource': key, '_track': {'kind': kind, 'run_id': identity},
        '_log_suffix': marker_for(identity, kind), 'type': 'interactive', 'interactive': interactive}


# Fire-and-forget bookkeeping must be referenced or the loop may drop it half way.
_background = set()


async def _record_sent(url, wamid):
    try:
        await record_greeting_sent(token_from_url(url), message_id=wamid)
    except Exception as exc:  # analytics never touch the customer's turn
        logger.warning('guide_sent_record_failed', error_type=type(exc).__name__)


def note_sent(payload, wamid):
    """After the provider accepted and the message row committed: record the send without waiting for it."""
    try:
        if not (payload.get('_track') and wamid):
            return
        url = payload['interactive']['action']['parameters']['url']
        task = asyncio.get_running_loop().create_task(_record_sent(url, wamid))
        _background.add(task)
        task.add_done_callback(_background.discard)
    except Exception as exc:
        logger.warning('guide_sent_record_failed', error_type=type(exc).__name__)


async def drain():
    """Tests and shutdown: wait for the pending bookkeeping."""
    while _background:
        await asyncio.gather(*list(_background), return_exceptions=True)


async def _opens(db, hexes):
    """First estimated-human open per link identity, in one indexed query on session_id."""
    if not hexes:
        return {}
    rows = (await db.execute(select(WebsiteEvent.session_id, func.min(WebsiteEvent.created_at)).where(
        WebsiteEvent.session_id.in_(hexes), WebsiteEvent.brand_id == BRAND_ID,
        WebsiteEvent.utm_campaign == CAMPAIGN, WebsiteEvent.event == REQUEST_EVENT,
        WebsiteEvent.meta['classification'].as_string() == 'estimated_human')
        .group_by(WebsiteEvent.session_id))).all()
    return {sid: first for sid, first in rows}


async def context(db, session, cutoff, *, at=None):
    """Compact guide state for the owner brain, or None. Never raises: a failure only omits the field."""
    try:
        async with db.begin_nested():
            at = at or datetime.now(timezone.utc)
            rows = (await db.execute(select(Outbound.payload['_resource'].astext, Outbound.payload['_track']['run_id'].astext,
                Outbound.created_at).join(Run, Run.id == Outbound.run_id).where(
                Run.session_id == session.id, Run.created_at >= cutoff, Outbound.status == 'sent',
                Outbound.payload['_resource'].astext.in_(GUIDE_KEYS)).order_by(Outbound.created_at))).all()
            hexes = {run_id.replace('-', '') for _, run_id, _ in rows if run_id}
            opened = await _opens(db, hexes)
        state = {'sent': False}
        chapters = []
        for key, run_id, created in rows:
            first = opened.get((run_id or '').replace('-', ''))
            fact = {} if not run_id else {'opened': first is not None}
            if key == GUIDE:
                state = {'sent': True, 'sent_hours_ago': round(max((at - created).total_seconds(), 0) / 3600, 1), **fact}
                if first is not None:
                    state['first_opened_minutes_after_send'] = round(max((first - created).total_seconds(), 0) / 60)
            else:
                chapters.append({'id': key, **fact})
        if chapters:
            state['chapters_sent'] = chapters
        return state
    except Exception as exc:
        logger.warning('guide_context_failed', error_type=type(exc).__name__)
        return None
