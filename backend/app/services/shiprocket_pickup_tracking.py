"""Record minimal trusted carrier labels without private payloads or invented timezones."""
from datetime import datetime, timezone
import hashlib
import math
import re
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from app.models.shiprocket_pickup_tracking import ShiprocketPickupTrackingEvent as Event


def sanitize_status(value):
    if not isinstance(value, str):
        return None
    status = ' '.join(value.split())
    # A tracking label is not a remarks/address/contact field. Refuse payload-like
    # strings, URLs, emails, phone-sized numbers and control/markup characters.
    if not status or len(status) > 120 or re.search(r'https?://|www\.|@|\d{7,}', status, re.I):
        return None
    if not re.fullmatch(r'[A-Za-z0-9 _()/&.\-]+', status):
        return None
    return status.upper()


def provider_timestamp(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, (int, float)):
        if not math.isfinite(value):
            return None
        seconds = value / 1000 if abs(value) >= 100_000_000_000 else value
        try:
            parsed = datetime.fromtimestamp(seconds, tz=timezone.utc)
        except (ValueError, OverflowError, OSError):
            return None
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.strip().replace('Z', '+00:00'))
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


async def record_tracking_event(db, intent_id, status, provider_at=None, source='poll'):
    """Trusted caller owns auth/source checks and commit; duplicates have no effect."""
    if source not in {'poll', 'webhook'}:
        raise ValueError('Unsupported trusted tracking source')
    clean = sanitize_status(status)
    if not clean:
        return False
    at = provider_timestamp(provider_at)
    fingerprint = hashlib.sha256((clean + '\n' + (at.isoformat() if at else 'no-provider-time')).encode()).hexdigest()
    result = await db.execute(insert(Event).values(intent_id=intent_id, status=clean,
        provider_at=at, source=source, fingerprint=fingerprint, recorded_at=datetime.now(timezone.utc))
        .on_conflict_do_nothing(index_elements=['intent_id', 'fingerprint']).returning(Event.id))
    return result.scalar_one_or_none() is not None


async def recent_tracking_events(db, intent_ids, limit=20):
    """Caller supplies already-authorized IDs; returns minimal chronological facts."""
    if not intent_ids:
        return {}
    if not 1 <= limit <= 100:
        raise ValueError('Unsupported tracking history size')
    latest = select(Event, func.row_number().over(partition_by=Event.intent_id,
        order_by=(Event.recorded_at.desc(), Event.id)).label('event_rank'))\
        .where(Event.intent_id.in_(intent_ids)).subquery()
    rows = (await db.execute(select(latest.c.intent_id, latest.c.status, latest.c.provider_at,
        latest.c.recorded_at, latest.c.source).where(latest.c.event_rank <= limit)
        .order_by(latest.c.recorded_at.desc(), latest.c.status))).all()
    grouped = {}
    for event in rows:
        grouped.setdefault(event.intent_id, []).append({'status': event.status,
            'provider_at': event.provider_at.isoformat() if event.provider_at else None,
            'recorded_at': event.recorded_at.isoformat(), 'source': event.source})
    return grouped
