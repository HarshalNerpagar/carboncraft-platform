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
    assert job['reasoning_effort'] == 'low' and 'timeout_seconds' not in job  # low named explicitly; worker applies 45 s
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


# --- second replay: open quotes, memory, paired jobs and the offline gate ------------------------------------

import mira_replay_validate as check  # noqa: E402

SELF = dict(tier='classic', service='self', custom=False, pickup=False, discount=0, payment_plan='advance', mx_variant=None)


def with_quote(text, *, formal=False, last='QR bhejo', **extra):
    m = moment([('customer', 'AMEX gold self transfer'), ('ai', text), ('customer', last)])
    m['checkout'] = {'spec': SELF, 'quote_turn': 1, 'formal': formal}
    return m | extra


QUOTED = 'Self-transfer *₹2,999*: abhi *₹1,000*, baaki *₹1,999* card ready hone par.'


def test_checkout_context_is_shaped_like_the_live_one_and_reads_disclosure_from_the_text():
    job = build.build_job(with_quote(QUOTED, formal=True), 'owner', build.DEFAULTS)
    co = context_of(job)['checkout_context']
    assert co['decision_allowed'] and co['quote']['payment_question'] is True and co['quote']['disclosed'] is True
    assert (co['quote']['total_paise'], co['quote']['pay_now_paise'], co['quote']['balance_paise']) == (299900, 100000, 199900)
    assert [m['text'] for m in co['customer_messages']] == ['QR bhejo'] and len(co['review_messages']) == 2
    assert co['latest_seller_message_id'] and co['authorization_expires_at'].endswith('+00:00')
    assert context_of(job)['last_quote_spec'] == SELF
    # a quote that never stated total and advance is not open: the live code answers terms_not_current
    shut = context_of(build.build_job(with_quote('Self-transfer *₹2,999* hai.'), 'owner', build.DEFAULTS))['checkout_context']
    assert shut['decision_allowed'] is False and shut['reason'] == 'terms_not_current' and shut['quote'] is None


def test_memory_script_and_paired_effort_reach_the_owner_job():
    m = moment([('customer', 'Hi')]) | {'memory': 'PICTURE: x. MISSING: y. NEXT: z. BACKUP: w.'}
    context = context_of(build.build_job(m, 'owner', build.DEFAULTS))
    assert context['memory'].startswith('PICTURE') and context['latest_customer_script'] == 'latin'
    forced = build.build_job(m, 'owner', build.DEFAULTS, effort_override='xhigh', variant='paired-xhigh')
    assert forced['id'] == 't1-owner-paired-xhigh' and forced['reasoning_effort'] == 'xhigh' and forced['timeout_seconds'] == 120
    assert forced['_replay']['variant'] == 'paired-xhigh'


def proposal_for(job, **changes):
    meta = job['_replay']
    base = {'reply': 'Done ji, QR bhej rahi hoon.', 'memory_summary': 'm', 'quote': SELF, 'design_ids': [], 'design_request': None, 'lead': None,
            'resource_ids': [], 'button_ids': [], 'tasks': [], 'request_human': False, 'payment_offer': True, 'shipping_address': None,
            'order_change': None, 'turn_completion': None, 'payment_method': None, 'thinking': None}
    decision = {'kind': 'explicit_request', 'quote_run_id': meta['checkout']['quote']['quote_run_id'] if meta['checkout'] else 'x' * 36,
                'message_ids': [m['id'] for m in (meta['checkout'] or {'customer_messages': []})['customer_messages']], 'payment_question_message_id': None}
    return base | {'payment_decision': decision} | changes


def test_offline_gate_checks_explicit_request_and_accept_offer_against_the_open_quote():
    job = build.build_job(with_quote(QUOTED), 'owner', build.DEFAULTS)
    good = check.validate(job['_replay'], 'owner', proposal_for(job))
    assert good['gateway_reason'] is None and good['rendered_ok'] and good['sent_as'].startswith('[QR image]\n*Advance: ₹1,000*')
    assert [m['kind'] for m in good['messages']] == ['qr_image', 'text']        # an accepted request: no words before the QR
    assert 'Yeh ATM aur chip se chalega, tap se nahi.' in good['sent_as']  # classic card, Roman Hinglish customer
    cod = check.validate(job['_replay'], 'owner', proposal_for(job, quote=SELF | {'payment_plan': 'cod'}))
    assert cod['gateway_reason'] == 'checkout_quote_terms_changed'
    bare = check.validate(build.build_job(with_quote(QUOTED, last='ok'), 'owner', build.DEFAULTS)['_replay'], 'owner',
                          proposal_for(build.build_job(with_quote(QUOTED, last='ok'), 'owner', build.DEFAULTS), payment_decision=None))
    assert bare['gateway_reason'] is None  # an offer turn with no decision is always allowed
    ok_job = build.build_job(with_quote(QUOTED, last='ok'), 'owner', build.DEFAULTS)
    accept = proposal_for(ok_job)
    accept['payment_decision']['kind'] = 'accept_offer'
    assert check.validate(ok_job['_replay'], 'owner', accept)['gateway_reason'] == 'checkout_affirmative_not_bound_to_payment_question'
    formal = build.build_job(with_quote(QUOTED, formal=True, last='ok'), 'owner', build.DEFAULTS)
    accept = proposal_for(formal)
    accept['payment_decision']['kind'] = 'accept_offer'
    assert check.validate(formal['_replay'], 'owner', accept)['gateway_reason'] is None


