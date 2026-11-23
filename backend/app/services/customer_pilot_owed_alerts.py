"""One WhatsApp alert per owed item, to the person who owes it, with a Done button that closes it.

Staff do not use the dashboard; they work on WhatsApp on their own phones. An owed item (a task
with an owner, see ``customer_pilot_tasks``) is sent once to its owner as the ``owed_item_v1``
utility template: what to do, the customer's WhatsApp number (so it auto-links), the order number
and the due time. One reminder goes out when the item is still open past ``due_at``. Nothing is ever
sent outside team hours, and an item closed on evidence before it is sent is never sent.

Config (database only): ``SystemSettings.customer_pilot['owed_alerts']``::

    {"mode": "live", "hours_ist": [10, 21], "since": "<ISO time>",
     "people": {"sayali": "+91...", "hitesh": "+91...", "piyush": "+91..."},
     "founder_phone": "+91...", "escalate_after_minutes": 120}

The owner 'father' is never alerted directly (payment approval has its own tap flow). His money items
escalate to the founder instead: once ``escalate_after_minutes`` (default 120) have passed and no
approval for that chat's orders is still waiting on his tap. 'founder', and any owner without a number,
fall back to 'sayali'. The founder is reached at ``people.founder`` or, send-only, at ``founder_phone``:
that number is not a staff number (its ordinary messages still reach Mira as a customer's would), only
its Done taps are consumed. State lives in existing task columns: ``notified_at`` is
the first alert, ``escalated_at`` the one reminder. The claim is written before the send, so a
crash can lose an alert but never double-send one (the reminder is the backstop).

The Done tap (button payload ``owed_done:<task id>``) closes the task only when it comes from the
number the alert was routed to. Every message from a number in ``people`` is consumed in
``intercept``: it never creates a customer or conversation and never reaches Mira.
"""
import re
from datetime import timedelta
from uuid import UUID

import structlog
from sqlalchemy import select

from app.core.database import async_session_maker
from app.integrations.whatsapp_client import whatsapp_client_for
from app.models import Channel, Conversation, Customer
from app.models.customer_pilot import PilotTask as Task
from app.models.order import Order
from app.services import customer_pilot as pilot
from app.services import customer_pilot_owed as owed
from app.services.customer_pilot_policy import redact_sensitive_text
from app.models.payment_approval import PaymentApproval as PA
from app.services.customer_pilot_tasks import OPEN
from app.services.payment_approval import _when, flat, stamp
from app.utils.phone import normalize_whatsapp_id

log = structlog.get_logger(__name__)

TEMPLATE = 'owed_item_v1'
PREFIX = 'owed_done:'
BUTTON = 'Done'
DONE_REPLY = '✅ Done'
FALLBACK_PERSON = 'sayali'
SKIPPED_OWNERS = frozenset({'father'})  # payment_review has its own one-tap flow (payment_approval)
ESCALATE_TO = 'founder'  # a skipped owner's items go here instead of to nobody
ESCALATE_AFTER = timedelta(hours=2)  # the approver's own tap flow gets this long first
WAITING_ON_APPROVER = ('queued', 'asked', 'later')  # an approval row still in front of the approver
TEXT_LIMIT = 180
REMIND_GAP = timedelta(minutes=30)  # a reminder is never closer than this to the first alert
MAX_AGE = timedelta(hours=48)  # a never-alerted item older than this is not sent as "new" (no flood on go-live)
MAX_PER_TICK = 5
MAX_ATTEMPTS = 3  # send failures per item per process before it is left alone
HINT_GAP = timedelta(hours=1)
NAME = re.compile(r'^[a-z]{1,19}$')

_backoff_until = None
_failures = {}
_shadow_seen = set()
_hinted = {}


def now():
    return owed.now()


# ---------------------------------------------------------------- people and routing

def _number(value):
    """'+digits' for a valid international number, else None."""
    try:
        return normalize_whatsapp_id(str(value).strip().replace(' ', '')) if value else None
    except (ValueError, TypeError):
        return None


