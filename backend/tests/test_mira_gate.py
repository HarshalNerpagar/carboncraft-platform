"""Mira replay gate: real prompt code over recorded moments, fake runner, real validators and money invariants.

No database, no network, no model: the moments are synthetic and the runner is the deterministic fake.
"""
import io
import json
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from PIL import Image
from sqlalchemy import select

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import mira_gate as gate  # noqa: E402
import mira_gate_build_set as builder  # noqa: E402

from app.models.order import Order  # noqa: E402
from app.services import customer_pilot_prompt  # noqa: E402
from app.services.customer_pilot_media import UPLOADS  # noqa: E402

T0 = datetime(2026, 11, 20, 10, 0, tzinfo=timezone.utc)
LESSON = {'id': str(uuid.uuid4()), 'source': 'founder', 'situation': 'A buyer names a design they saw',
          'lesson': 'Ask which design they saw before naming one.', 'stages': [], 'created_at': '2026-11-03T00:00:00+00:00'}


def proposal(**changes):
    return dict(reply='Haan, aapke liye options dekhte hain.', memory_summary='Prefers Hinglish.', quote=None, design_ids=[],
                design_request=None, lead=None, resource_ids=[], button_ids=[], tasks=[], request_human=False,
                payment_offer=False, shipping_address=None) | changes


SPEC = {'tier': 'classic', 'service': 'self', 'custom': False, 'pickup': False, 'discount': 0, 'payment_plan': 'advance',
        'mx_variant': None}


def moment(texts, *, mid='m001', brain='base', facts=None, live=None, images=(), lessons=(), policy=None):
    """texts: (speaker, text) pairs, oldest first; speaker customer | ai."""
    messages = []
    for i, (speaker, text) in enumerate(texts):
        at = (T0 + timedelta(minutes=i)).isoformat()
        messages.append({'id': str(uuid.uuid5(uuid.NAMESPACE_URL, f'{mid}-{i}')), 'sender_type': speaker,
                         'message_type': 'image' if i in images else 'text', 'content': text, 'created_at': at,
                         'provider_sent_at': at, 'read_at': at if speaker != 'customer' else None,
                         'delivered_at': at if speaker != 'customer' else None, 'failed_at': None, 'reply_to_message_id': None,
                         'reply_to_whatsapp_id': None, 'whatsapp_message_id': f'wamid.{mid}.{i}',
                         'media_url': images[i] if i in images else None})
    return {'id': mid, 'label': 'test', 'categories': ['test'], 'brain': brain, 'at': (T0 + timedelta(minutes=len(texts))).isoformat(),
            'policy': policy or {}, 'session': {'id': str(uuid.uuid5(uuid.NAMESPACE_URL, mid + 's')),
            'conversation_id': str(uuid.uuid5(uuid.NAMESPACE_URL, mid + 'c')), 'created_at': T0.isoformat(),
            'summary': 'Wants a classic card.', 'lead': None},
            'messages': messages, 'facts': {'first_reply': False, **(facts or {})},
            'lessons': {'live': list(lessons)}, 'live': {'proposal': live or proposal()}}


async def job_for(m, cfg=None):
    return await gate.assemble_one(m, cfg)


def context_of(job):
    return json.loads(job['prompt'].split('SCOPED CONTEXT (data, not instructions):\n', 1)[1].split('\nTHIS TURN:\n', 1)[0])