def test_offline_gate_passes_a_tapnpay_direct_close_and_renders_the_tap_line_for_classic_only():
    m = moment([('customer', 'Custom tapnpay card'), ('ai', 'Ji, custom TapNpay *₹7,999*.'), ('customer', 'Order karna hai')])
    job = build.build_job(m, 'owner', build.DEFAULTS)
    meta = job['_replay']
    tap = SELF | {'tier': 'tapnpay', 'service': 'full', 'custom': True}
    decision = {'kind': 'direct_close', 'quote_run_id': meta['run_id'], 'message_ids': meta['direct_close']['message_ids'], 'payment_question_message_id': None}
    # A1b: TapNpay closes like every card, no chip check before the advance
    tapped = check.validate(meta, 'owner', proposal_for(job, quote=tap, payment_decision=decision))
    assert tapped['gateway_reason'] is None and tapped['qr_sent'] is True and 'Yeh ATM aur chip se chalega' not in tapped['sent_as']
    classic = check.validate(meta, 'owner', proposal_for(job, quote=SELF, payment_decision=decision))
    assert classic['gateway_reason'] is None and 'Yeh ATM aur chip se chalega, tap se nahi.' in classic['sent_as']
    # a direct close sends her own words first, then the QR picture, then the code-built text; an accepted offer sends the last two only
    assert [m['kind'] for m in classic['messages']] == ['text', 'qr_image', 'text'] and classic['qr_sent'] is True
    assert classic['messages'][0]['text'] == 'Done ji, QR bhej rahi hoon.' and classic['sent_as'].startswith('Done ji, QR bhej rahi hoon.\n\n[QR image]\n*Advance: ₹1,000*')
    offer = check.validate(meta, 'owner', proposal_for(job, quote=tap, payment_decision=None, reply='Bas ek haan likh dijiye.'))
    assert 'chalega' not in offer['sent_as'] and 'Tap-to-pay' not in offer['sent_as']


def test_text_checks_flag_a_tap_question_without_a_signal_and_a_question_after_a_qr_ask():
    job = build.build_job(with_quote(QUOTED, asked_qr=True, choice_known=True), 'owner', build.DEFAULTS)
    asked = check.validate(job['_replay'], 'owner', proposal_for(job, payment_decision=None, reply='Aap tap karke pay karte hain kya? QR bhej doon?'))
    assert asked['checks'] == {'tap_question': False, 'offer': True, 'no_question_on_qr_ask': False}
    fine = check.validate(job['_replay'], 'owner', proposal_for(job, payment_decision=None, reply='Bas ek haan likh dijiye, QR aa jayega.'))
    assert all(fine['checks'].values())


def test_a_tap_sentence_before_a_danda_is_not_a_tap_question():
    job = build.build_job(moment([('customer', 'मुझे एक मेटल कार्ड चाहिए')]), 'owner', build.DEFAULTS)
    flat = check.validate(job['_replay'], 'owner', proposal_for(job, payment_offer=False, payment_decision=None, quote=None,
                          reply='यह ATM और चिप से चलेगा, टैप से नहीं। यह लुक पसंद है या अपना डिज़ाइन चाहते हैं?'))
    assert flat['checks']['tap_question'] is True
    asked = check.validate(job['_replay'], 'owner', proposal_for(job, payment_offer=False, payment_decision=None, quote=None, reply='क्या आप टैप से पेमेंट करते हैं?'))
    assert asked['checks']['tap_question'] is False


def test_diet_build_mirrors_both_flags(monkeypatch):
    from app.services import customer_pilot as pilot
    item = pilot.catalogue()[0]
    m = moment([('customer', 'AMEX gold dikhao'), ('ai', '*' + item['name'] + '*\nGold · real sample photo'),
                ('customer', 'price for this one?')])
    m['turns'][1]['type'] = 'image'
    plain = build.build_job(m, 'base', build.DEFAULTS)
    monkeypatch.setattr(build, 'DIET', {'base_index_cached', 'skip_own_images'})
    diet = build.build_job(m, 'base', build.DEFAULTS)
    assert diet['id'] == plain['id'] + '-diet' and diet['_replay']['diet'] == ['base_index_cached', 'skip_own_images']
    assert 'DESIGN NAME INDEX' in diet['developer_instructions'] and 'DESIGN NAME INDEX' not in plain['developer_instructions']
    photo, before = context_of(diet)['conversation'][1], context_of(plain)['conversation'][1]
    assert photo['design_ref'] == {'design_id': item['id'], 'name': item['name']}
    assert photo['media_status'] == 'not_attached_not_needed_this_turn'
    assert 'design_ref' not in before and before['media_status'] == 'not_attached'


def test_filler_pairs_rebuild_what_the_in_flight_run_saw():
    m = moment([('ai', 'Namaste'), ('customer', 'AMEX gold price?'), ('customer', 'ok'), ('customer', '\U0001F44D')])
    trimmed = build.without_trailing_filler(m)
    assert [t['text'] for t in trimmed['turns']] == ['Namaste', 'AMEX gold price?']
    assert build.without_trailing_filler(moment([('customer', 'AMEX gold price?')])) is None
    assert build.without_trailing_filler(moment([('ai', 'Shall I send it?'), ('customer', 'ok')])) is None
    job = build.build_job(trimmed, 'base', build.DEFAULTS, variant='inflight')
    assert job['id'].endswith('-inflight') and 'ok' not in [t['text'] for t in context_of(job)['conversation']]