def people_of(c):
    """{name: '+digits'} for every valid entry of owed_alerts.people. Bad entries are ignored."""
    raw = (c or {}).get('people')
    if not isinstance(raw, dict):
        return {}
    people = {}
    for name, value in raw.items():
        number = _number(value)
        if isinstance(name, str) and NAME.match(name.strip().lower()) and number:
            people[name.strip().lower()] = number
    return people


def recipients(c):
    """Everyone an alert can go to: ``people`` plus the founder's send-only ``founder_phone``."""
    people = people_of(c)
    founder = _number((c or {}).get('founder_phone'))
    if founder and ESCALATE_TO not in people:
        people[ESCALATE_TO] = founder
    return people


def route(people, owner):
    """(person, number) an owed item is sent to, or None when it is not sent by this system."""
    owner = (owner or '').strip().lower()
    if not owner:
        return None
    if owner in SKIPPED_OWNERS:
        owner = ESCALATE_TO
    person = owner if owner in people else FALLBACK_PERSON
    return (person, people[person]) if person in people else None


# ---------------------------------------------------------------- what is sent

def what_to_do(task, stage):
    """The task title and the first sentence of its summary, flattened, capped. No history, no run ids."""
    title = flat(redact_sensitive_text(task.title or '')).rstrip('.')
    first = re.split(r'(?<=[.!?])\s|\n', (task.summary or '').split('\nLatest request (run ', 1)[0].strip(), maxsplit=1)[0]
    first = flat(redact_sensitive_text(first))
    text = title if not first or first.casefold().startswith(title.casefold()) else f'{title}. {first}'
    text = text or 'Check this chat and reply to the customer'
    if stage == 'overdue':
        text = 'Overdue: ' + text
    return text if len(text) <= TEXT_LIMIT else text[:TEXT_LIMIT - 3].rstrip() + '...'


async def compose(db, task, conversation_id, stage):
    """The four template values, or None when there is no customer number to give the team."""
    phone = await db.scalar(select(Customer.phone).join(Conversation, Conversation.customer_id == Customer.id)
        .where(Conversation.id == conversation_id))
    if not phone:
        return None
    number = await db.scalar(select(Order.order_number).where(Order.conversation_id == conversation_id,
        Order.order_number.is_not(None)).order_by(Order.created_at.desc()).limit(1))
    due = stamp(task.due_at) + ' IST' if task.due_at else 'as soon as you can'
    return [what_to_do(task, stage), phone, number or 'no order yet', due]


def components(values, task_id):
    return [{'type': 'body', 'parameters': [{'type': 'text', 'text': flat(v)} for v in values]},
        {'type': 'button', 'sub_type': 'quick_reply', 'index': '0',
            'parameters': [{'type': 'payload', 'payload': f'{PREFIX}{task_id}'}]}]


# ---------------------------------------------------------------- the tick

def stage_of(task, t, floor):
    """'new' for a first alert, 'overdue' for the one reminder, else None."""
    if task.notified_at is None:
        return 'new' if task.created_at >= floor else None
    if task.escalated_at is None and task.due_at and task.due_at <= t and t - task.notified_at >= REMIND_GAP:
        return 'overdue'
    return None


def floor_of(c, t):
    """Items created before this are never sent as new: ``owed_alerts.since`` or 48 h ago, whichever is later."""
    since = _when(c.get('since'))
    floor = t - MAX_AGE
    return max(floor, since) if since else floor


def escalate_after(c):
    value = c.get('escalate_after_minutes')
    return timedelta(minutes=value) if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else ESCALATE_AFTER


async def escalation_due(db, task, conversation_id, c, t):
    """A skipped owner's item goes to the founder once it is old enough, no approval for this chat's orders is
    still waiting on the approver's tap (that flow asks him itself), and no closing evidence has arrived since it
    was opened (the evidence sweep in ``owed.close_on_evidence`` only reaches the oldest open items)."""
    if t - task.created_at < escalate_after(c):
        return False
    session = await db.get(owed.Session, task.session_id) if task.session_id else None
    evidence = await owed.evidence_times(db, session) if session else {}
    if any(evidence.get(by) and evidence[by] > task.created_at and task.kind in kinds for by, kinds in owed.EVIDENCE):
        return False
    waiting = await db.scalar(select(PA.id).join(Order, Order.id == PA.order_id).where(
        Order.conversation_id == conversation_id, PA.mode == 'live', PA.status.in_(WAITING_ON_APPROVER)).limit(1))
    return waiting is None


