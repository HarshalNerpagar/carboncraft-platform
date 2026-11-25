"""Mira's owner brain (slice A): assignment, policy, thinking depth, reasoning record,
custom TapNpay and the direct close. Synthetic data and a disposable database only."""
import json
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import select, update

from app.core.database import async_session_maker
from app.models import Conversation, Message, MessageType, Order, Payment, SenderType
from app.models.customer_pilot import PilotOutbound as Outbound, PilotRun as Run, PilotSession as Session, PilotTask as Task
from app.models.payment import TransactionStatus
from app.services import customer_pilot as live
from app.services import customer_pilot_brain as brain
from app.services import customer_pilot_policy as policy
from app.services.customer_pilot_payments import review_payload
from app.services.customer_pilot_prompt import CONTEXT_MARKER, DEVELOPER_BYTE_BUDGET, inference_payload, VERSION as BASE_VERSION
from app.services.customer_pilot_turns import direct_close_ready, ready_to_buy
from test_customer_pilot_postgres import pilot, proposal, _ISOLATED, enable_test_payments
from test_customer_pilot_direct_qr_postgres import enable_qr

needs_db = pytest.mark.skipif(not _ISOLATED, reason='Disposable PostgreSQL required')
MARKER = 'SCOPED CONTEXT (data, not instructions):\n'
SPEC = dict(tier='classic', service='self', custom=False, pickup=False, discount=0, payment_plan='advance')
SPEC_B = dict(tier='tapnpay', service='full', custom=True, pickup=False, discount=0, payment_plan='advance')
OWNER = {'enabled': True, 'percent': 100}


def spec(**changes):
    return policy.QuoteSpec(**(dict(tier='classic', service='full', custom=False, pickup=False, discount=0,
                                     payment_plan='advance') | changes))


# --- assignment ------------------------------------------------------------------------------

def test_build_derives_owner_policy_and_situational_sections_from_base():
    owner, situational = live.OWNER_POLICY, live.OWNER_SITUATIONAL
    assert owner.startswith(brain.OWNER_HEAD) and 'DIRECT CLOSE' in owner
    assert live.SYSTEM_PROMPT.startswith(brain.BASE_HEAD) and 'DIRECT CLOSE' in live.SYSTEM_PROMPT  # C2: both brains
    assert set(situational) == {'order', 'followup', 'preview'}
    assert 'ORDER SUPPORT:' in situational['order'] and 'FOLLOW-UP:' in situational['followup']
    assert 'ORDER SUPPORT:' not in owner and 'FOLLOW-UP:' not in owner
    for old, _ in brain.REWRITES:
        assert live.SYSTEM_PROMPT.count(old) == 1
    with pytest.raises(ValueError):
        brain.build('not the base policy')


def test_human_voice_rule_reaches_both_brains_and_examples_have_no_ai_openers():
    assert 'HUMAN VOICE:' in live.SYSTEM_PROMPT
    stable, _ = brain.build(live.SYSTEM_PROMPT)
    assert 'HUMAN VOICE:' in stable and stable == live.OWNER_POLICY
    assert 'Be warm and natural, never stiff or formal' in live.SYSTEM_PROMPT
    assert 'helpful and professional' not in live.SYSTEM_PROMPT
    replies = [reply for _, _, reply in brain.EXAMPLES]
    assert not any(reply.startswith(('Understood', 'Noted', 'Sahi sawaal', 'Samajh')) for reply in replies)


@pytest.mark.parametrize('cfg,expected', [
    ({}, 'base'),
    ({'owner_brain': {'enabled': False, 'percent': 100}}, 'base'),
    ({'owner_brain': {'enabled': False, 'percent': 100, 'always': ['c1']}}, 'base'),
    ({'owner_brain': {'enabled': True, 'percent': 0}}, 'base'),
    ({'owner_brain': {'enabled': True, 'percent': 100}}, 'owner'),
    ({'owner_brain': {'enabled': True, 'percent': 0, 'always': ['c1']}}, 'owner'),
    ({'owner_brain': {'enabled': True, 'percent': 'x'}}, 'base'),
    ({'owner_brain': {'enabled': True, 'percent': 101}}, 'base'),
])
def test_brain_for_honours_percent_always_and_disabled(cfg, expected):
    assert brain.brain_for(cfg, 'c1') == expected


def test_brain_for_is_stable_and_splits_by_percent():
    cfg = {'owner_brain': {'enabled': True, 'percent': 30, 'salt': 's'}}
    ids = [uuid4() for _ in range(600)]
    first = [brain.brain_for(cfg, i) for i in ids]
    assert first == [brain.brain_for(cfg, i) for i in ids]
    assert 90 <= first.count('owner') <= 270
    # Raising the percent only moves conversations from base to owner, never back.
    wider = {'owner_brain': {'enabled': True, 'percent': 60, 'salt': 's'}}
    assert all(brain.brain_for(wider, i) == 'owner' for i, b in zip(ids, first) if b == 'owner')


# --- payload: base unchanged, owner situational at the end -------------------------------------

def _prompt(policy_text, **data):
    base = {'business_memory': live.business_memory(), 'memory': 'm', 'conversation': [], 'order_support': {}} | data
    return policy_text + '\n' + MARKER + json.dumps(base)


def test_base_payload_is_unchanged():
    job = inference_payload(_prompt(live.SYSTEM_PROMPT), [], {'type': 'object'}, 'gpt-6.1-sol')
    assert set(job) == {'prompt', 'developer_instructions', 'prompt_version', 'images', 'schema', 'model', 'reasoning_effort'}
    assert job['reasoning_effort'] == 'low'   # explicit since diet 3, the worker default it used to rely on
    assert job['prompt_version'] == BASE_VERSION
    assert job['developer_instructions'].startswith(live.SYSTEM_PROMPT.rstrip() + '\nAPPROVED BUSINESS FACTS:\n')
    assert job['developer_instructions'].endswith('Never invent payment, account or secure-form links.')


def test_owner_payload_appends_situational_contracts_after_links_tail():
    control = {'effort': 'high', 'timeout': 90}
    plain = inference_payload(_prompt(live.OWNER_POLICY, _owner_control=control), [], {'type': 'object'}, 'gpt-6.1-sol')
    assert plain['reasoning_effort'] == 'high' and plain['timeout_seconds'] == 90
    assert plain['prompt_version'] == brain.VERSION and '_owner_control' not in plain['prompt']
    assert 'ORDER SUPPORT:' not in plain['developer_instructions'] and 'FOLLOW-UP:' not in plain['developer_instructions']
    both = inference_payload(_prompt(live.OWNER_POLICY, _owner_control=control, is_followup=True,
        order_support={'orders': [{'order_number': 'CC-2026-0001'}]}), [], {'type': 'object'}, 'gpt-6.1-sol')
    text = both['developer_instructions']
    assert text.startswith(plain['developer_instructions'].split('\nAPPROVED BUSINESS FACTS:\n')[0])
    assert text.index('Never invent payment, account or secure-form links.') < text.index('ORDER SUPPORT:') < text.index('FOLLOW-UP:')
    assert text.startswith(live.OWNER_POLICY.rstrip()) and plain['developer_instructions'].startswith(live.OWNER_POLICY.rstrip())  # the stable policy prefix is identical
    assert len(text.encode()) <= DEVELOPER_BYTE_BUDGET
    verify = inference_payload(_prompt(live.OWNER_POLICY, _owner_control=control, order_support={'verification_required': ['CC-1']}),
        [], {'type': 'object'}, 'gpt-6.1-sol')
    assert 'ORDER SUPPORT:' in verify['developer_instructions'] and 'FOLLOW-UP:' not in verify['developer_instructions']


# --- thinking depth ----------------------------------------------------------------------------

def _turn(text, speaker='customer', kind='text', at='2026-11-08T10:00:00+00:00'):
    return {'speaker': speaker, 'text': text, 'type': kind, 'sent_at': at}


def _effort(burst, **data):
    return brain.reasoning_effort_for({'conversation': [_turn('Hello', 'customer', at='2026-11-07T10:00:00+00:00'),
        _turn('Namaste', 'ai', at='2026-11-07T10:01:00+00:00')] + [_turn(t) if isinstance(t, str) else t for t in burst]} | data)


QUOTED = {'last_quote_spec': {'tier': 'classic'}}
OPEN_QUOTE = {'checkout_context': {'quote': {'quote_run_id': 'r'}}}