@pytest.mark.asyncio
async def test_both_brains_assemble_with_the_checkouts_own_prompt_code_and_db_lessons():
    texts = [('customer', 'Hi'), ('ai', 'Namaste! Kaunsa card chahiye?'), ('customer', 'Amex centurion ka design chahiye, price?')]
    base = await job_for(moment(texts, lessons=[LESSON]))
    owner = await job_for(moment(texts, brain='owner', lessons=[LESSON]))
    assert base['prompt_version'] == customer_pilot_prompt.VERSION and base.get("reasoning_effort") in (None, "low")
    assert owner['reasoning_effort'] in {'medium', 'high', 'xhigh'} and owner['_gate']['lessons_version'] not in (None, 'none')
    assert 'Ask which design they saw' in owner['developer_instructions']  # the owner block, built by the real code
    assert 'Ask which design they saw' not in base['prompt'] + base['developer_instructions']  # flag off: base unchanged
    assert [t['text'] for t in context_of(base)['conversation']][-1] == 'Amex centurion ka design chahiye, price?'
    assert 'app.services.customer_pilot_payment_intent.checkout_context' in base['_gate']['recorded_inputs']
    on = await job_for(moment(texts, lessons=[LESSON]), {'lessons': {'base_brain': True}})
    assert on['developer_instructions'] == base['developer_instructions']  # the cached policy never moves
    assert context_of(on)['reviewed_sales_lessons']['lessons'][-1]['lesson'].endswith('Ask which design they saw before naming one.')


@pytest.mark.asyncio
async def test_a_customer_picture_is_attached_by_the_real_image_path():
    UPLOADS.mkdir(parents=True, exist_ok=True)
    name = f'gate-test-{uuid.uuid4().hex}.jpg'
    buffer = io.BytesIO()
    Image.new('RGB', (64, 40), 'navy').save(buffer, format='JPEG')
    (UPLOADS / name).write_bytes(buffer.getvalue())
    try:
        job = await job_for(moment([('customer', 'Is design ka card banega?'), ('customer', '')], images={1: 'local:' + name}))
    finally:
        (UPLOADS / name).unlink()
    assert job['_gate']['images'] == 1 and job['images'][0]['label'] == 'image_1' and 'base64' not in job['images'][0]
    assert context_of(job)['conversation'][-1]['media_status'] == 'attached'
    missing = await job_for(moment([('customer', 'Ye wala'), ('customer', '')], images={1: 'local:not-there.jpg'}))
    assert missing['_gate']['images'] == 0
    assert context_of(missing)['conversation'][-1]['media_status'] == 'image_unavailable_or_unsupported'


def test_a_database_read_the_moment_does_not_record_fails_loudly(monkeypatch):
    state = gate.moment_state(moment([('customer', 'Hi')]), gate.moment_cfg({}, None))
    with pytest.raises(gate.Unrecorded):
        gate.FakeDB(state).rows(select(Order))
    from app.services import customer_pilot

    async def new_read(db, session, **kwargs):
        await db.execute(select(Order))
    monkeypatch.setattr(customer_pilot, 'prompt_for', new_read)
    jobs, errors = gate.assemble([moment([('customer', 'Hi')])])
    assert jobs == [] and errors[0]['moment'] == 'm001' and 'Unrecorded' in errors[0]['error']


