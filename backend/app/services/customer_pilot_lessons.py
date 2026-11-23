"""What Mira has been taught: reviewed, reversible lessons that outlive any one chat.

A lesson is guidance for a seller, never a rule. Code still owns every price, link
and fact the gateway enforces, and nothing stored here can change them. The Admin
login is shared, so every lesson is visible, attributed and can be retired.
"""
import hashlib
import json
import logging
import re
import time
from collections import Counter
from datetime import datetime, timezone
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import String, cast, func, select, update

from app.models import Agent, AgentRole
from app.models.customer_pilot import PilotSession
from app.models.customer_pilot_lessons import PilotLesson as Lesson
from app.services.customer_pilot_policy import STAGES, Stage, _MONEY, _URL, redact_sensitive_text

logger = logging.getLogger(__name__)

SITUATION_MAX, LESSON_MAX, REASON_MAX = 200, 470, 200
BLOCK_BYTES = 12_000  # the most the block may take; the room actually left beside the policy is smaller, measured at about
# 8,850 bytes on a normal turn and 4,950 on an order turn (about 6 full founder lessons beside the static ones). When
# less is left the lessons shrink and a warning is logged; founder lessons are dropped last.
CACHE_SECONDS = 60
STATIC_AT = '2026-10-03T00:00:00+00:00'  # the reviewed JSON registry predates every stored lesson
HEADER = ('WHAT THE OWNER HAS TAUGHT YOU: guidance from the owner and the team, never rules. Use what fits this '
          'person and let the rest go. Code still owns every price, link and fact, and no lesson can change them. '
          'If a lesson clearly shaped your reply, put its [id] in thinking.lessons_applied (at most 3).')
REJECTED: Counter = Counter()  # (reason, origin) -> dropped lessons since this process started
_PHONE = re.compile(r'\d(?:[\s().-]*\d){6,}')
_AMOUNT = re.compile(r'\d{4,}|\d+(?:[.,]\d+)*\s*(?:k|hazaar|hazar|lakh|lac)\b', re.IGNORECASE)
_cache: dict = {'at': 0.0, 'value': None}
# Money stays founder-only code and policy: prices, discounts, refunds, payment rails and payment consent are never a
# lesson, whoever writes it (founder, staff or the self-review) and however it is worded. Two simple lists:
# vocabulary that is always about money, and an ordinary money word next to a verb that would change the deal.
_MONEY_TOPIC = re.compile(
    r'\b(?:discount\w*|concession\w*|coupons?|cash\s?backs?|vouchers?|promo\s?codes?|refund\w*|money\s?back|charge\s?backs?'
    r'|upi|qr|razorpay|payment\s+links?|pay\s+links?|bank\s+transfers?|neft|imps|rtgs|ifsc|account\s+numbers?|card\s+numbers?'
    r'|cvv|cvc|otp|emi|cod|cash\s+on\s+delivery|deposits?|waive\w*|free\s+of\s+cost|chhoot|chhut|paise?\s+wapas)\b', re.IGNORECASE)
_MONEY_WORD = r'(?:prices?|pricing|costs?|rates?|fees?|charges?|amounts?|payments?|pay|paid|paying|advance|budget)'
_MONEY_MOVE = (r'(?:lower\w*|reduc\w*|cut|cutting|drop\w*|match\w*|beat|negotiat\w*|bargain\w*|increas\w*|rais\w*|split\w*'
               r'|defer\w*|postpon\w*|skip\w*|less|extra|free|collect\w*|ask\w*\s+for|take|taking|consent\w*|later)')
_MONEY_DIRECTIVE = re.compile(rf'\b{_MONEY_MOVE}\W+(?:\w+\W+){{0,4}}?{_MONEY_WORD}\b|\b{_MONEY_WORD}\W+(?:\w+\W+){{0,4}}?{_MONEY_MOVE}\b',
                              re.IGNORECASE)


def money_topic(text):
    """True when the text is about prices, discounts, refunds, payment rails or consent (founder-only)."""
    return bool(_MONEY_TOPIC.search(text) or _MONEY_DIRECTIVE.search(text))


class LessonProposal(BaseModel):
    """What the panel model may propose. Fields carry the real limits; a bad one is dropped, never an error."""
    model_config = ConfigDict(extra='forbid')
    situation: str = Field(max_length=SITUATION_MAX, description='The kind of moment this applies to, in general words')
    lesson: str = Field(max_length=LESSON_MAX, description='General guidance for a seller: no customer details, amounts or links')
    stages: list[Stage] = Field(max_length=3, description='Sales stages this mostly matters in; empty if any')