@pytest.mark.parametrize('burst,data,expected', [
    (['Hi'], {}, ('medium', 60)),
    (['hello ji 🙏'], {}, ('medium', 60)),
    (['Ok', 'thanks'], {}, ('medium', 60)),
    (['Hi'], {'staff_tasks': [{'status': 'open'}]}, ('high', 90)),
    (['Hi'], QUOTED, ('high', 90)),
    (['Hi'], OPEN_QUOTE, ('high', 90)),
    (['Hi'], {'order_support': {'orders': [{'x': 1}]}}, ('high', 90)),
    (['Hi', 'Mujhe card banwana hai'], {}, ('high', 90)),
    (['Delivery kitne din me hoti hai'], {}, ('high', 90)),
    (['Kya design milega'], {}, ('high', 90)),
    ([{'speaker': 'customer', 'text': '', 'type': 'image', 'sent_at': 'x'}], {}, ('high', 90)),
    # price, QR, order and pay words no longer buy the deepest thought; neither do a hot lead, an open quote or a ready preview
    (['Yeh kitna ka hai'], {}, ('high', 90)),
    (['Amex gold price?'], {}, ('high', 90)),
    (['Order karna hai'], {}, ('high', 90)),
    (['Tap and pay chalega?'], {}, ('high', 90)),
    (['QR bhejo'], {}, ('high', 90)),
    (['QR bhejo'], OPEN_QUOTE, ('high', 90)),
    (['Hi'], {'lead_assessment': {'heat': 'hot'}}, ('medium', 60)),
    (['Hi'], {'lead_assessment': {'heat': 'warm'}}, ('medium', 60)),
    (['Hmm ok'], {'design_previews': [{'status': 'ready'}]}, ('high', 90)),
    # a returner with memory still gets the deepest thought, and only with memory
    (['Hi'], {'hours_since_customer_before_this_message': 30, 'memory': 'AMEX Gold self-transfer'}, ('xhigh', 120)),
    (['Hi'], {'hours_since_customer_before_this_message': 30, 'memory': ''}, ('medium', 60)),
    (['Hi'], {'hours_since_customer_before_this_message': 5, 'memory': 'AMEX Gold'}, ('medium', 60)),
    # an objection on a chosen card, with no ask to pay in the same burst
    (['Bahut costly hai'], QUOTED, ('xhigh', 120)),
    (['Mehenga hai'], OPEN_QUOTE, ('xhigh', 120)),
    (['COD hai kya'], QUOTED, ('xhigh', 120)),
    (['Any discount?'], QUOTED, ('xhigh', 120)),
    (['Any discounts available?'], QUOTED, ('xhigh', 120)),                      # the plural used to miss the word match
    (['Koi offer hai kya'], QUOTED, ('xhigh', 120)),
    (['Mera budget kam hai'], OPEN_QUOTE, ('xhigh', 120)),
    (['Zyada hai yaar'], QUOTED, ('xhigh', 120)),
    (['I want to place the order and is COD available'], QUOTED, ('xhigh', 120)),  # a COD question is not an ask to pay
    (['Order karna hai lekin discounts?'], QUOTED, ('xhigh', 120)),
    (['Advance kyu chahiye'], OPEN_QUOTE, ('xhigh', 120)),
    (['Costly hai', 'QR bhejo'], QUOTED, ('high', 90)),
    (['Bahut costly hai'], {}, ('high', 90)),
    (['COD hai kya'], {}, ('high', 90)),
])
def test_reasoning_effort_routing(burst, data, expected):
    assert _effort(burst, **data) == expected


def test_a_run_that_timed_out_retries_no_deeper_than_high():
    retry = {'reply_recovery': {'attempt': 2, 'previous_error': 'model_timeout', 'validation_reason': None}}
    assert _effort(['Bahut costly hai'], **QUOTED) == ('xhigh', 120)
    assert _effort(['Bahut costly hai'], **QUOTED, **retry) == ('high', 90)
    returner = {'hours_since_customer_before_this_message': 30, 'memory': 'AMEX Gold self-transfer'}
    assert _effort(['Hi'], **returner) == ('xhigh', 120) and _effort(['Hi'], **returner, **retry) == ('high', 90)
    assert _effort(['Ok thanks'], **retry) == ('medium', 60)                    # never raised, only capped
    other = {'reply_recovery': {'attempt': 2, 'previous_error': 'invalid_proposal'}}
    assert _effort(['Bahut costly hai'], **QUOTED, **other) == ('xhigh', 120)  # only a timeout lowers the depth
    assert brain.reasoning_effort_for({'conversation': [_turn('Bahut costly hai')], **QUOTED, **retry}, 'medium') == ('medium', 60)


def test_only_the_unanswered_burst_decides_the_effort():
    # An old price talk before Mira's last answer does not make a bare "ok" expensive.
    data = {'conversation': [_turn('price kya hai'), _turn('Rs 2999', 'ai'), _turn('ok')]}
    assert brain.reasoning_effort_for(data) == ('medium', 60)


def test_timeouts_stay_inside_the_worker_ceiling():
    assert set(brain.TIMEOUT_BY_EFFORT) == {'medium', 'high', 'xhigh'}
    assert max(brain.TIMEOUT_BY_EFFORT.values()) <= 125


def test_now_ist_and_gap_before_burst():
    assert brain.now_ist(datetime(2026, 11, 8, 16, 10, tzinfo=timezone.utc)) == 'Sunday 2026-11-08 21:40 IST'
    turns = [_turn('Hi', at='2026-11-01T10:00:00+00:00'), _turn('Namaste', 'ai', at='2026-11-01T10:01:00+00:00'),
             _turn('Hi again', at='2026-11-08T10:00:00+00:00'), _turn('order karna hai', at='2026-11-08T10:00:20+00:00')]
    assert brain.hours_before_burst(turns) == 168.0
    assert brain.hours_before_burst(turns[:2]) is None
    assert brain.hours_before_burst([_turn('first message')]) is None


# --- thinking record ---------------------------------------------------------------------------

THINKING = dict(person='Army officer, wants a name card. 4111 1111 1111 1111', stage='fit', blocker='Does not know what to ask for',
                options=['Show the black and gold sample', 'Ask the rank first', 'Offer a preview'],
                decision='Start a preview in black and gold', if_no='Offer the ready-made route')


def test_thinking_schema_is_required_but_nullable_and_validated():
    schema = policy.PilotProposal.model_json_schema()
    assert 'thinking' in schema['required'] and 'default' not in schema['properties']['thinking']
    assert {'type': 'null'} in schema['properties']['thinking']['anyOf']
    assert schema['$defs']['Thinking']['properties']['stage']['enum'] == ['open', 'fit', 'see', 'number', 'confidence', 'close', 'bridge', 'support']
    assert schema['$defs']['Thinking']['properties']['options']['items']['maxLength'] == 200
    assert policy.PilotProposal.model_validate(proposal()).thinking is None
    with pytest.raises(ValidationError):
        policy.Thinking(**(THINKING | {'options': ['a'] * 4}))
    with pytest.raises(ValidationError):
        policy.Thinking(**(THINKING | {'options': ['a' * 201]}))
    with pytest.raises(ValidationError):
        policy.Thinking(**(THINKING | {'stage': 'whatever'}))
    with pytest.raises(ValidationError):
        policy.Thinking(**(THINKING | {'decision': 'd' * 401}))
    with pytest.raises(ValidationError):
        policy.Thinking(**(THINKING | {'extra': 'no'}))


def test_thinking_text_is_redacted():
    value = policy.Thinking(**(THINKING | {'options': ['Card 5500005555555559 ok', 'b'], 'blocker': 'otp is 123456'}))
    dumped = json.dumps(value.model_dump())
    assert '4111' not in dumped and '5555555' not in dumped and '123456' not in dumped
    assert '[REDACTED_CARD_NUMBER]' in value.person and '[REDACTED_SECRET]' in value.blocker


# --- custom TapNpay ----------------------------------------------------------------------------

