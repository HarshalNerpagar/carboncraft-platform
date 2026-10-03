"""No-model checks for review redaction, evidence limits and sampling."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS
from uuid import uuid4

import pytest

from app.services import customer_pilot_learning_analysis as analysis


@pytest.mark.parametrize('text,secret', [
    ('Call +91 98765 43210 tomorrow', '98765'),
    ('Email jane@example.test', 'jane'),
    ('Payment https://pay.example.test/private?token=secretvalue', 'secretvalue'),
    ('Form forms.example.xyz/path?token=hiddenvalue', 'hiddenvalue'),
    ('Card 4111 1111 1111 1111 CVV 123', '4111'),
    ('Address: 17 Green Meadows\nNear the park\nPune 411001', 'Green Meadows'),
    ('19 Orchard Street, Exampletown', 'Orchard'),
    ('UPI id: private-person@bank', 'private-person'),
    ('Order CC-2610-0001 is ready', '2610'),
])
def test_sensitive_text_is_omitted(text, secret):
    assert secret not in analysis.scrub(text)


def test_names_and_long_text_minimized_but_normal_business_meaning_remains():
    assert analysis.scrub('Jane Customer asks the price', ['Jane Customer']) == '[person] asks the price'
    assert analysis.scrub('Please send the payment request; I accept ₹1,000 advance') == 'Please send the payment request; I accept ₹1,000 advance'
    assert len(analysis.scrub('x' * 5000)) == 800


def test_sampling_is_unique_balanced_and_rotates_by_review():
    rows = [NS(id=uuid4(), categories=[kind]) for kind in ('staff', 'failure', 'human', 'paid', 'ordinary') for _ in range(20)]
    first, again, later = [analysis.choose_cases(rows, key) for key in ['review-a', 'review-a', 'review-b']]
    assert [r.id for r in first] == [r.id for r in again]
    assert [r.id for r in first] != [r.id for r in later]
    assert len({r.id for r in first}) == 12
    assert {k: sum(k in r.categories for r in first) for k in ('staff', 'failure', 'human', 'paid', 'ordinary')} == {
        'staff': 3, 'failure': 2, 'human': 2, 'paid': 2, 'ordinary': 3}


def test_sampling_redistributes_empty_categories():
    rows = [NS(id=uuid4(), categories=['staff', 'paid']) for _ in range(20)]
    assert len({r.id for r in analysis.choose_cases(rows, 'same')}) == 12


def test_public_view_never_exposes_leases_or_prompt():
    view = analysis.public_view({'status': 'running', 'lease_token': 'secret', 'leased_until': 'hidden',
        'prompt': 'private', 'prompt_sha256': 'hash', 'coverage': {'cases_sampled': 2}})
    assert set(view) == {'status', 'attempts', 'attempt_usage', 'coverage', 'automatic_publication'}
    assert view['automatic_publication'] is False


@pytest.mark.parametrize('mode,reason', [('disabled', 'disabled'), ('scope', 'scope_or_model_changed'),
    ('unavailable', 'runtime_unavailable'), ('unknown', 'quota_unknown'), ('reserved', 'quota_reserved_for_customers'), ('ready', None)])
def test_gate_prioritizes_available_customer_capacity(mode, reason):
    at = datetime.now(timezone.utc)
    cfg = {'enabled': True, 'learning_review': {'enabled': True}, 'brand_id': 'b', 'channel_id': 'c',
        'model': 'gpt-6-astra', 'runtime_health': {'state': 'ready', 'quota': {'primary': {
            'used_percent': 10, 'window_minutes': 10080, 'resets_at': int((at + timedelta(days=7)).timestamp())}}}}
    report = {'scope': {'brand_id': 'b', 'channel_id': 'c'}}
    if mode == 'disabled': cfg['enabled'] = False
    if mode == 'scope': cfg['brand_id'] = 'other'
    if mode == 'unavailable': cfg['runtime_health']['state'] = 'authentication'
    if mode == 'unknown': cfg['runtime_health']['quota'] = {}
    if mode == 'reserved': cfg['runtime_health']['quota']['primary']['used_percent'] = 85
    assert analysis.gate(cfg, report, at) == reason


def test_usage_records_known_and_unknown_attempts_without_double_counting():
    value = {'attempts': 1, 'model': 'gpt-6-astra'}
    analysis.record_usage(value, 'issued')
    assert value['attempt_usage'][0]['reported'] is False
    analysis.record_usage(value, 'lease_expired_usage_unknown')
    value['attempts'] = 2
    analysis.record_usage(value, 'issued')
    analysis.record_usage(value, 'completed', {'input_tokens': 123, 'secret': 'no'}, reported=True)
    assert len(value['attempt_usage']) == 2
    assert value['attempt_usage'][0]['metrics'] == {}
    assert value['attempt_usage'][1]['metrics'] == {'input_tokens': 123}