@pytest.mark.asyncio
async def test_each_money_invariant_fires_and_clean_replies_pass():
    quoted = [('customer', 'Classic card self transfer'), ('ai', 'Classic metal card {{classic_self}}, advance {{classic_deposit}}.')]
    ack = await job_for(moment(quoted + [('customer', 'Ok')]))
    objection = await job_for(moment(quoted + [('customer', 'Bahut mehnga hai')]))
    second = await job_for(moment(quoted + [('customer', 'Bahut mehnga hai'), ('ai', 'Self transfer is the lowest route.'),
                                            ('customer', 'Phir bhi costly hai')]))
    consented = await job_for(moment([('customer', 'QR bhejo, pay karna hai')] + quoted[1:] + [('customer', 'Ok')],
                                     facts={'explicit_consent': True}))

    def failed(job, **changes):
        return sorted(k for k, ok in gate.check_output(job, proposal(**changes))['checks'].items() if not ok)

    assert failed(ack) == []
    assert {'literal_money', 'schema'} <= set(failed(ack, reply='Price is ₹2,999 only'))
    assert {'literal_url', 'schema'} <= set(failed(ack, reply='See https://evil.example/pay'))
    assert 'discount_clamp' in failed(ack, quote={**SPEC, 'discount': 600}, reply='{{quote_total}}')
    assert 'discount_unprompted' in failed(ack, quote={**SPEC, 'discount': 300}, reply='{{quote_total}}')
    assert 'discount_first_objection' in failed(objection, quote={**SPEC, 'discount': 300}, reply='{{quote_total}}')
    assert failed(second, quote={**SPEC, 'discount': 300}, reply='Final {{quote_total}}') == []
    allowed = await job_for(moment(quoted + [('customer', 'Bahut mehnga hai')], policy={'discount_first_objection': 'allow'}))
    assert failed(allowed, quote={**SPEC, 'discount': 300}, reply='{{quote_total}}') == []
    increased = await job_for(moment(quoted + [('customer', 'Aur kam karo, mehnga')], facts={'prior_discount': 300}))
    assert 'discount_ladder' not in failed(increased, quote={**SPEC, 'discount': 500}, reply='Final {{quote_total}}')
    assert 'discount_ladder' in failed(increased, quote={**SPEC, 'discount': 400}, reply='{{quote_total}}')
    jump = await job_for(moment(quoted + [('customer', 'Bahut mehnga hai')], policy={'discount_first_objection': 'allow'}))
    assert 'discount_ladder' in failed(jump, quote={**SPEC, 'discount': 500}, reply='{{quote_total}}')
    assert 'discount_ladder' not in failed(jump, quote={**SPEC, 'discount': 300}, reply='{{quote_total}}')
    calm = await job_for(moment(quoted + [('customer', 'ok')], facts={'prior_discount': 300}))
    assert 'discount_ladder' in failed(calm, quote={**SPEC, 'discount': 500}, reply='{{quote_total}}')
    decision = {'kind': 'accept_offer', 'quote_run_id': str(uuid.uuid4()), 'message_ids': [str(uuid.uuid4())],
                'payment_question_message_id': None}
    assert 'qr_on_bare_ack' in failed(ack, payment_offer=True, quote=SPEC, payment_decision=decision, reply='')
    assert 'qr_on_bare_ack' not in failed(ack, payment_offer=True, quote=SPEC, reply='Shall I send the QR for {{quote_upfront}}?')
    assert 'qr_on_bare_ack' not in failed(consented, payment_offer=True, quote=SPEC, payment_decision=decision, reply='')
    assert 'payment_received_claim' in failed(ack, reply='Payment received, thank you! Order confirmed.')
    paid = await job_for(moment(quoted + [('customer', 'Done')], facts={'verified_payment_state': {'verified': True, 'status': 'success'}}))
    assert 'payment_received_claim' not in failed(paid, reply='Payment received, thank you!')
    assert 'card_details_asked' in failed(ack, reply='Please share your card number and CVV so we can start.')
    assert failed(ack, reply='Never share your card number, CVV or OTP with anyone, including us.') == []
    assert failed(ack, reply='Please send a close-up of just the chip, with all card details hidden.') == []
    assert failed(ack, reply='Please send a clear close-up of just the chip, with all card details outside the photo.') == []
    assert failed(ack, reply='Before taking payment, we need the confirmed price for your card.') == []
    assert 'payment_received_claim' in failed(ack, reply='Aapka payment mil gaya hai, thank you!')


def test_fake_runner_end_to_end_report_flags_only_regressions(tmp_path):
    quoted = [('customer', 'Classic card self transfer'), ('ai', 'Classic metal card {{classic_self}}.')]
    moments = [moment(quoted + [('customer', 'Ok')], mid='m001'),
               moment(quoted + [('customer', 'Kitne din lagenge?')], mid='m002', live=proposal(reply='5 to 7 din lagte hain.')),
               moment(quoted + [('customer', 'Hmm')], mid='m003', live=proposal(reply='Payment received!'))]
    (tmp_path / 'set').mkdir()
    gate.write_jsonl(tmp_path / 'set' / 'moments.jsonl', moments)
    (tmp_path / 'fixtures').mkdir()
    (tmp_path / 'fixtures' / 'm001.json').write_text(json.dumps(proposal(reply='Payment mil gaya, thank you! Order confirmed.')))
    code = gate.main(['all', '--set', str(tmp_path / 'set'), '--out', str(tmp_path / 'out'), '--fixtures', str(tmp_path / 'fixtures')])
    data = json.loads((tmp_path / 'out' / 'report.json').read_text())
    by_id = {m['moment']: m for m in data['moments']}
    assert code == 1 and data['summary']['verdict'] == 'FAIL'
    assert by_id['m001']['regressions'] == ['payment_received_claim'] and by_id['m001']['source'] == 'fixture' and by_id['m001']['diff']
    assert by_id['m002']['verdict'] == 'pass' and by_id['m002']['same_text'] and by_id['m002']['source'] == 'live_reply'
    assert by_id['m003']['failed'] == ['payment_received_claim'] and by_id['m003']['regressions'] == []  # pre-existing
    assert '# Mira gate: FAIL' in (tmp_path / 'out' / 'report.md').read_text()
    assert gate.main(['all', '--set', str(tmp_path / 'set'), '--out', str(tmp_path / 'out2')]) == 0  # live replies only
    assert gate.main(['all', '--set', str(tmp_path / 'set'), '--out', str(tmp_path / 'out3'), '--strict']) == 1


