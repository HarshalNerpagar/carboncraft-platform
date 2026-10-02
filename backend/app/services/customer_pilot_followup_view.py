"""Bounded, read-only follow-up evidence for the inbox and agent desk."""
from sqlalchemy import func, select

from app.models.customer_pilot import PilotFollowup as Followup


async def recent_by_session(db, session_ids):
    if not session_ids:
        return {}
    ranked = select(Followup.id, func.row_number().over(
        partition_by=Followup.session_id,
        order_by=(Followup.created_at.desc(), Followup.id.desc()),
    ).label('position')).where(Followup.session_id.in_(session_ids)).subquery()
    rows = (await db.scalars(select(Followup).join(ranked, ranked.c.id == Followup.id)
        .where(ranked.c.position <= 12)
        .order_by(Followup.created_at.desc(), Followup.id.desc()))).all()
    result = {}
    for row in rows:
        result.setdefault(row.session_id, []).append(public(row))
    return result


def public(row):
    from app.services.customer_pilot import redact_sensitive_text
    result = {name: getattr(row, name, None) for name in (
        'id', 'status', 'due_at', 'created_at', 'purpose', 'step', 'policy_version',
        'expires_at', 'attempted_at', 'accepted_at', 'delivered_at', 'read_at',
    )}
    result['reason'] = redact_sensitive_text(row.reason or '')[:1200]
    result['terminal_reason'] = redact_sensitive_text(getattr(row, 'terminal_reason', None) or '')[:400] or None
    result['one_time'] = bool((getattr(row, 'authorization', None) or {}).get('grant_id'))
    return result
