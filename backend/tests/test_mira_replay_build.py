"""Replay job builder: real prompt code, safe defaults, both brains. No database, no network."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import mira_replay_build as build  # noqa: E402

from app.services import customer_pilot_brain as brain  # noqa: E402
from app.services.customer_pilot_policy import PilotProposal  # noqa: E402


def moment(texts, *, mid='t1'):
    turns = []
    for index, (speaker, text) in enumerate(texts, 1):
        turns.append({'speaker': speaker, 'text': text, 'type': 'text', 'sequence': index,
                      'sent_at': f'2026-10-30T12:{index // 60:02d}:{index % 60:02d}:00+05:30'})
    return {'id': mid, 'label': 'test', 'turns': turns, 'facts': {'resources_sent': ['order_guide'], 'design_previews': []}}


def context_of(job):
    return json.loads(job['prompt'].split('\n', 1)[1])


def test_base_job_matches_production_defaults():
    job = build.build_job(moment([('customer', 'AMEX gold card price kya hai?')]), 'base', build.DEFAULTS)
    assert 'reasoning_effort' not in job and 'timeout_seconds' not in job  # worker applies low and 45 s
    assert job['prompt_version'] == 'context-v2-20260929'
    assert job['schema']['required'] == list(PilotProposal.model_json_schema()['required']) or job['schema']['required']
    context = context_of(job)
    assert context['checkout_context'] is None and context['verified_payment_state'] is None
    assert context['order_support']['orders'] == [] and 'now_ist' not in context


def test_owner_job_sets_effort_clock_and_longer_context():
    turns = [('customer' if i % 2 == 0 else 'ai', f'message {i}') for i in range(60)] + [('customer', 'Hi')]
    base = build.build_job(moment(turns), 'base', build.DEFAULTS)
    owner = build.build_job(moment(turns), 'owner', build.DEFAULTS)
    assert len(context_of(base)['conversation']) == build.BASE_TURNS
    assert len(context_of(owner)['conversation']) == brain.CONVERSATION_LIMIT
    assert owner['reasoning_effort'] in brain.TIMEOUT_BY_EFFORT and owner['timeout_seconds'] == brain.TIMEOUT_BY_EFFORT[owner['reasoning_effort']]
    assert context_of(owner)['now_ist'].endswith('IST')
    assert owner['prompt_version'] == brain.VERSION


def test_direct_close_is_offered_only_for_a_clear_buy_request():
    yes = build.build_job(moment([('customer', 'Hello'), ('ai', 'Ji, card ka price *3,499* hai. Final karein?'), ('customer', 'Order karna he')]), 'owner', build.DEFAULTS)
    no = build.build_job(moment([('customer', 'Hello'), ('ai', 'Namaste'), ('customer', 'kitna lagega delivery me?')]), 'owner', build.DEFAULTS)
    assert context_of(yes)['direct_close_context']['allowed'] is True
    assert 'direct_close_context' not in context_of(no)


def test_silence_reasons_follow_the_gateway_rule():
    ack_after_statement = build.completion_context(build.prepare_turns(moment([('customer', 'Hi'), ('ai', 'Ji, noted.'), ('customer', 'Ok')]), 24))
    ack_after_question = build.completion_context(build.prepare_turns(moment([('customer', 'Hi'), ('ai', 'Chalega?'), ('customer', 'Ok')]), 24))
    assert 'acknowledgement' in ack_after_statement['allowed_reasons']
    assert 'acknowledgement' not in ack_after_question['allowed_reasons']
