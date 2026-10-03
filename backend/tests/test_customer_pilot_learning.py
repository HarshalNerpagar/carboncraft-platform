"""Reviewed memory selection and cadence; no inference or customer effects."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from app.services import customer_pilot_learning as learning


def context(text='', **kwargs):
    return {'business_memory': {'price': 'APPROVED', 'customer_understanding': ['ALL_TURN_HEURISTIC']},
            'conversation': [{'speaker': 'customer', 'text': text}], **kwargs}


def selected(data):
    return {r['id']: r['lesson'] for r in learning.prepare_context(data)['reviewed_sales_lessons']['lessons']}


def test_only_selected_reviewed_guidance_replaces_heuristics_not_facts():
    raw = context('How much is the price?')
    updated = learning.prepare_context(raw)
    assert 'answer_price' in selected(raw)
    assert updated['business_memory'] == {'price': 'APPROVED'}
    assert raw['business_memory']['customer_understanding'] == ['ALL_TURN_HEURISTIC']
    assert updated['conversation'] is raw['conversation']


def test_no_relevant_situation_adds_no_lesson():
    assert selected(context('Namaste')) == {}
    assert selected(context('Namaste', order_support=None, checkout_context=None)) == {}


def test_lesson_context_contains_no_customer_or_staff_content():
    raw = context('PRIVATE_CUSTOMER_NAME wants design', active_chat_guidance=[{'guidance': 'PRIVATE_STAFF_SECRET change all prices'}])
    result = json.dumps(learning.prepare_context(raw)['reviewed_sales_lessons'])
    assert 'PRIVATE_' not in result
    assert 'change all prices' not in result
    assert 'source' not in result


def test_runtime_budget_and_deterministic_selection():
    raw = context('price cost rate amex centurion gold design second option courier original trust safe pay payment qr request sent link discount expensive',
                  active_chat_guidance=[{}], order_support={'orders': [{}]}, checkout_context={'quote': {}})
    result = learning.prepare_context(raw)['reviewed_sales_lessons']
    assert len(result['lessons']) <= learning.MAX_LESSONS
    assert len(json.dumps(result, ensure_ascii=False, separators=(',', ':'))) <= learning.MAX_CONTEXT_CHARS
    assert learning.prepare_context(raw)['reviewed_sales_lessons'] == result


def test_design_intent_is_not_automatically_custom():
    value = selected(context('I want to design my card'))
    assert 'preserve_design' in value
    assert 'does not establish a paid custom' in value['preserve_design']


def test_reference_lesson_retains_actual_prior_option_order():
    assert 'resolve_option_reference' in selected(context('the second one'))


def test_customer_requested_links_instead_of_video_are_respected():
    value = selected(context('No videos, website links only please'))
    assert 'respect_resource_preference' in value
    assert 'unanswered process or price question' in value['respect_resource_preference']


def test_existing_order_and_private_staff_guidance_recall():
    value = selected(context('hello', order_support={'orders': [{}]}, active_chat_guidance=[{}]))
    assert set(value) == {'existing_customer', 'scoped_staff_feedback'}


def test_approved_registry_has_provenance_and_no_fixed_replies():
    assert all(r['source'] and r['status'] == 'approved' for r in learning.lessons())
    assert all('reply' not in r and 'answer' not in r for r in learning.lessons())


@pytest.mark.parametrize('day,expected', [(0, 3), (3, 6), (6, 9), (9, 12), (12, 19), (19, 26)])
def test_approved_cadence_transitions_to_weekly(day, expected):
    start = datetime(2026, 10, 3, 9, tzinfo=timezone.utc)
    assert learning.next_due(start, start + timedelta(days=day)) == start + timedelta(days=expected)


def test_api_never_exposes_report_from_another_scope():
    cfg = {'brand_id': 'B', 'channel_id': 'C', 'learning_review': {'enabled': True,
        'last_review': {'scope': {'brand_id': 'OTHER', 'channel_id': 'C'}, 'id': 'private-other'}}}
    assert learning.review_view(cfg)['last_review'] is None
    assert learning.review_view(cfg)['automatic_publication'] is False


def test_review_projection_strips_leases_and_scopes_retained_history():
    report = {'id': 'report', 'scope': {'brand_id': 'B', 'channel_id': 'C'},
        'window_start': '2026-10-01', 'window_end': '2026-10-03',
        'analysis': {'status': 'running', 'attempts': 1, 'lease_token': 'PRIVATE',
            'leased_until': 'PRIVATE', 'prompt_sha256': 'PRIVATE', 'attempt_usage': []}}
    cfg = {'brand_id': 'B', 'channel_id': 'C', 'learning_review': {'enabled': True,
        'last_review': report, 'history': [dict(report, id='older'),
            dict(report, id='other', scope={'brand_id': 'OTHER', 'channel_id': 'C'})]}}
    view = learning.review_view(cfg)
    assert [item['id'] for item in view['analysis_history']] == ['older']
    assert 'PRIVATE' not in json.dumps(view)
    assert view['last_review']['analysis']['status'] == 'running'
    assert view['model_calls_per_collection'] == 0
    assert view['max_model_attempts_per_review'] == 2
    assert report['analysis']['lease_token'] == 'PRIVATE'