class LessonRejected(ValueError):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def reject(reason, origin):
    """Count and log a dropped lesson. The staff reply it came with is never affected."""
    REJECTED[(reason, origin)] += 1
    logger.info('Mira lesson dropped: reason=%s origin=%s total=%d', reason, origin, sum(REJECTED.values()))


def validate_lesson(situation, lesson, stages=()):
    """Return clean (situation, lesson, stages) or raise LessonRejected(reason).

    Checked on every create and again on approval: amounts, links and digits, then an injection scan of the raw
    text (Hermes threat patterns, strict scope, which also catches invisible Unicode), then the money topic ban.
    """
    from app.services.threat_patterns import scan_for_threats
    clean = []
    for text, limit in ((situation, SITUATION_MAX), (lesson, LESSON_MAX)):
        raw = str(text or '')
        text = redact_sensitive_text(' '.join(raw.split()))
        if not text:
            raise LessonRejected('blank')
        if len(text) > limit:
            raise LessonRejected('too_long')
        if _PHONE.search(text):
            raise LessonRejected('digits')
        if _MONEY.search(text) or _AMOUNT.search(text):
            raise LessonRejected('money')
        if _URL.search(text):
            raise LessonRejected('link')
        if scan_for_threats(raw, scope='strict'):
            raise LessonRejected('threat')
        if money_topic(text):
            raise LessonRejected('money_topic')
        clean.append(text)
    return clean[0], clean[1], [s for s in dict.fromkeys(stages or ()) if s in STAGES][:3]


def route_for(actor):
    """The one place that decides how a lesson from this person is stored: (status, source).

    Only the shared login named exactly Admin teaches Mira directly. Everyone else
    proposes, and an Admin approves. The shared password is why every lesson stays visible.
    """
    if actor.role == AgentRole.ADMIN and (actor.name or '') == 'Admin':
        return 'live', 'founder'
    return 'candidate', 'staff'


def normal(text):
    return re.sub(r'\W+', ' ', str(text).lower()).strip()


async def duplicate(db, text, *, retired=False):
    """An existing lesson with the same normalised text. Retired ones count only when asked."""
    rows = (await db.scalars(select(Lesson).where(*([] if retired else [Lesson.status != 'retired']))
        .order_by(Lesson.created_at.desc()).limit(1000))).all()
    return next((r for r in rows if normal(r.lesson) == normal(text)), None)


def public(row):
    return {'id': str(row.id), 'status': row.status, 'situation': row.situation, 'lesson': row.lesson, 'source': row.source}


async def capture(db, proposal, actor, entry):
    """Store a lesson proposed in a staff reply. Returns the panel payload or None; never raises."""
    if proposal is None:
        return None
    try:
        situation, text, stages = validate_lesson(proposal.situation, proposal.lesson, proposal.stages)
    except LessonRejected as error:
        reject(error.reason, 'panel')
        return None
    status, source = route_for(actor)
    try:
        async with db.begin_nested():
            row = await db.scalar(select(Lesson).where(Lesson.source_entry_id == entry.id)) or await duplicate(db, text)
            if row and row.status == 'candidate' and status == 'live':
                row.status, row.reviewed_by, row.reviewed_at = 'live', actor.id, datetime.now(timezone.utc)
                audit('approved', actor, row)
            if not row:
                row = Lesson(status=status, situation=situation, lesson=text, stages=stages, source=source,
                    source_session_id=entry.session_id, source_entry_id=entry.id, created_by=actor.id,
                    **({'reviewed_by': actor.id, 'reviewed_at': datetime.now(timezone.utc)} if status == 'live' else {}))
                db.add(row)
                await db.flush()
                audit('captured', actor, row)
        invalidate()
        return public(row)
    except Exception:
        logger.exception('Mira lesson could not be stored; the staff reply is unaffected')
        return None


async def statuses(db, payloads):
    """Current status of the lessons named in stored entry payloads: {id: status}."""
    ids = [UUID(p['id']) for p in payloads if p]
    return {str(i): s for i, s in (await db.execute(select(Lesson.id, Lesson.status).where(Lesson.id.in_(ids)))).all()} if ids else {}


