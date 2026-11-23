"""Quota governor and sticky brain per conversation. Pure functions plus one disposable-database check.

The governor replaces the hand-applied 70% rule and the restore task on the founder's Mac; the sticky brain stops a
share change from flipping running chats between brains (P4 §1.1).
"""
import pytest

from app.services import customer_pilot_brain as brain, customer_pilot_quota_governor as governor

NOW = 1_795_000_000
DAY = 86400


def quota(used, days_left, minutes=10080):
    return {'primary': {'used_percent': used, 'window_minutes': minutes, 'resets_at': NOW + int(days_left * DAY)}}


def cfg(percent=20, max_effort='xhigh', **gov):
    return {'owner_brain': {'enabled': True, 'percent': percent, 'max_effort': max_effort, 'salt': 'owner-1', 'always': []},
            'quota_governor': {'enabled': True, **gov}}


def run(config, *reads):
    for used, days_left, *at in reads:
        config = governor.apply(config, quota(used, days_left), at=at[0] if at else NOW)
    return config


# ------------------------------------------------------------------ governor thresholds

@pytest.mark.parametrize('used, days_left, level', [
    (50, 5, 0), (69.9, 5, 0), (70, 5, 1), (75, 2.5, 1), (75, 2, 0), (75, 1, 0),
    (85, 5, 2), (85, 0.5, 2), (94.9, 3, 2), (95, 3, 3), (100, 0.1, 3)])
def test_levels_follow_the_founder_thresholds(used, days_left, level):
    assert governor.level_for(quota(used, days_left), NOW, governor.DEFAULTS) == level


def test_thresholds_are_configurable_and_bad_values_fall_back_to_defaults():
    rules = governor.settings({'quota_governor': {'step_down_percent': 60, 'base_only_percent': 'x', 'effort_cap': 'max'}})
    assert (rules['step_down_percent'], rules['base_only_percent'], rules['effort_cap']) == (60, 95, 'medium')
    assert governor.level_for(quota(65, 5), NOW, rules) == 1


def test_the_most_constrained_window_wins():
    reads = {**quota(40, 5), 'secondary': {'used_percent': 96, 'window_minutes': 300, 'resets_at': NOW + 3600}}
    assert governor.level_for(reads, NOW, governor.DEFAULTS) == 3


# ------------------------------------------------------------------ effective values, target and restore

def test_disabled_or_absent_governor_changes_nothing():
    for config in ({'owner_brain': {'percent': 20}}, {**cfg(), 'quota_governor': {'enabled': False}}):
        assert governor.apply(config, quota(99, 3), at=NOW) is config


@pytest.mark.parametrize('used, days_left, percent, effort, force', [
    (60, 5, 20, 'xhigh', False), (72, 4, 0, 'xhigh', False), (86, 3, 0, 'medium', False), (96, 3, 0, 'medium', True)])
def test_each_level_sets_share_effort_and_base_only(used, days_left, percent, effort, force):
    owner = run(cfg(), (used, days_left))['owner_brain']
    assert (owner['percent'], owner['max_effort'], owner.get('force_base', False)) == (percent, effort, force)


def test_steps_up_at_once_never_down_before_the_reset_then_restores_the_target():
    config = run(cfg(percent=20), (72, 4), (86, 3, NOW + 3600))
    assert (config['owner_brain']['percent'], config['owner_brain']['max_effort']) == (0, 'medium')
    # A day before the reset nothing steps down, even where the 70% rule alone would no longer apply.
    config = run(config, (87, 1, NOW + DAY))
    assert config['quota_governor']['level'] == 2
    # The weekly window resets: its reset time jumps a week ahead and usage is low again.
    config = run(config, (3, 7, NOW + 3 * DAY))
    owner, state = config['owner_brain'], config['quota_governor']
    assert (owner['percent'], owner['max_effort'], 'force_base' in owner, state['level']) == (20, 'xhigh', False, 0)
    assert 'reset_detected' in state['history'][-1]['events']


def test_base_only_clears_itself_at_the_reset():
    config = run(cfg(), (97, 2))
    assert config['owner_brain']['force_base'] is True
    config = run(config, (1, 7, NOW + 2 * DAY))
    assert 'force_base' not in config['owner_brain'] and config['owner_brain']['percent'] == 20


def test_a_target_written_with_the_enable_flag_wins_over_the_manual_zero_of_today():
    config = cfg(percent=0, target={'percent': 20, 'max_effort': 'xhigh'})
    config = run(config, (87, 2.9), (2, 7, NOW + 3 * DAY))
    assert config['owner_brain']['percent'] == 20


def test_a_founder_edit_while_stepped_down_becomes_the_target_and_the_history_says_so():
    config = run(cfg(percent=20), (75, 4))
    config['owner_brain']['percent'] = 40
    config = run(config, (76, 4, NOW + 600))
    assert config['owner_brain']['percent'] == 0 and config['quota_governor']['target']['percent'] == 40
    assert 'target_changed' in config['quota_governor']['history'][-1]['events']
    assert run(config, (1, 7, NOW + 3 * DAY))['owner_brain']['percent'] == 40


def test_disabling_a_governor_that_holds_the_brain_down_restores_the_target_once():
    config = run(cfg(percent=20), (97, 3))
    config['quota_governor']['enabled'] = False
    config = governor.apply(config, quota(97, 3), at=NOW + 60)
    assert config['owner_brain']['percent'] == 20 and 'force_base' not in config['owner_brain']
    assert governor.apply(config, quota(97, 3), at=NOW + 120) is config


def test_every_change_is_audited_in_a_bounded_history():
    config = cfg()
    for i in range(40):
        config = run(config, (96, 3, NOW + i * 7 * DAY + 1), (5, 10, NOW + (i + 1) * 7 * DAY))
    history = config['quota_governor']['history']
    assert len(history) == governor.HISTORY
    assert {'at', 'events', 'level', 'used_percent', 'target', 'applied'} <= set(history[-1])


def test_base_only_forces_the_base_brain_for_every_conversation():
    config = cfg(percent=100)
    assert brain.brain_for(config, 'c1') == 'owner'
    config['owner_brain']['force_base'] = True
    assert brain.brain_for(config, 'c1') == 'base'