def test_custom_tapnpay_prices_and_displays():
    quote = policy.compute_quote(spec(tier='tapnpay', custom=True))
    assert (quote.card_total_paise, quote.deposit_paise, quote.pay_now_paise, quote.balance_paise, quote.total_paise) == (
        799900, 200000, 200000, 599900, 799900)
    cod = policy.compute_quote(spec(tier='tapnpay', custom=True, payment_plan='cod'))
    assert (cod.pay_now_paise, cod.balance_paise, cod.cod_surcharge_paise, cod.total_paise) == (200000, 719900, 120000, 919900)
    full = policy.compute_quote(spec(tier='tapnpay', custom=True, pickup=True, payment_plan='full'))
    assert (full.pay_now_paise, full.total_paise) == (839900, 839900)
    assert policy.render_reply('Custom TapNpay {{custom_tapnpay}}, advance {{tapnpay_deposit}}', None) == 'Custom TapNpay ₹7,999, advance ₹2,000'
    assert policy.product_name(spec(tier='tapnpay', custom=True)) == 'Custom TapNpay metal card'
    assert policy.product_name(spec(tier='tapnpay')) == 'TapNpay metal card'
    assert 'Custom TapNpay' in policy.format_quote(quote)
    for bad in (dict(tier='tapnpay', custom=True, discount=1), dict(tier='tapnpay', custom=True, service='self'),
                dict(tier='tapnpay', custom=True, mx_variant='amex-gold')):
        with pytest.raises(ValidationError):
            spec(**bad)


def test_custom_tapnpay_fact_replaces_the_pending_owner_question():
    facts = live.business_memory()
    assert not any('Custom TapNpay' in line for line in facts['pending_owner_confirmation'])
    assert 'custom charge' in facts['product_and_service_facts']['custom_tapnpay']


def test_review_card_names_custom_tapnpay_and_takes_the_owner_ask():
    run = type('R', (), {'id': uuid4()})()
    quote = policy.compute_quote(spec(tier='tapnpay', custom=True))
    card = review_payload(run, quote, None, direct=True)['text']['body']
    assert 'Your customised TapNpay design' in card and '₹2,000' in card and '₹5,999' in card and card.endswith('Shall I send the payment QR?')
    asked = review_payload(run, quote, None, direct=True, ask='  Ji, bas ek haan, QR bhej dun?  ')['text']['body']
    assert asked.startswith(card.rsplit('\n\n', 1)[0]) and asked.endswith('\n\nJi, bas ek haan, QR bhej dun?')
    assert review_payload(run, quote, None, direct=True, ask='x' * 501)['text']['body'].endswith('Shall I send the payment QR?')
    assert review_payload(run, quote, None, direct=True, ask='')['text']['body'].endswith('Shall I send the payment QR?')
    assert review_payload(run, quote, None, native=True, ask='Ji?')['text']['body'].endswith('Shall I send the WhatsApp payment request?')


# --- the strict buying matcher -----------------------------------------------------------------

@pytest.mark.parametrize('text', ['order karna hai', 'Book kar do', 'le lunga', 'Proceed', 'how to pay?', 'Payment kaise karu?',
    'send payment details', 'Black Centurion self transfer, order karna hai', 'ok book kar do 🙏', 'qr bhejo',
    'send the payment qr', 'I will take it', 'advance de dunga', "let's proceed", 'पेमेंट कैसे करूं?', 'ऑर्डर करना है'])
def test_clear_buying_requests_pass(text):
    assert direct_close_ready([text]), text


@pytest.mark.parametrize('burst', [
    ['price?'], ['Amex gold ka price kya hai'], ['ok'], ['hi'], ['black centurion'],
    ['book kar do but discount do'], ['order karna hai lekin cod'], ['cod hai?'], ['kal order karunga'],
    ['abhi nahi, baad me book karunga'], ['nahi karna order'], ['full payment karna hai order karna hai'],
    ['how to pay and what about cod?'], ['payment kaise karu, delivery kab?'], ['order karna hai', 'delivery kitne din me hogi?'],
    ['order karna hai', 'ye kaise chalega'], ['proceed', ''], [],
])
def test_questions_deferrals_and_changed_terms_never_pass(burst):
    assert not direct_close_ready(burst), burst


def test_a_buying_word_among_plain_statements_passes_only_when_nothing_else_moves():
    assert direct_close_ready(['Amex gold', 'self transfer', 'order karna hai'])
    assert not direct_close_ready(['Amex gold', 'self transfer'])
    assert ready_to_buy('proceed') and not ready_to_buy('price kya hai')


# The widened net (C1). Every real ask the review quoted passes, in any script; the questions and refusals around them do not.
J1_ASKS = [
    'Bhaiya, Aap Apna QR code Bhej Do please',         # m48
    'Qr vago',                                          # m49
    'ঠিক আছে আপনি QR পাঠান',                              # m50, Bengali with a Latin QR
    'Send me scanner so I can pay advance',
    'Ok order kre',
    '1400 scanner please',
    'Order kare', 'order karo', 'ok order kr do', 'qr bhej do', 'Scanner bhejo', 'payment karna hai', 'Send QR',
    'আমাকে QR কোডটা পাঠান',                              # Bengali: send me the QR code
    'براہ کرم QR کوڈ بھیج دیں',                          # Urdu: please send the QR code
    'मुझे क्यूआर भेज दो', 'पेमेंट लिंक भेजिए',            # Hindi
]
NOT_ASKS = [
    'QR mein naam kiska hai', 'QR কার নামে আছে', 'এই QR কি সত্যি',          # who owns the QR: the two the review said slip through
    'QR kyu chahiye', 'scanner kaise use karun', 'QR code scan kaise karte hain',
    'QR kal bhejna', 'qr baad mein bhejo', 'Sochta hun, QR baad mein', 'QR nhi chahiye', 'QR भेजना मत', 'مجھے QR نہیں چاہیے', 'क्यूआर क्यों चाहिए',
    'Do I need to pay advance', 'Is QR available', "Don't send QR", 'COD hai?', 'order cod karna hai', 'Discount milega kya', 'pay later',
    'pay by emi', 'Payment ho gaya', 'paid, screenshot sent', 'QR بھیج دیں؟', 'cancel order', 'Hi', 'ok', 'Price kya hai',
]


# J2 item 9: a date, a month or a salary day is a deferral, and a bare payment noun is not an ask to send anything.
LATER = [
    '1 tarikh ko order karunga', 'I will order next month', 'Salary aane par order karunga', 'agle mahine order karunga',
    'order karunga hafte ke baad', 'Diwali pe order karunga', 'I will take it on Monday', 'order karna hai 5 date ko',
    '1 तारीख को ऑर्डर करूंगा', 'अगले महीने ऑर्डर करना है', 'সামনের মাসে অর্ডার করব, আগামী মাসে QR পাঠান', 'اگلے مہینے QR بھیج دیں',
    'tonight send QR', 'send the QR after salary', 'QR bhejo parso',
]
BARE_NOUNS = [
    'upi hai', 'website link', 'qr safe hai', 'UPI', 'QR', 'scanner', 'payment link', 'QR code', 'upi id', 'qr real hai', 'gpay number',
    'पेमेंट लिंक', 'क्यूआर कोड', 'کیو آر کوڈ',
]
# More real asks than the review quoted: all have a send word or a please/now.
MORE_ASKS = ['Qr please', 'qr bhej do abhi', 'send qr now', 'scanner dijiye', 'QR dalo', 'Payment link bhejo', 'send me the upi qr',
    'please send payment link', 'QR bhejiye', 'क्यूआर दो', 'পেমেন্ট QR দিন', 'پیمنٹ QR دیں']


@pytest.mark.parametrize('text', J1_ASKS + MORE_ASKS)
def test_payment_words_in_any_script_and_order_kre_pass(text):
    assert direct_close_ready([text]), text


@pytest.mark.parametrize('text', LATER)
def test_a_named_later_date_never_passes(text):
    assert not direct_close_ready([text]), text


@pytest.mark.parametrize('text', BARE_NOUNS)
def test_a_bare_payment_noun_needs_a_send_word(text):
    assert not direct_close_ready([text]), text


def test_the_review_chats_still_pass_in_a_burst_and_a_deferral_in_the_burst_blocks_it():
    assert direct_close_ready(['Black Centurion self transfer', 'Qr vago'])
    assert direct_close_ready(['AMEX gold', '1400 scanner please'])
    assert not direct_close_ready(['AMEX gold', '1 tarikh ko order karunga'])
    assert direct_close_ready(['Order kre', 'upi hai'])                              # the ask carries the burst; a plain noun does not block it


@pytest.mark.parametrize('text', NOT_ASKS)
def test_questions_refusals_deferrals_and_claims_around_the_qr_never_pass(text):
    assert not direct_close_ready([text]), text


def test_one_blocking_message_anywhere_in_the_burst_fails_the_whole_burst():
    assert direct_close_ready(['Black Centurion self transfer', 'Qr vago'])
    assert not direct_close_ready(['Qr vago', 'QR mein naam kiska hai'])
    assert not direct_close_ready(['Order kre', 'baad mein'])


