"""The worker's instruction caps must never be reached silently.

policy_invalid is non-retryable: crossing the cap stops every reply on that
path with no alert. These tests fail first, in the suite, instead. The policy is
one argv item (the worker measures raw bytes, 125,000, and the escaped
"developer_instructions=..." form, 130,000), so both are checked here.
"""
import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

from app.services import customer_pilot as cp
from app.services import customer_pilot_brain as brain
from app.services import customer_pilot_lessons as lessons
from app.services.customer_pilot_collaboration import PRIVATE_POLICY
from app.services.customer_pilot_learning import prepare_context
from app.services.customer_pilot_prompt import (BASE_BYTE_BUDGET, BASE_BYTE_CAP, CONTEXT_MARKER, DEVELOPER_ARGV_BUDGET,
    DESIGN_INDEX_HEADER, DEVELOPER_ARGV_CAP, DEVELOPER_BYTE_BUDGET, DEVELOPER_BYTE_CAP, RELEASABLE_FACTS, argv_bytes, fit_business_facts,
    inference_payload, private_base_policy)

WORKER_SOURCE = Path(__file__).resolve().parents[2] / 'customer-pilot' / 'worker.py'


def _worker():
    """The real worker module, when its source is beside the backend (repo checkout, or mounted at /customer-pilot)."""
    if not WORKER_SOURCE.exists():
        pytest.skip('customer-pilot/worker.py is not mounted in this environment')
    sys.path.insert(0, str(WORKER_SOURCE.parent))
    try:
        spec = importlib.util.spec_from_file_location('pilot_worker_under_test', WORKER_SOURCE)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(WORKER_SOURCE.parent))
    return module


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
    assert argv_bytes(_developer(PATHS[name]())) <= DEVELOPER_ARGV_BUDGET


def test_budgets_sit_below_the_caps_and_the_caps_mirror_the_worker():
    assert DEVELOPER_BYTE_BUDGET < DEVELOPER_BYTE_CAP and DEVELOPER_ARGV_BUDGET < DEVELOPER_ARGV_CAP
    assert (BASE_BYTE_BUDGET, BASE_BYTE_CAP) == (DEVELOPER_BYTE_BUDGET, DEVELOPER_BYTE_CAP)
    assert DEVELOPER_ARGV_CAP + 1 < 131_072   # one argv string, with its NUL, must stay under the Linux limit
    if WORKER_SOURCE.exists():
        source = WORKER_SOURCE.read_text()
        raw = int(re.search(r'^MAX_POLICY_BYTES = ([\d_]+)', source, re.M).group(1).replace('_', ''))
        argv = int(re.search(r'^MAX_POLICY_ARGV_BYTES = ([\d_]+)', source, re.M).group(1).replace('_', ''))
        assert (raw, argv) == (DEVELOPER_BYTE_CAP, DEVELOPER_ARGV_CAP)


def _owner_developer(taught=None, **data):
    base = {'business_memory': brain.adapt_business(cp.business_memory()), 'conversation': [], 'approved_catalogue': [],
        '_owner_control': {'effort': 'high', 'timeout': 90}, **data}
    if taught:
        base['_owner_lessons'] = taught
    return inference_payload(cp.OWNER_POLICY + '\n' + CONTEXT_MARKER + json.dumps(base), [], {'type': 'object'}, 'm')


def _realistic_lessons(count=60):
    # Owner-written lines mix quotes and Hinglish, and each line ends in a newline, so the block escapes like real data.
    entries = [{'id': f'{i:08x}', 'founder': i % 5 == 0, 'at': f'2026-10-{i % 28 + 1:02d}T00:00:00+00:00',
                'line': f'- [{i:08x}] When the customer says "ok, will tell" and goes quiet: ' + 'send one helpful line, not "any update?". ' * 8}
               for i in range(count)]
    return {'block': lessons.render(entries), 'entries': entries}


def test_largest_realistic_owner_message_passes_the_workers_own_validation():
    """Owner policy + all facts + whole design index + every situational section + a full lessons block."""
    worker = _worker()
    everything = dict(is_followup=True, preview_turn=True, order_support={'orders': [{'order_number': 'CC-2026-0001'}]})
    bare = _owner_developer(**everything)['developer_instructions']
    taught = _realistic_lessons()
    assert len(taught['block'].encode()) <= lessons.BLOCK_BYTES and len(taught['block'].encode()) > 10_000   # a full block
    job = _owner_developer(taught, **everything)
    developer = job['developer_instructions']
    assert lessons.HEADER in developer and job['lessons_version'] == lessons.fingerprint(taught['block'])
    assert taught['block'] in developer                               # the whole block, nothing trimmed
    assert len(json.loads(developer.split(DESIGN_INDEX_HEADER)[1].split('\n')[0])) == len(cp.catalogue())   # the whole index
    worker.validate_policy(developer)                                  # the worker's own check: raw and escaped
    assert len(developer.encode()) <= DEVELOPER_BYTE_BUDGET and argv_bytes(developer) <= DEVELOPER_ARGV_BUDGET
    assert len(developer.encode()) - len(bare.encode()) == len(taught['block'].encode()) + 1
    # With room to spare for growth: the lessons block could still double before the budget is reached.
    assert DEVELOPER_BYTE_BUDGET - len(developer.encode()) > 12_000


def test_lessons_are_trimmed_by_the_escaped_argv_size_too(monkeypatch):
    """A block heavy in quotes is small raw but large escaped: the argv budget, not the raw one, must bind."""
    heavy = [{'id': f'{i:08x}', 'founder': False, 'at': f'2026-10-{i % 28 + 1:02d}T00:00:00+00:00',
              'line': f'- [{i:08x}] ' + '"' * 380} for i in range(30)]
    taught = {'block': lessons.render(heavy), 'entries': heavy}
    plain = _owner_developer()['developer_instructions']
    monkeypatch.setattr('app.services.customer_pilot_prompt.DEVELOPER_ARGV_BUDGET', argv_bytes(plain) + 3000)
    developer = _owner_developer(taught)['developer_instructions']
    assert lessons.HEADER in developer and developer.count('"' * 380) >= 1
    assert argv_bytes(developer) <= argv_bytes(plain) + 3000
    assert len(developer.encode()) < DEVELOPER_BYTE_BUDGET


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