async def store_review_candidates(db, items, conversations=None, *, sanitize=None, report_id=None):
    """Store the self-review's proposals as candidates, never live. Returns how many were new.

    Each stored candidate's evidence, counterexample and no-send evaluation scenario are kept beside it in the
    cold review store (customer_pilot_review_store.lesson_evals), so a replay gate can run them later. `sanitize`
    scrubs that text the way the report itself is scrubbed.
    """
    stored = 0
    evals = {}
    clean = sanitize or (lambda value: value)
    for item in items:
        try:
            situation, text, stages = validate_lesson(item.situation, item.lesson, item.stages)
        except LessonRejected as error:
            reject(error.reason, 'review')
            continue
        if await duplicate(db, text, retired=True):
            reject('duplicate', 'review')
            continue
        session_id = None
        if conversations and item.case_aliases and conversations.get(item.case_aliases[0]):
            session_id = await db.scalar(select(PilotSession.id).where(PilotSession.conversation_id == conversations[item.case_aliases[0]]))
        row = Lesson(status='candidate', situation=situation, lesson=text, stages=stages, source='self_review', source_session_id=session_id)
        db.add(row)
        await db.flush()
        audit('proposed', None, row)
        stored += 1
        evals[str(row.id)] = {'report_id': report_id, 'case_aliases': list(getattr(item, 'case_aliases', None) or []),
            **{key: clean(getattr(item, key, None) or '') for key in ('evidence', 'counterexample', 'evaluation_scenario')}}
    if evals:
        from app.services.customer_pilot_review_store import store_lesson_evals
        await store_lesson_evals(db, evals)
    return stored


def audit(action, actor, row, **details):
    logger.info('Mira lesson %s: id=%s status=%s source=%s by=%s %s', action, row.id, row.status, row.source,
                actor.id if actor else 'mira-review', ' '.join(f'{k}={v!r}' for k, v in details.items()))


# --- the owner brain's view ------------------------------------------------------------------

def invalidate():
    _cache['value'] = None
    _base_cache['value'] = None


def render(entries, budget=BLOCK_BYTES):
    """The prompt block for entries already in display order. Over budget, the oldest non-founder lines go first."""
    keep = list(entries)
    def text():
        return HEADER + '\n' + '\n'.join(e['line'] for e in keep)
    dropped = 0
    while keep and len(text().encode()) > budget:
        older = [e for e in keep if not e['founder']] or keep[-1:]
        keep.remove(min(older, key=lambda e: (e['at'], e['id'])))
        dropped += 1
    if dropped:
        logger.warning('Mira lessons over budget: dropped=%d kept=%d budget=%d', dropped, len(keep), budget)
    return text() if keep else ''


def fingerprint(block):
    return hashlib.sha256(block.encode()).hexdigest()[:10] if block else 'none'


async def owner_context(db):
    """Live DB lessons plus the reviewed static ones, cached in process memory for a minute.

    Order is fixed so the prompt prefix stays stable: founder lessons newest first, then other live
    lessons newest first, then the reviewed static registry in file order.
    """
    if _cache['value'] is not None and time.monotonic() - _cache['at'] < CACHE_SECONDS:
        return _cache['value']
    from app.services.customer_pilot_learning import lessons as static
    rows = (await db.scalars(select(Lesson).where(Lesson.status == 'live'))).all()
    rows.sort(key=lambda r: (r.source != 'founder', -r.created_at.timestamp(), str(r.id)))
    entries = [{'id': str(r.id)[:8], 'founder': r.source == 'founder', 'at': r.created_at.isoformat(),
                'line': f'- [{str(r.id)[:8]}] When {r.situation}: {r.lesson}'} for r in rows]
    entries += [{'id': r['id'], 'founder': False, 'at': STATIC_AT, 'line': f"- [{r['id']}] {r['lesson']}"} for r in static()]
    block = render(entries)
    _cache.update(at=time.monotonic(), value={'block': block, 'entries': entries})
    return _cache['value']


# --- the base brain's view (flag lessons.base_brain, default off) ------------------------------------
# The base brain's policy is the cached developer message and is never touched. Live lessons ride in the
# per-turn user part instead (SCOPED CONTEXT, reviewed_sales_lessons), so the cache prefix stays the same.
BASE_BLOCK_BYTES = 2_000
BASE_MAX = 3
_base_cache: dict = {'at': 0.0, 'value': None}
_WORD = re.compile(r'[^\W\d_]{4,}')
_COMMON = frozenset({'customer', 'customers', 'their', 'they', 'with', 'that', 'this', 'when', 'what', 'about', 'have',
                     'from', 'into', 'only', 'before', 'after', 'asks', 'wants', 'does', 'once', 'mira'})