def test_tap_line_exists_in_three_variants_and_only_for_classic():
    from app.services.customer_pilot_payments import TAP_LIMIT, tap_limit_line
    assert TAP_LIMIT == {'english': 'Works at ATMs and by chip insert. Tap-to-pay not included.',
        'hinglish': 'Yeh ATM aur chip se chalega, tap se nahi.', 'hindi': 'यह ATM और चिप से चलेगा, टैप से नहीं।'}
    assert tap_limit_line('classic', 'hindi') == TAP_LIMIT['hindi'] and tap_limit_line('classic', 'bogus') == TAP_LIMIT['english']
    assert tap_limit_line('tapnpay', 'english') is None


def test_review_card_carries_the_tap_line_for_classic_and_amex_but_not_tapnpay():
    from app.services.customer_pilot_payments import TAP_LIMIT, tap_limit_line
    run = type('R', (), {'id': uuid4()})()
    for changes in ({}, {'mx_variant': 'amex-gold'}):
        quote = policy.compute_quote(spec(service='self', **changes))
        body = review_payload(run, quote, None, direct=True, tap=tap_limit_line('classic', 'english'))['text']['body']
        assert TAP_LIMIT['english'] in body and body.index('Total:') < body.index(TAP_LIMIT['english']) < body.index('Shall I send')
    quote = policy.compute_quote(spec(tier='tapnpay', custom=True))
    assert 'Tap-to-pay' not in review_payload(run, quote, None, direct=True, tap=tap_limit_line('tapnpay', 'english'))['text']['body']


def test_terms_in_the_reply_skip_the_english_block_but_keep_the_marking_and_the_tap_line():
    from app.services.customer_pilot_payments import reply_carries_terms, tap_limit_line
    run = type('R', (), {'id': uuid4()})()
    advance = policy.compute_quote(spec(service='self'))
    hindi = 'कुल {{quote_total}}, अभी {{quote_upfront}} और बाकी {{quote_balance}} कार्ड तैयार होने पर। बस ok लिखिए।'
    assert reply_carries_terms(hindi, advance)
    assert not reply_carries_terms('कुल {{quote_total}}, अभी {{quote_upfront}}।', advance)          # a balance exists and is missing
    assert not reply_carries_terms('{{quote_total}} {{quote_balance}}', advance)
    full = policy.compute_quote(spec(service='self', payment_plan='full'))
    assert full.balance_paise == 0 and reply_carries_terms('{{quote_total}} {{quote_upfront}}', full)  # no balance, none needed
    cod = policy.compute_quote(spec(service='self', payment_plan='cod'))
    assert not reply_carries_terms(hindi, cod) and reply_carries_terms(hindi + ' {{quote_cod_fee}}', cod)  # a surcharge is never left out
    rendered = policy.render_reply(hindi, advance)
    payload = review_payload(run, advance, None, direct=True, ask=rendered, terms_in_ask=True, tap=tap_limit_line('classic', 'hindi'))
    assert payload['_payment_offer'] == str(run.id)
    assert payload['text']['body'] == rendered                                  # her closing line stays last: the QR text carries the limit
    assert 'ATM' not in payload['text']['body'] and not payload['text']['body'].endswith('टैप से नहीं।')
    assert 'Advance to confirm' not in payload['text']['body'] and '₹1,000' in rendered
    # not direct, or no ask: the English block stays
    assert 'Advance to confirm' in review_payload(run, advance, None, native=True, ask=rendered, terms_in_ask=True)['text']['body']
    assert 'Advance to confirm' in review_payload(run, advance, None, direct=True, terms_in_ask=True)['text']['body']


def test_cod_total_slot_shows_the_same_card_on_cod_while_the_stored_quote_stays_advance():
    advance = policy.compute_quote(spec(service='self'))
    cod = policy.compute_quote(spec(service='self', payment_plan='cod'))
    out = policy.render_reply('Prepaid {{quote_total}}, COD {{quote_cod_total}}', advance)
    assert out == f'Prepaid {policy._inr(advance.total_paise)}, COD {policy._inr(cod.total_paise)}' and cod.total_paise > advance.total_paise
    assert 'quote_cod_total' in policy.PRICE_SLOTS
    with pytest.raises(ValueError):
        policy.render_reply('COD {{quote_cod_total}}', None)                  # a slot needs a validated quote, like its neighbours
    tap = policy.compute_quote(spec(tier='tapnpay', custom=True))
    assert policy.render_reply('{{quote_cod_total}}', tap) == policy._inr(policy.compute_quote(spec(tier='tapnpay', custom=True, payment_plan='cod')).total_paise)


@pytest.mark.parametrize('changes,fee', [
    (dict(service='full', mx_variant='amex-gold'), '₹500'),     # AMEX Gold full service: the review's m34
    (dict(service='full'), '₹500'),
    (dict(service='self'), '₹400'),
    (dict(service='full', mx_variant='amex-gold', payment_plan='cod'), '₹500'),   # a stored COD quote says the same
])
def test_cod_fee_slot_is_the_real_charge_even_while_the_stored_quote_is_advance(changes, fee):
    stored = policy.compute_quote(spec(**changes))
    cod = policy.compute_quote(spec(**(changes | {'payment_plan': 'cod'})))
    out = policy.render_reply('COD par {{quote_cod_fee}} extra, kul {{quote_cod_total}}', stored)
    assert out == f'COD par {fee} extra, kul {policy._inr(cod.total_paise)}' and '₹0' not in out
    assert policy._inr(cod.cod_surcharge_paise) == fee
    with pytest.raises(ValueError):
        policy.render_reply('{{quote_cod_fee}}', None)


def test_owner_policy_carries_every_review_edit_and_keeps_the_proof_lines():
    text = live.OWNER_POLICY
    for fragment in ('Tap is a fact to state, not a question for everyone', 'payment_invitation_context',
        'you chose the safe move, not the best one', 'First read what they already told you', 'AMEX look on a second card while the daily card keeps tap',
        '"Sochta hun" or "dekhta hun" with no date', 'a Nashik workshop, around three years, more than 5,000 cards', 'never hang "ji" on a sentence',
        'Reply in the language and script of their latest message; if they asked for a language, it holds until they change it.',
        'write reply as one short line in their language', 'This is the first invitation only.',
        'keep payment_plan=advance unless they chose COD, and show {{quote_total}} beside {{quote_cod_total}}',
        'write the terms yourself in their language, with {{quote_total}}, {{quote_upfront}} and, when there is a balance, {{quote_balance}}',
        'TapNpay closes like every card: no chip photo before the QR; our team checks the chip after the advance.',
        'Nothing pending comes before the advance', 'AT THE CLOSE: Near payment add no new caveat',
        "(chose a card by naming its price, tap never mentioned) 3499", "It's a bit expensive. Thanks anyway",
        'In Hindi or Hinglish default to ji and aap',
        # J2 blockers 2, 4, 5 and the small items
        'Your reply goes out just before it, in their language: two short lines, the service you chose and why, and, if it fits, that they can tell you if they want our team to do it instead.',
        "repeat it only for a Classic card when they wrote in another script, such as Bengali or Urdu, and then before the line about our team doing it, never as your last line.",
        'invite payment only if no invitation was sent. Only an ok with nothing chosen and nothing open gets silence.',
        'A choice means a card they have seen and said yes to. Naming a look in a first message is interest: show it, price it, say plainly it goes on their own bank card, and ask. Bring up the QR with someone new only if they asked to pay.',
        'If they reach the close without having seen a card, show up to three looks in that reply. If they ask to pay anyway, the QR still goes on its own: a direct close takes no sample with it.',
        'with no sample, resource or task beside it, and ask nothing first',
        'a customer who wrote three words gets two or three short lines, and 55 words is a ceiling, not a target',
        'Amex gold wala card tap pe chalega kya?', 'Is this final? Any discount?',
        'Nahi, is look par tap nahi chalega, ATM aur chip chalega. Aapke paas doosra card ho toh AMEX look us par {{mx_standard_self}} mein, aur daily card tap ke liye waise hi.'):
        assert fragment in text, fragment
    for gone in ('TapNpay money comes after the chip check', 'chip_cleared=true', 'Papa ke birthday pe surprise', 'Aap tap karke pay karte hain kya?', 'Ask "must it tap?"', 'write reply as only your short',
                 'If you do not know whether they tap, ask once', 'offer a second card or a gift'):
        assert gone not in text, gone
    assert 'The same ok after plain information gets silence' not in text
    assert len(brain.EXAMPLES) == 18 and brain.PROOF_LINES == ('About half our customers choose self-transfer.',
        'Platinum/Silver is the most ordered AMEX look.')
    assert brain.adapt_business(live.business_memory())['true_popularity_lines'] == list(brain.PROOF_LINES)
    assert 'quote_cod_total' not in live.SYSTEM_PROMPT and 'TapNpay money comes after' not in live.SYSTEM_PROMPT   # base brain unchanged


