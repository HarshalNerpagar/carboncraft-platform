"""The worker's 60,000-byte instruction cap must never be reached silently.

policy_invalid is non-retryable: crossing the cap stops every reply on that
path with no alert. These tests fail first, in the suite, instead.
"""
import json

import pytest

from app.services import customer_pilot as cp
from app.services.customer_pilot_collaboration import PRIVATE_POLICY
from app.services.customer_pilot_learning import prepare_context
from app.services.customer_pilot_prompt import (CONTEXT_MARKER, DEVELOPER_BYTE_BUDGET, DEVELOPER_BYTE_CAP,
    RELEASABLE_FACTS, fit_business_facts, inference_payload, private_base_policy)


def _developer(policy):
    # Built exactly as prompt_for does, including the learning transform.
    data = prepare_context({'business_memory': cp.business_memory(), 'memory': '', 'conversation': []})
    prompt = policy + CONTEXT_MARKER + json.dumps(data, ensure_ascii=False)
    return inference_payload(prompt, [], {'type': 'object'}, 'm')['developer_instructions']


PATHS = {
    'chat': lambda: cp.SYSTEM_PROMPT + '\n',
    'staff': lambda: private_base_policy(cp.SYSTEM_PROMPT) + PRIVATE_POLICY,
}


@pytest.mark.parametrize('name', sorted(PATHS))
def test_production_policy_fits_budget_without_releasing_facts(name):
    size = len(_developer(PATHS[name]()).encode('utf-8'))
    assert size <= DEVELOPER_BYTE_BUDGET, (
        f'{name} developer_instructions is {size} bytes, over the {DEVELOPER_BYTE_BUDGET} budget. '
        f'Approved facts are now being released at runtime. Shorten policy text instead.')
    assert DEVELOPER_BYTE_CAP - size >= 1000, f'{name} has only {DEVELOPER_BYTE_CAP - size} bytes to the worker cap'


def test_fit_is_byte_identical_when_under_budget():
    business = cp.business_memory()
    plain = json.dumps(business, ensure_ascii=False, separators=(',', ':'))
    assert fit_business_facts('h', business, 't') == plain


def test_over_budget_releases_only_releasable_facts_and_keeps_policy_text():
    business = cp.business_memory()
    head = 'POLICY SAFETY LINE ' + 'x' * (DEVELOPER_BYTE_BUDGET - 9000) + '\nAPPROVED BUSINESS FACTS:\n'
    tail = '\nNever invent payment, account or secure-form links.'
    kept = json.loads(fit_business_facts(head, business, tail))
    released = set(business) - set(kept)
    assert released and released <= set(RELEASABLE_FACTS)
    for protected in ('pending_owner_confirmation', 'confirmed_functions', 'back_side_customisation',
                      'estimated_journey_days', 'product_and_service_facts', 'trust'):
        if protected in business:
            assert kept[protected] == business[protected]


def test_policy_text_is_never_trimmed_even_past_the_cap():
    prompt = 'S' * (DEVELOPER_BYTE_CAP + 10) + '\n' + CONTEXT_MARKER + json.dumps({'business_memory': cp.business_memory()})
    developer = inference_payload(prompt, [], {'type': 'object'}, 'm')['developer_instructions']
    assert developer.startswith('S' * (DEVELOPER_BYTE_CAP + 10))
    assert 'Never invent payment, account or secure-form links.' in developer
