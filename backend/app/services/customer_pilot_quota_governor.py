"""Quota governor: step the owner brain down as the shared ChatGPT window fills, and back up at the reset.

Replaces the hand-applied "J2" rule (70% with more than 2 days left: owner share to 0) and the restore task on the
founder's Mac. Pure decisions on the account read the worker already reports to /runtime-health every 30 s; the
handler calls apply() inside its locked settings update. Nothing here sends, prices or calls a model.

Levels (thresholds in cfg quota_governor, defaults below):
  0  normal: owner_brain.percent and max_effort are the founder's target
  1  used >= 70% with more than 2 days to the reset: owner share 0 for NEW conversations (sticky chats keep theirs)
  2  used >= 85%: also cap owner effort at medium
  3  used >= 95%: base brain for everyone (force_base), lowest owner effort
The level only rises until a reset is detected (the window's reset time moves forward, or usage falls sharply); then
it is recomputed from the fresh read, which restores the target. The founder's target is kept in quota_governor.target:
an edit of owner_brain.percent or max_effort, even while stepped down, becomes the new target. Every change is kept in
quota_governor.history (last 30) and logged.
"""
from datetime import datetime, timezone

import structlog

logger = structlog.get_logger(__name__)

DEFAULTS = {'step_down_percent': 70, 'step_down_min_days_left': 2, 'effort_cap_percent': 85,
            'effort_cap': 'medium', 'base_only_percent': 95}
EFFORTS = ('medium', 'high', 'xhigh')  # customer_pilot_brain.EFFORT_ORDER
RESET_JUMP_SECONDS = 3600   # a window's reset time moving forward by more than this is a new window
RESET_DROP_POINTS = 25      # or usage falling this far below its peak
HISTORY = 30


def settings(cfg):
    raw = cfg.get('quota_governor') if isinstance(cfg.get('quota_governor'), dict) else {}
    result = dict(DEFAULTS)
    for key in ('step_down_percent', 'effort_cap_percent', 'base_only_percent', 'step_down_min_days_left'):
        value = raw.get(key)
        if type(value) in (int, float) and 0 <= value <= 100:
            result[key] = value
    if raw.get('effort_cap') in EFFORTS:
        result['effort_cap'] = raw['effort_cap']
    return result


def windows(quota):
    return {str(w['window_minutes']): w for w in ((quota or {}).get('primary'), (quota or {}).get('secondary'))
            if isinstance(w, dict) and type(w.get('used_percent')) in (int, float)
            and type(w.get('resets_at')) is int and type(w.get('window_minutes')) is int}


def level_for(quota, at, rules):
    """The level one account read calls for, over every reported window (the most constrained wins)."""
    level = 0
    for window in windows(quota).values():
        used, days_left = window['used_percent'], (window['resets_at'] - at) / 86400
        if used >= rules['base_only_percent']:
            level = max(level, 3)
        elif used >= rules['effort_cap_percent']:
            level = max(level, 2)
        elif used >= rules['step_down_percent'] and days_left > rules['step_down_min_days_left']:
            level = max(level, 1)
    return level


def reset_detected(tracked, quota):
    for key, window in windows(quota).items():
        seen = tracked.get(key)
        if isinstance(seen, dict) and (window['resets_at'] > (seen.get('resets_at') or 0) + RESET_JUMP_SECONDS
                or window['used_percent'] <= (seen.get('peak') or 0) - RESET_DROP_POINTS):
            return True
    return False


def effective(target, level, rules):
    """owner_brain values for a level. Level 0 is exactly the target."""
    percent, effort = target['percent'], target['max_effort']
    if level >= 1:
        percent = 0
    if level >= 2 and EFFORTS.index(effort) > EFFORTS.index(rules['effort_cap']):
        effort = rules['effort_cap']
    if level >= 3:
        effort = EFFORTS[0]
    return {'percent': percent, 'max_effort': effort, 'force_base': level >= 3}


def valid_target(value):
    return (isinstance(value, dict) and type(value.get('percent')) is int and 0 <= value['percent'] <= 100
            and value.get('max_effort') in EFFORTS)


def record(state, at, events, level, used, target, values):
    entry = {'at': datetime.fromtimestamp(at, timezone.utc).isoformat(), 'events': events, 'level': level,
             'used_percent': used, 'target': target, 'applied': values}
    state['history'] = (list(state.get('history') or []) + [entry])[-HISTORY:]
    logger.info('quota_governor_change', **{k: v for k, v in entry.items() if k != 'at'})


def apply(cfg, quota, at=None):
    """Return cfg with quota_governor and owner_brain updated for this read.

    A governor that was never enabled changes nothing. Disabling one that is holding the brain down puts the target
    back once, so switching it off never leaves force_base or a zero share behind.
    """
    state = cfg.get('quota_governor')
    if not isinstance(state, dict):
        return cfg
    at = int(at if at is not None else datetime.now(timezone.utc).timestamp())
    rules = settings(cfg)
    owner = dict(cfg.get('owner_brain') or {})
    state = dict(state)
    target = {k: state['target'][k] for k in ('percent', 'max_effort')} if valid_target(state.get('target')) else None
    applied = state.get('applied') if isinstance(state.get('applied'), dict) else None
    if state.get('enabled') is not True:
        if not applied or target is None:
            return cfg
        owner.update(target)
        owner.pop('force_base', None)
        state.update(level=0, applied=None, windows={})
        record(state, at, ['disabled_restore'], 0, None, target, None)
        return {**cfg, 'owner_brain': owner, 'quota_governor': state}
    if not windows(quota):
        return cfg
    current = {'percent': owner.get('percent', 0), 'max_effort': owner.get('max_effort', 'xhigh')}
    if type(current['percent']) is not int or not 0 <= current['percent'] <= 100:
        current['percent'] = 0
    if current['max_effort'] not in EFFORTS:
        current['max_effort'] = 'xhigh'
    events = []
    if applied is None:
        target = target or current  # first run: a target written with the enable flag wins over today's values
    elif {k: applied.get(k) for k in current} != current:
        # Someone edited owner_brain since the governor last wrote it: that edit is the new target.
        if target != current:
            events.append('target_changed')
        target = current
    tracked = state.get('windows') if isinstance(state.get('windows'), dict) else {}
    previous = state.get('level') if state.get('level') in (0, 1, 2, 3) else 0
    computed = level_for(quota, at, rules)
    if reset_detected(tracked, quota):
        events.append('reset_detected')
        level, tracked = computed, {}
    else:
        level = max(previous, computed)  # steps up at once; steps down only at a reset
    for key, window in windows(quota).items():
        peak = (tracked.get(key) or {}).get('peak') or 0
        tracked[key] = {'resets_at': window['resets_at'], 'peak': max(peak, window['used_percent'])}
    values = effective(target, level, rules)
    if level != previous:
        events.append('level_%d_to_%d' % (previous, level))
    owner.update(percent=values['percent'], max_effort=values['max_effort'])
    if values['force_base']:
        owner['force_base'] = True
    else:
        owner.pop('force_base', None)
    state.update(level=level, target=target, applied=values, windows=tracked)
    if events or applied is None:
        record(state, at, events or ['enabled'], level, max(w['used_percent'] for w in windows(quota).values()),
               target, values)
    return {**cfg, 'owner_brain': owner, 'quota_governor': state}