def base_brain_enabled(cfg):
    return ((cfg or {}).get('lessons') or {}).get('base_brain') is True


async def live_entries(db):
    """Live DB lessons for the base brain, cached for a minute: founder first, then newest."""
    if _base_cache['value'] is not None and time.monotonic() - _base_cache['at'] < CACHE_SECONDS:
        return _base_cache['value']
    rows = (await db.scalars(select(Lesson).where(Lesson.status == 'live'))).all()
    rows.sort(key=lambda r: (r.source != 'founder', -r.created_at.timestamp(), str(r.id)))
    value = []
    for r in rows:
        try:
            validate_lesson(r.situation, r.lesson)
        except LessonRejected as error:  # stored under older rules; the owner block is unchanged, the base brain skips it
            logger.warning('Mira live lesson skipped for the base brain: id=%s reason=%s', str(r.id)[:8], error.reason)
            continue
        value.append({'id': str(r.id)[:8], 'founder': r.source == 'founder', 'situation': r.situation, 'lesson': r.lesson})
    _base_cache.update(at=time.monotonic(), value=value)
    return value


def pick_for_turn(entries, turns, *, budget=BASE_BLOCK_BYTES, limit=BASE_MAX):
    """At most `limit` lessons within `budget` bytes, the ones whose situation shares words with the latest
    customer messages first, then founder lessons, then newest. Items have the static registry's shape."""
    text = ' '.join(str(t.get('text', '')) for t in turns if t.get('speaker') == 'customer')[-2000:].lower()
    said = set(_WORD.findall(text)) - _COMMON
    def score(entry):
        return len((set(_WORD.findall(entry['situation'].lower())) - _COMMON) & said)
    ranked = sorted(enumerate(entries), key=lambda pair: (-score(pair[1]), not pair[1]['founder'], pair[0]))
    chosen, size = [], 0
    for _, entry in ranked:
        item = {'id': entry['id'], 'lesson': f"When {entry['situation'].rstrip('.')}: {entry['lesson']}"}
        cost = len(json.dumps(item, ensure_ascii=False, separators=(',', ':')).encode())
        if size + cost > budget:
            continue
        chosen.append(item)
        size += cost
        if len(chosen) == limit:
            break
    return chosen


async def base_lessons(db, cfg, turns):
    """{'items', 'ids', 'version'} for a base-brain customer turn, or None while the flag is off or nothing fits."""
    if not base_brain_enabled(cfg):
        return None
    items = pick_for_turn(await live_entries(db), turns)
    if not items:
        return None
    return {'items': items, 'ids': [i['id'] for i in items],
            'version': fingerprint(json.dumps(items, ensure_ascii=False, separators=(',', ':')))}


def fit(taught, room):
    """The block that fits the room left in the developer message, as (text, version)."""
    block = taught['block'] if room >= BLOCK_BYTES else render(taught['entries'], max(room, 0))
    return block, fingerprint(block)


async def record_use(db, ids):
    """Count the lessons the model says shaped a reply. Unknown or retired ids are ignored."""
    ids = [i for i in dict.fromkeys(ids or []) if re.fullmatch(r'[0-9a-f]{8}', i)][:3]
    if not ids:
        return
    try:
        async with db.begin_nested():
            await db.execute(update(Lesson).where(Lesson.status == 'live', func.substr(cast(Lesson.id, String), 1, 8).in_(ids))
                .values(uses=Lesson.uses + 1, last_used_at=func.now()))
    except Exception:
        logger.exception('Mira lesson use could not be counted')


# --- the admin's view ------------------------------------------------------------------------

class LessonText(BaseModel):
    model_config = ConfigDict(extra='forbid')
    situation: str = Field(min_length=1, max_length=SITUATION_MAX)
    lesson: str = Field(min_length=1, max_length=LESSON_MAX)
    stages: list[Stage] = Field(default_factory=list, max_length=3)


class Retirement(BaseModel):
    model_config = ConfigDict(extra='forbid')
    reason: str = Field(min_length=1, max_length=REASON_MAX)