def test_no_chip_check_before_the_advance_in_either_brain():
    from app.services import customer_pilot_flow as flow
    assert 'tapnpay_chip_check_first' not in flow.REFUSALS
    for text in (live.SYSTEM_PROMPT, live.OWNER_POLICY):
        assert 'never ask for a chip photo before the QR' in text or 'no chip photo before the QR' in text
        assert 'PENDING CHECKS:' in text and 'the advance is refunded in full' in text
        assert 'Request missing/clearer photos once' not in text


# --- worker-facing job and gateway --------------------------------------------------------------

DIRECT_REPLY = 'Done ji, QR bhej rahi hoon.'


def context_of(job):
    return json.loads(job['prompt'].split(MARKER, 1)[1])


async def arrange(pilot, monkeypatch, *, owner=True):
    enable_test_payments(pilot)
    pilot.cfg.update(mode='production', production_enabled=True, production_orders=True)
    await enable_qr(pilot, monkeypatch)
    if owner:
        pilot.cfg['owner_brain'] = dict(OWNER)
    else:
        pilot.cfg.pop('owner_brain', None)
    return await pilot.conversation()


async def age(cid, *, hours=0, session_days=0):
    """Move the chat's messages back in time, and its session start further back, so older history is in scope."""
    shift = timedelta(hours=hours)
    async with async_session_maker() as db:
        await db.execute(update(Message).where(Message.conversation_id == cid).values(
            created_at=Message.created_at - shift, provider_sent_at=Message.provider_sent_at - shift))
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        session.created_at = session.created_at - timedelta(days=session_days) - shift
        await db.commit()


def close(job, ids, **changes):
    decision = {'kind': 'direct_close', 'quote_run_id': job['id'], 'message_ids': [str(i) for i in ids],
                'payment_question_message_id': None}
    return proposal(reply=DIRECT_REPLY, quote=SPEC, payment_offer=True, payment_decision=decision, **changes)


async def refused(pilot, cid, job, value, reason):
    sent_before = len(pilot.sent)
    result = await pilot.complete(job, value)
    assert result['status'] != 'sent' and len(pilot.sent) == sent_before
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job['id']))
        assert run.proposal['_payment_consent'] == {'status': 'rejected', 'reason': reason}
        assert run.proposal['_recovery']['failures'][0]['metrics']['validation_reason'] == 'checkout_' + reason
        assert not await db.scalar(select(Order.id).where(Order.conversation_id == cid))


@needs_db
@pytest.mark.asyncio
async def test_owner_job_carries_effort_timeout_and_context(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    await pilot.incoming(cid, 'Amex gold self transfer chahiye')
    first = await pilot.claim()
    assert (await pilot.complete(first, proposal(reply='Ji, AMEX Gold self-transfer note kar liya.')))['status'] == 'sent'
    await age(cid, hours=30, session_days=3)
    await pilot.incoming(cid, 'Hi')
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        session.summary = 'PICTURE ' + 'x' * 3000
        await db.commit()
    job = await pilot.claim()
    data = context_of(job)
    assert (job['reasoning_effort'], job['timeout_seconds']) == ('xhigh', 120)  # a returner with memory
    assert job['prompt_version'] == brain.VERSION and job['developer_instructions'].startswith(live.OWNER_POLICY)
    assert len(data['memory']) == 2400 and data['now_ist'].endswith(' IST')
    assert 29.5 <= data['hours_since_customer_before_this_message'] <= 30.5
    assert '_owner_control' not in data and 'direct_close_context' not in data
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job['id']))
        assert (run.proposal['_brain'], run.proposal['_effort']) == ('owner', 'xhigh')


@needs_db
@pytest.mark.asyncio
async def test_bare_greeting_is_medium_and_a_plain_question_is_high(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    await pilot.incoming(cid, 'Hi')
    job = await pilot.claim()
    assert (job['reasoning_effort'], job['timeout_seconds']) == ('medium', 60)
    assert (await pilot.complete(job, proposal()))['status'] == 'sent'
    await pilot.incoming(cid, 'Designs me kya kya milta hai')
    job = await pilot.claim()
    assert (job['reasoning_effort'], job['timeout_seconds']) == ('high', 90)


@needs_db
@pytest.mark.asyncio
async def test_base_brain_is_untouched_without_owner_config(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch, owner=False)
    assert 'owner_brain' not in pilot.cfg
    _, mid = await pilot.incoming(cid, 'Order karna hai')
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        session.summary = 'y' * 3000
        await db.commit()
    job = await pilot.claim()
    data = context_of(job)
    assert job['reasoning_effort'] == 'low' and 'timeout_seconds' not in job and job['prompt_version'] == BASE_VERSION
    assert job['developer_instructions'].startswith(live.SYSTEM_PROMPT.rstrip())
    assert len(data['memory']) == 1200
    assert not {'now_ist', 'hours_since_customer_before_this_message', '_owner_control'} & set(data)
    # C2: base is offered the direct close too; the kill switch makes the gateway refuse it.
    assert data['direct_close_context']['allowed'] is True
    pilot.cfg['direct_close'] = {'base': False}
    await refused(pilot, cid, job, close(job, data['direct_close_context']['message_ids']), 'direct_close_not_enabled')


@needs_db
@pytest.mark.asyncio
async def test_base_direct_close_sends_the_qr_on_a_clear_ask(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch, owner=False)
    await pilot.incoming(cid, 'Black card self transfer')
    await pilot.incoming(cid, 'QR bhejo')
    job = await pilot.claim()
    offered = context_of(job)['direct_close_context']
    assert offered['allowed'] is True and offered['run_id'] == job['id']
    assert (await pilot.complete(job, close(job, offered['message_ids'])))['status'] == 'sent'
    image, text = pilot.sent[-2:]
    assert image['type'] == 'image' and 'Advance: ₹1,000' in text['text']['body']


@needs_db
@pytest.mark.asyncio
async def test_base_offer_on_a_clear_ask_is_promoted_to_a_direct_close(pilot, monkeypatch):
    # C2b: base answers "QR bhejo" with an offer turn; the server sends the QR and its terms, not her offer words.
    cid = await arrange(pilot, monkeypatch, owner=False)
    await pilot.incoming(cid, 'Black card self transfer, QR bhejo')
    job = await pilot.claim()
    offer = proposal(reply='Total {{quote_total}}, abhi {{quote_upfront}}. QR bhej doon?', quote=SPEC, payment_offer=True)
    assert (await pilot.complete(job, offer))['status'] == 'sent'
    image, text = pilot.sent[-2:]
    assert image['type'] == 'image' and 'Advance: ₹1,000' in text['text']['body']
    assert not any('QR bhej doon' in str(m) for m in pilot.sent)
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job['id']))
        assert run.proposal['_payment_consent']['kind'] == 'direct_close'


@needs_db
@pytest.mark.asyncio
async def test_base_offer_with_a_discount_or_the_kill_switch_stays_an_offer(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch, owner=False)
    await pilot.incoming(cid, 'Black card self transfer, QR bhejo')
    job = await pilot.claim()
    offer = proposal(reply='Aapke liye {{quote_discount}} kam, {{quote_total}}. QR bhej doon?',
                     quote={**SPEC, 'discount': 300}, payment_offer=True)
    await pilot.complete(job, offer)
    assert not any(m.get('type') == 'image' for m in pilot.sent)
    other = await pilot.conversation()
    pilot.cfg['direct_close'] = {'base': False}
    await pilot.incoming(other, 'Black card self transfer, QR bhejo')
    job = await pilot.claim()
    await pilot.complete(job, proposal(reply='Total {{quote_total}}. QR bhej doon?', quote=SPEC, payment_offer=True))
    assert not any(m.get('type') == 'image' for m in pilot.sent)


@needs_db
@pytest.mark.asyncio
async def test_base_kill_switch_hides_the_direct_close(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch, owner=False)
    pilot.cfg['direct_close'] = {'base': False}
    await pilot.incoming(cid, 'QR bhejo')
    job = await pilot.claim()
    assert 'direct_close_context' not in context_of(job)