def per_tick(c):
    value = c.get('max_per_tick')
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 1 else MAX_PER_TICK


async def run(db, cfg, c, mode, t, out):
    """Plan, claim, then send the alerts that are due. Called from ``owed.tick`` inside the tick lock,
    after closing on evidence, inside team hours, in mode shadow or live. Commits before returning."""
    global _backoff_until
    people = recipients(c)
    if not people:
        await db.commit()
        return {**out, 'no_people': True}
    floor, plan = floor_of(c, t), []
    for task, conversation_id in await owed.owed_items(db):
        stage = stage_of(task, t, floor)
        if stage == 'new' and (task.owner or '').strip().lower() in SKIPPED_OWNERS \
                and not await escalation_due(db, task, conversation_id, c, t):
            stage = None
        routed = route(people, task.owner) if stage else None
        if routed and _failures.get(task.id, 0) < MAX_ATTEMPTS:
            plan.append((stage, task, conversation_id, *routed))
    plan.sort(key=lambda item: (item[0] != 'overdue', item[1].created_at))
    plan = plan[:per_tick(c)]
    if mode == 'shadow':
        for stage, task, _, person, _ in plan:
            if (task.id, stage) not in _shadow_seen:
                if len(_shadow_seen) > 5000:
                    _shadow_seen.clear()
                _shadow_seen.add((task.id, stage))
                log.info('owed_alert_shadow', task_id=str(task.id), stage=stage, person=person, kind=task.kind)
        await db.commit()
        return {**out, 'shadow': len(plan)}
    if not plan:
        await db.commit()
        return out
    if _backoff_until and t < _backoff_until:
        await db.commit()
        return {**out, 'backoff': True}
    try:
        client = whatsapp_client_for(await db.get(Channel, UUID(cfg['channel_id'])))
    except Exception as exc:
        log.error('owed_alert_channel_unusable', error_type=type(exc).__name__)
        await db.commit()
        return {**out, 'error': 'channel'}
    batch = []
    for stage, task, conversation_id, person, number in plan:
        values = await compose(db, task, conversation_id, stage)
        if values is None:
            log.warning('owed_alert_no_customer_number', task_id=str(task.id))
            _failures[task.id] = MAX_ATTEMPTS
            continue
        if stage == 'new':
            task.notified_at = t
        else:
            task.escalated_at = t
        batch.append((stage, task.id, person, number, values))
    await db.commit()  # claims are durable before anything is sent; this also ends the tick lock
    sent, failed = 0, False
    for stage, task_id, person, number, values in batch:
        if failed:  # a failure stops the batch: the rest were claimed but never sent, so they are given back
            await release(db, task_id, stage, t)
            continue
        try:
            result = await client.send_template_message(number, TEMPLATE, 'en', components(values, task_id))
        except Exception as exc:
            failed = True
            _failures[task_id] = _failures.get(task_id, 0) + 1
            _backoff_until = t + timedelta(minutes=10)
            log.warning('owed_alert_send_failed', task_id=str(task_id), stage=stage, error_type=type(exc).__name__)
            await release(db, task_id, stage, t)
            continue
        sent += 1
        log.info('owed_alert_sent', task_id=str(task_id), stage=stage, person=person,
            provider_id=bool((((result or {}).get('messages') or [{}])[0]).get('id')))
    return {**out, 'sent': sent > 0, 'alerts': sent, **({'send_failed': True} if failed else {})}


async def release(db, task_id, stage, claimed):
    """Give an unsent claim back so a later tick tries again."""
    try:
        task = await db.scalar(select(Task).where(Task.id == task_id).with_for_update().execution_options(populate_existing=True))
        if task is not None:
            if stage == 'new' and task.notified_at == claimed:
                task.notified_at = None
            elif stage == 'overdue' and task.escalated_at == claimed:
                task.escalated_at = None
        await db.commit()
    except Exception as exc:
        await db.rollback()
        log.error('owed_alert_release_failed', error_type=type(exc).__name__)