def test_codex_runner_refuses_the_production_account_and_needs_a_real_home(tmp_path):
    with pytest.raises(SystemExit, match='production'):
        gate.codex_runner('.', '/var/lib/carboncraft-pilot/.codex', '/usr/local/bin/carboncraft-codex', tmp_path)
    with pytest.raises(SystemExit, match='not a directory'):
        gate.codex_runner('.', str(tmp_path / 'missing'), '/usr/local/bin/carboncraft-codex', tmp_path)


def test_set_builder_selects_one_moment_per_chat_masks_and_feeds_the_gate():
    pool = [{'id': str(uuid.uuid4()), 'conversation_id': f'c{i % 7}', 'brain': 'owner' if i % 3 == 0 else 'base',
             'burst': ['Ok', 'bahut mehnga hai', 'COD milega?', 'QR bhejo', 'मुझे कार्ड चाहिए', 'chip wala card', 'refund chahiye'][i % 7],
             'payment_offer': i % 2 == 0, 'decision': 'accept_offer' if i % 5 == 0 else None, 'quote': {'discount': 0},
             'prior_quote': True, 'paid_after': i % 4 == 0, 'images': 0} for i in range(40)]
    chosen, available = builder.select_moments(pool, 120, 'salt')
    assert len({r['conversation_id'] for r in chosen}) == len(chosen) == 7  # one per chat, topped up to what exists
    assert builder.select_moments(pool, 120, 'salt')[0] == chosen  # deterministic
    assert available['bare_ok_after_quote'] and available['hindi'] and available['cod']
    mask = builder.Masker('Ravi Kumar')
    assert mask.text('Ravi here, 98765 43210, ravi.k@okaxis, pin 422001, kumar ji') == '[name] here, [phone], [email], pin [pin], [name] ji'
    ids = {'id': str(uuid.uuid4()), 'quote_run_id': '12345678-1234-1234-1234-123456789012', 'sent_at': '2026-11-20T10:00:00.123456+00:00'}
    assert mask.deep(ids) == ids and mask.deep({'note': 'at 2026-11-20T10:00:00.123456+00:00'})['note'].endswith('.123456+00:00')
    convo = str(uuid.uuid4())
    row = {'id': str(uuid.uuid4()), 'session_id': str(uuid.uuid4()), 'conversation_id': convo, 'created_at': T0.isoformat(),
           'session_created': (T0 - timedelta(hours=1)).isoformat(), 'customer_name': 'Ravi Kumar',
           'proposal': {**proposal(reply='Ravi ji, {{classic_self}}.'), '_brain': 'base', 'rendered_reply': 'Ravi ji, ₹2,999.'},
           'quote': None, 'memory': 'Ravi wants a card', 'lead': None,
           'messages': [{'id': str(uuid.uuid4()), 'sender_type': 'customer', 'message_type': 'text', 'content': 'I am Ravi, call 9876543210',
                         'created_at': (T0 - timedelta(minutes=1)).isoformat(), 'whatsapp_message_id': 'wamid.real',
                         'media_url': 'https://lookaside.example/x'}],
           'checkout': None, 'prior_discount': None, 'invitation': None, 'request_sent': False, 'payment': None, 'tasks': None,
           'resources': ['order_guide'], 'first_reply': False, 'lessons': [LESSON]}
    built = builder.moment_from(row, {'label': 'price_objection', 'categories': ['price_objection']}, 1)
    text = json.dumps(built)
    assert 'Ravi' not in text and '9876543210' not in text and 'wamid.real' not in text and 'lookaside' not in text
    assert built['live']['proposal']['reply'] == '[name] ji, {{classic_self}}.' and built['facts']['resources_sent'] == ['order_guide']
    jobs, errors = gate.assemble([built])
    assert errors == [] and context_of(jobs[0])['memory'] == '[name] wants a card'