@needs_db
@pytest.mark.asyncio
async def test_owner_context_adds_hours_open_to_staff_tasks(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    await pilot.incoming(cid, 'Callback chahiye')
    first = await pilot.claim()
    tasks = [{'kind': 'callback', 'title': 'Call', 'summary': 'Customer wants a call'}]
    assert (await pilot.complete(first, proposal(tasks=tasks)))['status'] == 'sent'
    async with async_session_maker() as db:
        await db.execute(update(Task).where(Task.run_id == UUID(first['id'])).values(created_at=live.now() - timedelta(hours=5)))
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        session.created_at = session.created_at - timedelta(days=1)
        await db.commit()
    await pilot.incoming(cid, 'Any update')
    job = await pilot.claim()
    row = context_of(job)['staff_tasks'][0]
    assert 4.9 <= row['opened_hours_ago'] <= 5.1 and row['status'] == 'open'


@needs_db
@pytest.mark.asyncio
async def test_conversation_window_is_forty_for_owner_and_twenty_four_for_base(pilot, monkeypatch):
    sizes = {}
    for owner in (True, False):
        cid = await arrange(pilot, monkeypatch, owner=owner)
        await pilot.incoming(cid, 'Hi there')
        await age(cid, session_days=1)
        async with async_session_maker() as db:
            for n in range(50):
                db.add(Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.CUSTOMER if n % 2 else SenderType.AI,
                    message_type=MessageType.TEXT, content=f'message {n}', created_at=live.now() - timedelta(seconds=200 - n)))
            await db.commit()
        await pilot.incoming(cid, 'Hello')
        sizes[owner] = len(context_of(await pilot.claim())['conversation'])
    assert sizes == {True: 40, False: 24}


@needs_db
@pytest.mark.asyncio
async def test_thinking_is_stored_redacted_on_sent_and_never_shown_to_the_customer(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    await pilot.incoming(cid, 'Army me hu, kuch alag chahiye')
    job = await pilot.claim()
    assert (await pilot.complete(job, proposal(thinking=THINKING)))['status'] == 'sent'
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job['id']))
        stored = run.proposal['thinking']
        assert stored['stage'] == 'fit' and stored['options'][0] == 'Show the black and gold sample'
        assert '[REDACTED_CARD_NUMBER]' in stored['person'] and '4111' not in json.dumps(stored)
        assert (run.proposal['_brain'], run.proposal['_effort'], run.proposal['_runtime']['brain']) == ('owner', 'high', 'owner')
    assert 'Army officer' not in json.dumps(pilot.sent)


@needs_db
@pytest.mark.asyncio
async def test_thinking_and_trace_are_stored_on_the_no_reply_path_too(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    await pilot.incoming(cid, 'I want to check my chip.')
    first = await pilot.claim()
    assert (await pilot.complete(first, proposal(reply='You can share the chip photo when you are ready.')))['status'] == 'sent'
    await pilot.incoming(cid, 'Please wait, I will send photo tomorrow')
    job = await pilot.claim()
    ids = [m['id'] for m in context_of(job)['turn_completion_context']['messages']]
    value = proposal(reply='', thinking=THINKING, turn_completion={'reason': 'customer_will_return', 'message_ids': ids})
    assert await pilot.complete(job, value) == {'status': 'no_reply'}
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job['id']))
        assert run.status == 'no_reply' and run.proposal['_response_mode'] == 'no_reply'
        assert '[REDACTED_CARD_NUMBER]' in run.proposal['thinking']['person']
        assert (run.proposal['_brain'], run.proposal['_runtime']['brain']) == ('owner', 'owner')


@needs_db
@pytest.mark.asyncio
async def test_base_proposals_leave_thinking_null(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch, owner=False)
    await pilot.incoming(cid, 'Hello')
    job = await pilot.claim()
    assert 'thinking' in job['schema']['required']
    assert (await pilot.complete(job, proposal()))['status'] == 'sent'
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job['id']))
        assert run.proposal['thinking'] is None
        assert (run.proposal['_brain'], run.proposal['_effort']) == ('base', 'low') and 'brain' not in run.proposal['_runtime']


# --- direct close ------------------------------------------------------------------------------

async def orders_and_payments(cid):
    async with async_session_maker() as db:
        orders = list(await db.scalars(select(Order).where(Order.conversation_id == cid)))
        payments = list(await db.scalars(select(Payment).where(Payment.order_id.in_([o.id for o in orders])))) if orders else []
        return orders, payments


@needs_db
@pytest.mark.asyncio
async def test_direct_close_sends_the_qr_in_the_same_turn_with_code_owned_terms(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    await pilot.incoming(cid, 'Amex gold self transfer')
    _, mid = await pilot.incoming(cid, 'Order karna hai')
    job = await pilot.claim()
    offered = context_of(job)['direct_close_context']
    assert offered['allowed'] is True and offered['run_id'] == job['id'] and len(offered['message_ids']) == 2
    assert (await pilot.complete(job, close(job, offered['message_ids'])))['status'] == 'sent'
    image, text = pilot.sent[-2:]
    assert image['type'] == 'image' and text['type'] == 'text'
    body = text['text']['body']
    for expected in ('Advance: ₹1,000', 'Metal card · Self-transfer', 'Total: ₹2,999', 'Remaining ₹1,999'):
        assert expected in body, expected
    assert DIRECT_REPLY not in body and 'Shall I' not in body
    orders, payments = await orders_and_payments(cid)
    assert len(orders) == 1 and len(payments) == 1 and payments[0].status == TransactionStatus.PENDING
    assert int(orders[0].amount) == 2999 and int(payments[0].amount) == 1000
    assert payments[0].gateway_response['pilot']['direct_close'] is True
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job['id']))
        consent = run.proposal['_payment_consent']
        assert consent['status'] == 'validated' and consent['kind'] == 'direct_close' and consent['quote_run_id'] == job['id']
        assert run.proposal['payment_decision']['kind'] == 'direct_close' and run.quote['spec']['service'] == 'self'


WORDS = 'Self-transfer rakha hai, card aapke paas hi rahega. Chip aap khud lagayenge; "full service" likhiye toh hum karenge. Yeh ATM aur chip se chalega, tap se nahi.'


async def outbound_of(job):
    async with async_session_maker() as db:
        return list(await db.scalars(select(Outbound).where(Outbound.run_id == UUID(job['id'])).order_by(Outbound.ordinal)))


@needs_db
@pytest.mark.asyncio
async def test_direct_close_sends_her_words_first_then_the_qr_from_the_same_run(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    await pilot.incoming(cid, 'Amex gold self transfer')
    await pilot.incoming(cid, 'Order karna hai')
    job = await pilot.claim()
    offered = context_of(job)['direct_close_context']
    before = len(pilot.sent)
    assert (await pilot.complete(job, close(job, offered['message_ids']) | {'reply': WORDS}))['status'] == 'sent'
    words, image, text = pilot.sent[before:]
    assert [m['type'] for m in (words, image, text)] == ['text', 'image', 'text']          # her words, then the QR, then its text
    assert words['text']['body'] == WORDS and WORDS not in text['text']['body']
    assert 'Advance: ₹1,000' in text['text']['body'] and 'Yeh ATM aur chip se chalega, tap se nahi.' in text['text']['body']
    rows = await outbound_of(job)                                                           # one run, one dispatch, three rows
    assert [(r.ordinal, r.status) for r in rows] == [(0, 'sent'), (1, 'sent'), (2, 'sent')]
    assert not {'_payment_offer', '_payment_id', '_direct_qr', '_qr_text'} & set(rows[0].payload)
    assert rows[1].payload['_direct_qr'] and rows[2].payload['_qr_text']
    orders, payments = await orders_and_payments(cid)
    assert len(orders) == 1 and len(payments) == 1 and payments[0].gateway_response['direct_qr']['image_state'] == 'sent'
    assert payments[0].gateway_response['direct_qr']['text_state'] == 'sent'
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job['id']))
        assert run.status == 'sent' and run.proposal['_payment_consent']['status'] == 'validated'