# ---------------------------------------------------------------- the Done tap

async def _say(channel, to, body):
    try:
        await whatsapp_client_for(channel).send_text_message(to=to, message=body)
    except Exception as exc:
        log.warning('owed_alert_reply_failed', error_type=type(exc).__name__)


def mark_done(task, person, t, channel='WhatsApp'):
    """Close an open owed item as done by `person` (the Done tap, on WhatsApp or the Telegram ops hub).
    False when it was already closed (nothing changes)."""
    if task.status not in OPEN:
        return False
    task.status, task.closed_at, task.closed_by = 'resolved', t, f'done:{person}'
    task.resolution_note = f'Marked done on {channel} by {person.title()} at {stamp(t)} IST.'
    return True


async def _done(message, channel, people, sender, reply_id):
    try:
        task_id = UUID(reply_id[len(PREFIX):])
    except ValueError:
        log.warning('owed_done_malformed_payload')
        return True
    t, reply = now(), None
    async with async_session_maker() as db:
        task = await db.scalar(select(Task).where(Task.id == task_id).with_for_update().execution_options(populate_existing=True))
        routed = route(people, task.owner) if task is not None else None
        if routed is None or routed[1] != sender:
            log.warning('owed_done_rejected', known=task is not None)
            await db.rollback()
            return True  # unknown task or not the owner's number: nothing changes, nothing is said
        person = routed[0]
        if mark_done(task, person, t):
            await db.commit()
            log.info('owed_done', task_id=str(task_id), person=person)
            reply = DONE_REPLY
        else:
            reply = DONE_REPLY if task.closed_by == f'done:{person}' else 'This one is already closed. Nothing changed.'
            await db.rollback()
    await _say(channel, message.from_, reply)
    return True


async def intercept(message, parsed, channel):
    """True when a message from a staff number was consumed here. Ordinary customers cost one config read.

    Only an ``owed_done:`` tap may raise (the durable inbox then retries it); anything else fails open."""
    reply_id = parsed.get('reply_id') if isinstance(parsed, dict) else None
    try:
        return await _intercept(message, channel, reply_id)
    except Exception as exc:
        if isinstance(reply_id, str) and reply_id.startswith(PREFIX):
            raise
        log.error('owed_alert_intercept_failed', error_type=type(exc).__name__)
        return False


async def _intercept(message, channel, reply_id):
    tap = isinstance(reply_id, str) and reply_id.startswith(PREFIX)
    try:
        async with async_session_maker() as db:
            cfg = await pilot.config(db)
        mode, c = owed.conf(cfg)
    except Exception as exc:
        log.error('owed_alert_config_unreadable', error_type=type(exc).__name__)
        if tap:
            raise
        return False
    people = people_of(c)
    sender = _number(message.from_)
    if sender is None or sender not in people.values():
        routes = recipients(c)
        if tap and sender is not None and sender in routes.values():
            # The founder's send-only number: only a Done tap is handled here; anything else reaches Mira as usual.
            if mode == 'off' or str(channel.id) != str(cfg.get('channel_id')):
                return True
            return await _done(message, channel, routes, sender, reply_id)
        if tap:
            log.warning('owed_done_from_other_sender')
        return tap  # a payload from anyone else is consumed and does nothing; ordinary customers pass through
    # From here the sender is a staff number: whatever it is, it never becomes a customer or reaches Mira.
    if mode == 'off' or str(channel.id) != str(cfg.get('channel_id')):
        return True
    if tap:
        return await _done(message, channel, recipients(c), sender, reply_id)
    t = now()
    if not _hinted.get(sender) or t - _hinted[sender] >= HINT_GAP:
        _hinted[sender] = t
        await _say(channel, message.from_, 'Only the Done button on an alert works here. Customers are answered from your own WhatsApp.')
    return True
