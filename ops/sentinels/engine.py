"""Dedupe and paging policy for the sentinels. Pure functions over a JSON state: no I/O, no clock.

A probe returns a Result. Its fingerprint is the level plus the sorted item ids (never the free text,
so a count that drifts by one does not re-page). The policy, per probe ("issue"):

- first fire                      -> page
- level rises (escalation)        -> page at once, even inside the daily cap
- new items or other level change -> page if the last page is >= repage_hours old, else held for the digest
- unchanged                       -> silent; reminder page after repage_hours (None = never)
- items only removed              -> silent (the state is updated)
- ok for clear_after evaluations  -> one "resolved" line (pages only)
- severity "digest"               -> never pages; shows in the daily digest while firing

Hermes patterns borrowed (not code): monitor change-hash suppression (cron/monitor.py) and
advance-before-run (cron/scheduler_tick.py): the caller saves the new state before it sends,
so a crash between the two loses a message rather than repeating it.
"""
import hashlib
import json
from dataclasses import dataclass, field

DEFAULT_REPAGE_HOURS = 24
DEFAULT_CLEAR_AFTER = 2  # consecutive ok evaluations before "resolved" (10 min at the 5-min timer)
ERROR_PAGE_AFTER = 6     # consecutive probe errors (30 min) before the broken sentinel itself pages


@dataclass
class Result:
    firing: bool
    text: str = ''
    level: str = ''              # coarse state, ordered by the probe's `levels`; part of the fingerprint
    items: list = field(default_factory=list)  # stable ids (task ids, order numbers, source names)
    severity: str = ''           # optional override of the probe's severity ('page' or 'digest')
    metrics: dict = field(default_factory=dict)


def fingerprint(level, items):
    blob = json.dumps([level or '', sorted(str(i) for i in items or [])])
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def rank(level, levels):
    try:
        return list(levels).index(level)
    except ValueError:
        return -1


def decide(prev, result, now, *, severity='page', levels=(), repage_hours=DEFAULT_REPAGE_HOURS,
           clear_after=DEFAULT_CLEAR_AFTER):
    """Return (action, new_state). action is None, 'page', 'repage', 'held' or 'resolved'.

    prev is the stored dict for this probe ({} the first time); now is a POSIX timestamp.
    """
    prev = dict(prev or {})
    sev = result.severity or severity
    st = dict(prev, last_eval_at=now, severity=sev, errors=0)
    if not result.firing:
        if not prev.get('firing'):
            st.update(ok_streak=prev.get('ok_streak', 0) + 1)
            return None, st
        streak = prev.get('ok_streak', 0) + 1
        if streak < clear_after:
            st.update(ok_streak=streak)
            return None, st
        was_paged = prev.get('last_page_at') is not None
        st = {'firing': False, 'ok_streak': streak, 'last_eval_at': now, 'severity': sev,
              'cleared_at': now, 'first_seen': prev.get('first_seen'), 'last_text': prev.get('last_text', ''), 'errors': 0}
        return ('resolved' if was_paged else None), st

    fp = fingerprint(result.level, result.items)
    st.update(firing=True, ok_streak=0, level=result.level, items=sorted(str(i) for i in result.items),
              fp=fp, last_text=result.text, metrics=result.metrics)
    if not prev.get('firing'):
        st.update(first_seen=now, last_change_at=now, held=False)
        if sev != 'page':
            return None, st
        st.update(last_page_at=now, last_page_fp=fp)
        return 'page', st
    if sev != 'page':
        if fp != prev.get('fp'):
            st.update(last_change_at=now)
        return None, st

    last_page = prev.get('last_page_at')
    due = last_page is None or (repage_hours is not None and now - last_page >= repage_hours * 3600)
    escalated = rank(result.level, levels) > rank(prev.get('level'), levels) >= 0 if levels else False
    new_items = set(st['items']) - set(prev.get('items') or [])
    level_changed = result.level != prev.get('level')
    if fp != prev.get('fp'):
        st.update(last_change_at=now)
    if escalated:
        st.update(last_page_at=now, last_page_fp=fp, held=False)
        return 'page', st
    if new_items or level_changed or prev.get('held'):
        if due:
            st.update(last_page_at=now, last_page_fp=fp, held=False)
            return 'page', st
        st.update(held=True)
        return ('held' if (new_items or level_changed) else None), st
    if due:  # unchanged (or only shrank) and still open: one reminder a day
        st.update(last_page_at=now, last_page_fp=fp)
        return 'repage', st
    return None, st


def record_error(prev, now, error):
    """A probe raised. Returns (action, new_state): 'page' once after ERROR_PAGE_AFTER errors in a row."""
    st = dict(prev or {})
    n = st.get('errors', 0) + 1
    st.update(errors=n, last_error=str(error)[:300], last_error_at=now)
    if n == ERROR_PAGE_AFTER:
        return 'page', st
    return None, st


def due_daily(now_local, hhmm, last_key):
    """True when the local time has passed hh:mm today and today's key was not sent yet."""
    key = now_local.strftime('%Y-%m-%d')
    h, m = hhmm
    return (now_local.hour, now_local.minute) >= (h, m) and last_key != key, key


def due_weekly(now_local, weekday, hhmm, last_key):
    """True on `weekday` (Mon=0) after hh:mm, once per ISO week."""
    iso = now_local.isocalendar()
    key = f'{iso[0]}-W{iso[1]:02d}'
    h, m = hhmm
    ok = now_local.weekday() == weekday and (now_local.hour, now_local.minute) >= (h, m)
    return ok and last_key != key, key


def age(seconds):
    s = max(0, int(seconds))
    if s < 3600:
        return f'{s // 60}m'
    if s < 172800:
        return f'{s // 3600}h'
    return f'{s // 86400}d'