@needs_db
@pytest.mark.asyncio
async def test_an_offer_turn_and_an_accepted_offer_still_send_exactly_what_they_did_before(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    await pilot.incoming(cid, 'Amex gold self transfer ka total batao')
    job = await pilot.claim()
    terms = 'Total {{quote_total}}, abhi {{quote_upfront}} aur baaki {{quote_balance}}. Ok likh dijiye, QR aa jayega.'
    before = len(pilot.sent)
    assert (await pilot.complete(job, proposal(reply=terms, quote=SPEC | {'mx_variant': 'amex-gold'}, payment_offer=True)))['status'] == 'sent'
    assert len(pilot.sent) == before + 1 and pilot.sent[-1]['text']['body'].startswith('Total ₹2,999, abhi ₹1,000 aur baaki ₹1,999')
    assert pilot.sent[-1]['text']['body'].endswith('QR aa jayega.')                      # her closing line is last: no tap line after it
    assert 'chip se chalega' not in pilot.sent[-1]['text']['body']


@needs_db
@pytest.mark.asyncio
async def test_a_refused_direct_close_sends_only_the_notice(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    _, mid = await pilot.incoming(cid, 'Order karna hai')
    job = await pilot.claim()
    assert (await pilot.complete(job, close(job, [mid]) | {'reply': WORDS}))['status'] == 'sent'
    async with async_session_maker() as db:
        order = await db.scalar(select(Order).where(Order.conversation_id == cid))
        payment = await db.scalar(select(Payment).where(Payment.order_id == order.id))
        payment.status, payment.verified_at = TransactionStatus.SUCCESS, live.now()
        await db.commit()
    _, again = await pilot.incoming(cid, 'Order karna hai')
    job = await pilot.claim()
    before = len(pilot.sent)
    assert (await pilot.complete(job, close(job, [again]) | {'reply': WORDS}))['status'] == 'sent'
    assert len(pilot.sent) == before + 1                                                    # the notice alone: her words never go without a QR
    assert 'payment is verified' in pilot.sent[-1]['text']['body'] and WORDS not in json.dumps(pilot.sent[before:])
    assert [r.status for r in await outbound_of(job)] == ['sent']
    assert len((await orders_and_payments(cid))[1]) == 1


@needs_db
@pytest.mark.asyncio
async def test_if_her_words_are_refused_by_the_provider_no_qr_goes_and_nothing_is_charged_twice(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    await pilot.incoming(cid, 'Amex gold self transfer')
    await pilot.incoming(cid, 'Order karna hai')
    job = await pilot.claim()
    ids = context_of(job)['direct_close_context']['message_ids']
    pilot.rejection = {'error': {'code': 100, 'message': 'Synthetic rejection', 'type': 'OAuthException'}}
    before = len(pilot.sent)
    assert (await pilot.complete(job, close(job, ids) | {'reply': WORDS}))['status'] == 'failed'
    assert len(pilot.sent) == before + 1 and pilot.sent[-1]['type'] == 'text'               # one attempt: her words. No image was even uploaded
    assert [r.status for r in await outbound_of(job)] == ['rejected', 'cancelled', 'cancelled']
    pilot.rejection = None
    async with async_session_maker() as db:
        await live.dispatch(db, UUID(job['id']))                                            # nothing is retried
    assert len(pilot.sent) == before + 1
    orders, payments = await orders_and_payments(cid)
    assert len(orders) == 1 and len(payments) == 1 and payments[0].status == TransactionStatus.PENDING
    meta = payments[0].gateway_response['direct_qr']
    assert meta['image_state'] != 'sent' and meta['text_state'] != 'sent' and not payments[0].verified_at
    async with async_session_maker() as db:                                                 # the team is told, in a task
        assert await db.scalar(select(Task.id).where(Task.run_id == UUID(job['id']), Task.title == 'Reply could not be delivered'))
    # The QR behind the refused row was never attempted, so the customer's next ask presents it once, on the same order and payment.
    assert meta['image_state'] == 'cancelled'
    await pilot.incoming(cid, 'qr bhejo')
    again = await pilot.claim()
    assert (await pilot.complete(again, proposal(reply='Ji, QR bhej rahi hoon.', quote=SPEC, payment_offer=True)))['status'] == 'sent'
    assert [m['type'] for m in pilot.sent[before + 1:]] == ['image', 'text']
    orders, payments = await orders_and_payments(cid)
    assert len(orders) == 1 and len(payments) == 1 and payments[0].gateway_response['direct_qr']['image_state'] == 'sent'


@needs_db
@pytest.mark.asyncio
async def test_if_her_words_have_an_unknown_result_the_qr_is_never_sent_behind_them(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    await pilot.incoming(cid, 'Amex gold self transfer')
    await pilot.incoming(cid, 'Order karna hai')
    job = await pilot.claim()
    ids = context_of(job)['direct_close_context']['message_ids']
    pilot.fail = True
    before = len(pilot.sent)
    assert (await pilot.complete(job, close(job, ids) | {'reply': WORDS}))['status'] == 'unknown'
    pilot.fail = False
    assert len(pilot.sent) == before + 1 and pilot.sent[-1]['type'] == 'text'
    assert [r.status for r in await outbound_of(job)] == ['unknown', 'cancelled', 'cancelled']
    async with async_session_maker() as db:
        await live.dispatch(db, UUID(job['id']))
    assert len(pilot.sent) == before + 1                                                    # at most once: a repeat sends nothing
    orders, payments = await orders_and_payments(cid)
    assert len(orders) == 1 and len(payments) == 1 and payments[0].gateway_response['direct_qr']['image_state'] != 'sent'
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        assert (session.owner, session.status) == ('human', 'paused')


@needs_db
@pytest.mark.asyncio
async def test_direct_close_sends_the_tapnpay_qr_with_no_chip_check_first(pilot, monkeypatch):
    # Founder, 24 Nov 2026 (A1b): no chip photo before the advance; the team checks the chip after payment.
    cid = await arrange(pilot, monkeypatch)
    _, mid = await pilot.incoming(cid, 'Custom design tapnpay full service, book kar do')
    job = await pilot.claim()
    assert context_of(job)['direct_close_context']['allowed'] is True
    value = close(job, [mid])
    value['quote'] = SPEC_B
    assert (await pilot.complete(job, value))['status'] == 'sent'
    assert [m['type'] for m in pilot.sent[-2:]] == ['image', 'text']
    orders, payments = await orders_and_payments(cid)
    assert len(orders) == 1 and len(payments) == 1


@needs_db
@pytest.mark.asyncio
async def test_a_tapnpay_offer_turn_goes_through_normally_without_a_tap_line(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    await pilot.incoming(cid, 'Custom tapnpay ka total batao')
    job = await pilot.claim()
    assert (await pilot.complete(job, proposal(reply='Bas ek haan likh dijiye.', quote=SPEC_B, payment_offer=True)))['status'] == 'sent'
    body = pilot.sent[-1]['text']['body']
    assert 'Advance to confirm your order: ₹2,000' in body and 'Your customised TapNpay design' in body and 'chalega' not in body and 'Tap-to-pay' not in body


@needs_db
@pytest.mark.asyncio
@pytest.mark.parametrize('texts,line', [
    (['Amex gold self transfer', 'Order karna hai'], 'Yeh ATM aur chip se chalega, tap se nahi.'),
    (['Please send the QR for the gold card'], 'Works at ATMs and by chip insert. Tap-to-pay not included.'),
    (['सोने का कार्ड चाहिए', 'ऑर्डर करना है'], 'यह ATM और चिप से चलेगा, टैप से नहीं।'),
])
async def test_every_classic_qr_carries_the_tap_limit_in_the_customers_language(pilot, monkeypatch, texts, line):
    cid = await arrange(pilot, monkeypatch)
    for text in texts:
        await pilot.incoming(cid, text)
    job = await pilot.claim()
    offered = context_of(job)['direct_close_context']
    assert (await pilot.complete(job, close(job, offered['message_ids'])))['status'] == 'sent'
    body = pilot.sent[-1]['text']['body']
    assert line in body and body.index('Total: ₹2,999') < body.index(line) < body.index('The UPI app should show')


@needs_db
@pytest.mark.asyncio
async def test_amex_classic_gets_the_tap_limit_on_the_offer_turn_and_a_hindi_reply_is_the_terms_message(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    await pilot.incoming(cid, 'Amex gold self transfer ka total batao')
    job = await pilot.claim()
    terms = 'कुल {{quote_total}}, अभी {{quote_upfront}} और बाकी {{quote_balance}} कार्ड तैयार होने पर। बस ok लिख दीजिए, QR आ जाएगा।'
    mx = SPEC | {'mx_variant': 'amex-gold'}
    assert (await pilot.complete(job, proposal(reply=terms, quote=mx, payment_offer=True)))['status'] == 'sent'
    body = pilot.sent[-1]['text']['body']
    assert body.startswith('कुल ₹2,999, अभी ₹1,000 और बाकी ₹1,999') and 'Advance to confirm' not in body
    assert body.endswith('QR आ जाएगा।') and 'chalega' not in body                          # her closing line is last; the QR text below carries the limit
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job['id']))
        assert run.proposal['_payment_offer']['quote']['mx_variant'] == 'amex-gold'
    # consent still binds: the marking is on the sent message, so a plain ok accepts it and the QR goes out
    await pilot.incoming(cid, 'ok')
    nxt = await pilot.claim()
    checkout = context_of(nxt)['checkout_context']
    assert checkout['decision_allowed'] and checkout['quote']['payment_question'] and checkout['quote']['disclosed']
    decision = {'kind': 'accept_offer', 'quote_run_id': checkout['quote']['quote_run_id'],
                'message_ids': [m['id'] for m in checkout['customer_messages']], 'payment_question_message_id': None}
    assert (await pilot.complete(nxt, proposal(reply='Done.', quote=mx, payment_offer=True, payment_decision=decision)))['status'] == 'sent'
    image, text = pilot.sent[-2:]
    assert image['type'] == 'image' and 'Yeh ATM aur chip se chalega, tap se nahi.' in text['text']['body']
    assert len((await orders_and_payments(cid))[1]) == 1


@needs_db
@pytest.mark.asyncio
async def test_a_reply_missing_the_balance_keeps_todays_english_block(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    await pilot.incoming(cid, 'Self transfer ka total batao')
    job = await pilot.claim()
    assert (await pilot.complete(job, proposal(reply='कुल {{quote_total}}, अभी {{quote_upfront}}। ok लिख दीजिए।', quote=SPEC, payment_offer=True)))['status'] == 'sent'
    body = pilot.sent[-1]['text']['body']
    assert 'Advance to confirm your order: ₹1,000' in body and 'Total: ₹2,999 · Self-transfer' in body and body.endswith('ok लिख दीजिए।')


@needs_db
@pytest.mark.asyncio
async def test_direct_close_repeated_on_the_same_quote_reuses_order_and_payment(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    _, mid = await pilot.incoming(cid, 'Order karna hai')
    job = await pilot.claim()
    assert (await pilot.complete(job, close(job, [mid])))['status'] == 'sent'
    _, again = await pilot.incoming(cid, 'proceed')
    job = await pilot.claim()
    assert 'direct_close_context' not in context_of(job)  # a payment exists: the brain is not offered a new close
    assert (await pilot.complete(job, close(job, [again])))['status'] == 'sent'
    orders, payments = await orders_and_payments(cid)
    assert len(orders) == 1 and len(payments) == 1


@needs_db
@pytest.mark.asyncio
async def test_direct_close_after_verified_payment_creates_nothing_new(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    _, mid = await pilot.incoming(cid, 'Order karna hai')
    job = await pilot.claim()
    assert (await pilot.complete(job, close(job, [mid])))['status'] == 'sent'
    async with async_session_maker() as db:
        order = await db.scalar(select(Order).where(Order.conversation_id == cid))
        payment = await db.scalar(select(Payment).where(Payment.order_id == order.id))
        payment.status, payment.verified_at = TransactionStatus.SUCCESS, live.now()
        await db.commit()
    _, again = await pilot.incoming(cid, 'Order karna hai')
    job = await pilot.claim()
    assert (await pilot.complete(job, close(job, [again])))['status'] == 'sent'
    assert 'payment is verified' in pilot.sent[-1]['text']['body']
    orders, payments = await orders_and_payments(cid)
    assert len(orders) == 1 and len(payments) == 1
    assert len([p for p in pilot.sent if p['type'] == 'image']) == 1


@needs_db
@pytest.mark.asyncio
async def test_direct_close_refused_for_a_browser_asking_price(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    _, mid = await pilot.incoming(cid, 'Black centurion ka price kya hai?')
    job = await pilot.claim()
    assert 'direct_close_context' not in context_of(job)
    await refused(pilot, cid, job, close(job, [mid]), 'no_clear_buy_request')


@needs_db
@pytest.mark.asyncio
async def test_direct_close_refused_when_the_burst_has_a_question_or_is_not_fully_named(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    _, first = await pilot.incoming(cid, 'Order karna hai')
    _, second = await pilot.incoming(cid, 'Delivery kitne din me hogi?')
    job = await pilot.claim()
    assert 'direct_close_context' not in context_of(job)
    await refused(pilot, cid, job, close(job, [first, second]), 'no_clear_buy_request')

    other = await pilot.conversation()
    _, one = await pilot.incoming(other, 'Amex gold self transfer')
    _, two = await pilot.incoming(other, 'Order karna hai')
    job = await pilot.claim()
    assert len(context_of(job)['direct_close_context']['message_ids']) == 2
    await refused(pilot, other, job, close(job, [two]), 'incomplete_customer_burst')


@needs_db
@pytest.mark.asyncio
async def test_direct_close_refused_when_terms_changed(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    await pilot.incoming(cid, 'Self transfer ka price?')
    quote_turn = await pilot.claim()
    summary = 'Self-transfer total {{quote_total}}, abhi {{quote_upfront}} advance, baaki {{quote_balance}}.'
    assert (await pilot.complete(quote_turn, proposal(reply=summary, quote=SPEC)))['status'] == 'sent'
    _, mid = await pilot.incoming(cid, 'book kar do')
    job = await pilot.claim()
    await refused(pilot, cid, job, close(job, [mid]) | {'quote': SPEC_B}, 'quote_terms_changed')

    other = await pilot.conversation()
    _, mid = await pilot.incoming(other, 'book kar do lekin full service chahiye')
    job = await pilot.claim()
    await refused(pilot, other, job, close(job, [mid]), 'no_clear_buy_request')

    third = await pilot.conversation()
    _, mid = await pilot.incoming(third, 'book kar do')
    job = await pilot.claim()
    discounted = close(job, [mid]) | {'quote': SPEC | {'discount': 500}}
    await refused(pilot, third, job, discounted, 'undisclosed_extras')


@needs_db
@pytest.mark.asyncio
async def test_direct_close_refused_when_the_window_is_closed_or_payment_method_differs(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    _, mid = await pilot.incoming(cid, 'Order karna hai')
    job = await pilot.claim()
    async with async_session_maker() as db:
        conv = await db.get(Conversation, cid)
        conv.last_customer_message_at = live.now() - timedelta(hours=24)
        await db.commit()
    await refused(pilot, cid, job, close(job, [mid]), 'window_closed')

    other = await pilot.conversation()
    _, mid = await pilot.incoming(other, 'Order karna hai')
    job = await pilot.claim()
    await refused(pilot, other, job, close(job, [mid], payment_method='hosted_link'), 'direct_close_decision_invalid')


@needs_db
@pytest.mark.asyncio
async def test_direct_close_refuses_a_cod_or_full_payment_quote_and_a_foreign_run_id(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    _, mid = await pilot.incoming(cid, 'Order karna hai')
    job = await pilot.claim()
    await refused(pilot, cid, job, close(job, [mid]) | {'quote': SPEC | {'payment_plan': 'cod'}}, 'direct_close_quote_unsupported')
    other = await pilot.conversation()
    _, mid = await pilot.incoming(other, 'Order karna hai')
    job = await pilot.claim()
    value = close(job, [mid])
    value['payment_decision']['quote_run_id'] = str(uuid4())
    await refused(pilot, other, job, value, 'direct_close_decision_invalid')


@needs_db
@pytest.mark.asyncio
async def test_existing_accept_offer_still_needs_a_sent_quote(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    _, mid = await pilot.incoming(cid, 'ok')
    job = await pilot.claim()
    value = close(job, [mid])
    value['payment_decision']['kind'] = 'accept_offer'
    result = await pilot.complete(job, value)
    assert result['status'] != 'sent' and not (await orders_and_payments(cid))[0]


# --- the offer turn: terms from code, the ask from the model ---------------------------------------

@needs_db
@pytest.mark.asyncio
@pytest.mark.parametrize('owner', [True, False])
async def test_offer_turn_asks_in_the_model_words_only_for_the_owner_brain(pilot, monkeypatch, owner):
    cid = await arrange(pilot, monkeypatch, owner=owner)
    await pilot.incoming(cid, 'Self transfer ka total batao')
    job = await pilot.claim()
    ask = 'Bas ek haan likh dijiye, QR turant bhej deti hoon.'
    assert (await pilot.complete(job, proposal(reply=ask, quote=SPEC, payment_offer=True)))['status'] == 'sent'
    body = pilot.sent[-1]['text']['body']
    assert 'Advance to confirm your order: ₹1,000' in body and 'Total: ₹2,999 · Self-transfer' in body
    assert body.endswith(ask) if owner else body.endswith('Shall I send the payment QR?')
    assert (ask in body) is owner
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job['id']))
        assert run.proposal['_payment_offer']['mechanism'] == 'direct_upi_qr'