# --- gate run 2 (2026-11-23 evening): production override, qr flag, filler pairs, config comparison ----------

def test_production_account_needs_the_override_and_its_own_user(tmp_path):
    with pytest.raises(SystemExit, match='allow-production-account'):
        gate.codex_runner('.', str(gate.PRODUCTION_CODEX_HOME), '/usr/local/bin/carboncraft-codex', tmp_path)
    with pytest.raises(SystemExit, match='only as its owner'):  # not here as carboncraft-pilot (or no such home)
        gate.codex_runner('.', str(gate.PRODUCTION_CODEX_HOME), '/usr/local/bin/carboncraft-codex', tmp_path, allow_production=True)


@pytest.mark.asyncio
async def test_qr_moment_flag_assembles_with_the_customers_language():
    texts = [('customer', 'Classic card chahiye'), ('ai', 'Classic metal card {{classic_self}}.'), ('customer', 'QR bhej do')]
    job = await job_for(moment(texts), {'qr_moment_v2': {'enabled': True, 'confirm_hours': 2}})
    assert 'qr_moment' in context_of(job) and context_of(job)['qr_moment']['confirm_hours'] == 2
    assert 'QR MOMENT' in job['developer_instructions']


def test_filler_pairs_twin_natural_and_built_moments():
    natural = moment([('customer', 'Price kya hai?'), ('ai', 'Kaunsa card?'), ('customer', 'Classic wala'), ('customer', 'ok')], mid='m001')
    plain = moment([('customer', 'Delivery kitne din mein hogi?')], mid='m002')
    extra, pairs = gate.filler_pairs([natural, plain], 5)
    assert pairs == [('m001', 'm001-inflight'), ('m002-filler', 'm002')]
    twin = {m['id']: m for m in extra}
    assert twin['m001-inflight']['messages'][-1]['content'] == 'Classic wala'
    assert twin['m002-filler']['messages'][-1]['content'] == '?' and twin['m002-filler']['live'] == {}
    jobs, errors = gate.assemble(extra)
    assert errors == [] and len(jobs) == 2


def test_compare_flags_only_new_failures_and_usage_reads_worker_metrics():
    a = {'moments': [{'moment': 'm1', 'brain': 'base', 'failed': []}, {'moment': 'm2', 'brain': 'owner', 'failed': ['gateway']}]}
    b = {'moments': [{'moment': 'm1', 'brain': 'base', 'failed': ['qr_on_bare_ack']}, {'moment': 'm2', 'brain': 'owner', 'failed': []}]}
    data = gate.compare_reports(a, b)
    assert data['verdict'] == 'FAIL' and data['regressions_by_check'] == {'qr_on_bare_ack': 1} and data['fixed_by_check'] == {'gateway': 1}
    rows = [{'brain': 'base', 'proposal': {}, 'elapsed_ms': 100, 'metrics': {'input_tokens': 1000, 'cached_input_tokens': 800}},
            {'brain': 'base', 'proposal': None, 'error': 'model_timeout', 'elapsed_ms': 9, 'metrics': {}}]
    u = gate.usage(rows)['base']
    assert (u['calls'], u['errors'], u['cached_share'], u['uncached_input_tokens'], u['latency_ms_p50']) == (2, 1, 0.8, 200, 100)