def checked(body):
    try:
        return validate_lesson(body.situation, body.lesson, body.stages)
    except LessonRejected as error:
        messages = {'money': 'Remove amounts: prices come from the approved facts.', 'link': 'Remove links.',
                    'money_topic': 'Prices, discounts, refunds and payment steps are set by the founder in the rules, not by lessons.',
                    'threat': 'Remove instruction-like or hidden text: a lesson is plain guidance for a seller.',
                    'digits': 'Remove phone numbers and long digit runs.', 'blank': 'Write both parts.',
                    'too_long': f'Keep the situation under {SITUATION_MAX} and the lesson under {LESSON_MAX} characters.'}
        raise HTTPException(422, messages[error.reason])


async def locked(db, lesson_id):
    row = await db.scalar(select(Lesson).where(Lesson.id == lesson_id).with_for_update().execution_options(populate_existing=True))
    if not row:
        raise HTTPException(404, 'Lesson not found')
    return row


async def listing(db):
    from app.services.customer_pilot_learning import lessons as static
    rows = (await db.scalars(select(Lesson).where(Lesson.status != 'retired').order_by(Lesson.created_at.desc()).limit(300))).all()
    rows += (await db.scalars(select(Lesson).where(Lesson.status == 'retired').order_by(Lesson.updated_at.desc()).limit(20))).all()
    names = {a.id: a.name for a in (await db.scalars(select(Agent).where(Agent.id.in_(
        list({i for r in rows for i in (r.created_by, r.reviewed_by) if i}))))).all()}
    chats = dict((await db.execute(select(PilotSession.id, PilotSession.conversation_id).where(PilotSession.id.in_(
        list({r.source_session_id for r in rows if r.source_session_id}))))).all())
    def view(r):
        return {**public(r), 'short_id': str(r.id)[:8], 'stages': r.stages or [], 'created_at': r.created_at,
            'created_by': names.get(r.created_by) or ('Mira’s review' if r.source == 'self_review' else None),
            'reviewed_by': names.get(r.reviewed_by), 'reviewed_at': r.reviewed_at, 'retired_reason': r.retired_reason,
            'uses': r.uses, 'last_used_at': r.last_used_at, 'conversation_id': chats.get(r.source_session_id)}
    from app.services.customer_pilot_review_store import lesson_evals
    from app.services.customer_pilot import config
    evals = await lesson_evals(db)
    def evaluation(r):
        return {'evaluation': evals[str(r.id)]} if str(r.id) in evals else {}
    reach = 'all_chats' if base_brain_enabled(await config(db)) else 'owner_brain_only'
    return {'lessons': [{**view(r), **evaluation(r)} for r in rows], 'built_in_count': len(static()), 'live_reach': reach}


async def add(db, body, actor):
    situation, text, stages = checked(body)
    _, source = route_for(actor)
    if await duplicate(db, text):
        raise HTTPException(409, 'Mira already has this lesson')
    row = Lesson(status='live', situation=situation, lesson=text, stages=stages, source=source, created_by=actor.id,
                 reviewed_by=actor.id, reviewed_at=datetime.now(timezone.utc))
    db.add(row)
    await db.flush()
    audit('added', actor, row)
    await db.commit()
    invalidate()
    return public(row)


async def edit(db, lesson_id, body, actor):
    row = await locked(db, lesson_id)
    if row.status != 'candidate':
        raise HTTPException(409, 'Only a lesson waiting for review can be edited. Retire it and add a new one.')
    before = row.lesson
    row.situation, row.lesson, row.stages = checked(body)
    audit('edited', actor, row, before=before)
    await db.commit()
    return public(row)


async def approve(db, lesson_id, actor):
    row = await locked(db, lesson_id)
    if row.status != 'candidate':
        raise HTTPException(409, 'Only a lesson waiting for review can be approved')
    checked(LessonText(situation=row.situation, lesson=row.lesson, stages=row.stages or []))  # today's rules, not those it was stored under
    row.status, row.reviewed_by, row.reviewed_at = 'live', actor.id, datetime.now(timezone.utc)
    audit('approved', actor, row)
    await db.commit()
    invalidate()
    return public(row)


async def retire(db, lesson_id, body, actor):
    row = await locked(db, lesson_id)
    if row.status == 'retired':
        raise HTTPException(409, 'This lesson is already retired')
    reason = redact_sensitive_text(' '.join(body.reason.split()))[:REASON_MAX]
    if not reason:
        raise HTTPException(422, 'A reason is required')
    row.status, row.retired_reason, row.reviewed_by, row.reviewed_at = 'retired', reason, actor.id, datetime.now(timezone.utc)
    audit('retired', actor, row, reason=reason)
    await db.commit()
    invalidate()
    return public(row)
