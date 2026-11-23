"""QR moment v2 (flag qr_moment_v2.enabled, default off): pure checks, no database, no model, no provider."""
import re
import string
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.models.payment import PaymentType
from app.services import customer_pilot as live
from app.services import customer_pilot_qr_moment as qr
from app.services.customer_pilot_policy import QuoteSpec, compute_quote, render_reply, validate_reply_text, _inr

OFF = ({}, {'qr_moment_v2': None}, {'qr_moment_v2': {}}, {'qr_moment_v2': {'enabled': False}},
       {'qr_moment_v2': {'enabled': 'true'}}, {'qr_moment_v2': {'enabled': 1, 'confirm_hours': 3}})
ON = {'qr_moment_v2': {'enabled': True}}
SPEC = dict(tier='classic', service='self', custom=False, pickup=False, discount=0, payment_plan='advance')


# ---- flag off: nothing moves -----------------------------------------------------------------------------------
@pytest.mark.parametrize('cfg', OFF)
def test_flag_off_both_policies_are_byte_identical(cfg):
    assert not qr.enabled(cfg)
    for base in (live.SYSTEM_PROMPT, live.OWNER_POLICY):
        assert qr.policy(base, cfg, False) == base
        assert qr.policy(live.studio_policy(base, cfg, False), cfg, False) == live.studio_policy(base, cfg, False)


def test_the_base_and_owner_policies_themselves_are_unchanged():
    # Same fingerprints the design-studio suite pins: this workstream edits no shared policy text.
    from test_customer_pilot_design_studio_postgres import ED80213, _hash
    assert _hash(live.SYSTEM_PROMPT) == ED80213['system_prompt']
    assert _hash(live.OWNER_POLICY) == ED80213['owner_policy']
    assert _hash(live.OWNER_SITUATIONAL) == ED80213['situational']
    assert 'QR MOMENT' not in live.SYSTEM_PROMPT and 'QR MOMENT' not in live.OWNER_POLICY


# ---- flag on: the rules are present in both brains, never in the staff panel ------------------------------------
def test_flag_on_appends_the_rules_to_both_brains_only():
    for base in (live.SYSTEM_PROMPT, live.OWNER_POLICY):
        assert qr.policy(base, ON, False) == base + qr.QR_MOMENT_RULES
        assert qr.policy(base, ON, True) == base          # private staff panel
    rules = qr.QR_MOMENT_RULES
    for needle in ('{{payee_name}}', 'never type the payee', 'qr_moment.proof_sample_ids', 'qr_moment.confirm_hours',
                   'booking advance', "Never open with 'full COD isn't possible'", "'hmm'", 'not readiness to pay',
                   'Never send another summary asking whether to send the QR', 'BOTH routes', '{{route_self}}',
                   '{{route_full}}', 'End every payment-step reply with one short question', "customer's language"):
        assert needle in rules, needle
    # Every slot the rules mention must be one the renderer knows.
    validate_reply_text(' '.join(re.findall(r'\{\{[a-z_]+\}\}', rules)))


# ---- founder approval sheet --------------------------------------------------------------------------------------
def test_every_line_has_three_languages_with_the_same_placeholders():
    fields = lambda text: {f for _, f, _, _ in string.Formatter().parse(text) if f}
    for key, variants in qr.LINES.items():
        assert set(variants) == set(qr.LANGUAGES), key
        assert len({frozenset(fields(text)) for text in variants.values()}) == 1, key
        assert re.search('[ऀ-ॿ]', variants['hindi']), key
        for text in variants.values():
            assert '—' not in text and '**' not in text and not re.search(r'https?://', text), key


def test_config_is_sanitised():
    assert qr.confirm_hours({}) == qr.DEFAULT_CONFIRM_HOURS
    for bad in (0, 49, '2', True, 2.5, None):
        assert qr.confirm_hours({'qr_moment_v2': {'confirm_hours': bad}}) == qr.DEFAULT_CONFIRM_HOURS
    assert qr.confirm_hours({'qr_moment_v2': {'confirm_hours': 4}}) == 4
    roles = {'english': "  our founder's   father ", 'hinglish': 'call 98765', 'hindi': 'x' * 81}
    cfg = {'qr_moment_v2': {'payee_role': roles}}
    assert qr.payee_role(cfg, 'english') == "our founder's father"
    assert qr.payee_role(cfg, 'hinglish') is None and qr.payee_role(cfg, 'hindi') is None
    assert qr.payee_role({}, 'english') is None


# ---- bare acknowledgements ---------------------------------------------------------------------------------------
@pytest.mark.parametrize('text', ['Ok', 'ok.', 'Okk 👍', 'okay sir', 'Hmm', 'hmmm', 'Acha', 'achha ji', 'Theek hai',
                                  'thik hai bhai', 'Ji', '👍', '🙏🏻', 'ठीक है', 'अच्छा', 'हम्म', 'ओके जी', 'k'])
def test_bare_acknowledgements(text):
    assert qr.bare_ack(text)


@pytest.mark.parametrize('text', ['ok send', 'Ok?', 'yes', 'haan', 'ok 1000', 'sir', 'hai', '', 'ok but cod?',
                                  'Thik hai qr dalo', 'QR bhejo', 'okay let me think', 'nahi', 'ok kitna', 'ok send QR please'])
def test_not_bare_acknowledgements(text):
    assert not qr.bare_ack(text)


# ---- the QR explanation ------------------------------------------------------------------------------------------
def fake(amount=1000, total=2999, plan='advance', pickup=0, full=False):
    quote = {'spec': {**SPEC, 'payment_plan': plan}, 'pickup_fee_paise': pickup * 100}
    payment = SimpleNamespace(amount=Decimal(amount), payment_type=PaymentType.FULL if full else PaymentType.ADVANCE,
                              gateway_response={'quote': quote})
    order = SimpleNamespace(amount=Decimal(total), total_paid=Decimal(0), order_number='CC-TEST-0001')
    return payment, order


@pytest.mark.parametrize('language', qr.LANGUAGES)
def test_explanation_states_payee_reason_time_advance_and_ends_on_a_question(language):
    payment, order = fake()
    cfg = {'qr_moment_v2': {'enabled': True, 'confirm_hours': 3, 'payee_role': {language: 'role-' + language}}}
    text = qr.explanation(payment, order, 'Synthetic Receiver', 'TAP LINE', language, cfg)
    assert text.count('Synthetic Receiver') == 1 and 'role-' + language in text
    assert '₹1,000' in text and '₹2,999' in text and '₹1,999' in text and 'CC-TEST-0001' in text and 'TAP LINE' in text
    assert qr.line('QR-REST', language, rest='₹1,999') in text
    assert qr.line('QR-CONFIRM', language, confirm_hours=3) in text
    assert text.endswith(qr.line('QR-ASK', language)) and text.endswith('?')
    assert 'Shall I' not in text
    if language == 'hindi':
        assert 'Advance' not in text and 'Please' not in text


def test_explanation_without_a_role_uses_the_plain_payee_line_and_cod_and_pickup_variants():
    payment, order = fake(amount=1400, total=3899, plan='cod', pickup=400)
    text = qr.explanation(payment, order, 'Synthetic Receiver', None, 'hinglish', ON)
    assert qr.line('QR-PAYEE-NOROLE', 'hinglish', payee_name='Synthetic Receiver') in text
    assert qr.line('QR-REST-COD', 'hinglish', rest='₹2,499') in text and '₹400 pickup shamil hai' in text
    assert qr.line('QR-CONFIRM', 'hinglish', confirm_hours=qr.DEFAULT_CONFIRM_HOURS) in text


def test_proof_line_goes_just_before_the_question():
    payment, order = fake()
    text = qr.with_proof(qr.explanation(payment, order, 'R', None, 'english', ON), 'english')
    *_, proof, ask = text.split('\n\n')
    assert proof == qr.line('QR-PROOF', 'english') and ask == qr.line('QR-ASK', 'english')


# ---- the offer card ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize('language', qr.LANGUAGES)
def test_offer_card_in_the_customers_language_with_one_question(language):
    quote = compute_quote(QuoteSpec(**{**SPEC, 'service': 'full', 'pickup': True}))
    body = qr.offer_body(quote, language, tap='TAP')
    assert _inr(quote.pay_now_paise) in body and _inr(quote.total_paise) in body and _inr(quote.balance_paise) in body
    assert body.endswith(qr.line('OFFER-ASK', language)) and body.count('?') == 1
    assert 'Shall I send the payment QR?' not in body
    if language != 'hindi':
        # Same tokens the consent gateway's sent-terms check reads.
        plain = body.lower().replace('*', '').replace(',', '')
        assert re.search(r'total[\s:]*₹' + str(quote.total_paise // 100), plain)
        assert re.search(r'advance[\s:]*₹' + str(quote.pay_now_paise // 100), plain)
        assert 'full service' in plain and 'pickup' in plain
    assert qr.offer_body(quote, language, ask='Her own words?').endswith('Her own words?')


def test_payment_offer_card_is_english_template_when_flag_off():
    from app.services.customer_pilot_payments import review_payload
    quote = compute_quote(QuoteSpec(**SPEC))
    run = SimpleNamespace(id='run-1')
    off = review_payload(run, quote, None, direct=True)['text']['body']
    assert off.endswith('Shall I send the payment QR?') and 'Advance to confirm your order' in off
    on = review_payload(run, quote, None, direct=True, language='hinglish')['text']['body']
    assert on.endswith('Booking advance ka QR bhej doon?')


# ---- slots -------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize('extra', [{}, {'mx_variant': 'amex-gold'}, {'custom': True}, {'discount': 300}])
def test_both_routes_are_priced_by_the_calculator(extra):
    quote = compute_quote(QuoteSpec(**{**SPEC, **extra}))
    text = render_reply('Self {{route_self}}, full {{route_full}}, pickup {{pickup_fee}}', quote)
    self_price = compute_quote(QuoteSpec(**{**SPEC, **extra, 'service': 'self'})).card_total_paise
    full_price = compute_quote(QuoteSpec(**{**SPEC, **extra, 'service': 'full'})).card_total_paise
    assert text == f'Self {_inr(self_price)}, full {_inr(full_price)}, pickup ₹400'
    assert full_price > self_price


def test_route_slots_need_a_single_classic_quote():
    with pytest.raises(ValueError):
        render_reply('{{route_self}}', None)
    tap = compute_quote(QuoteSpec(**{**SPEC, 'tier': 'tapnpay', 'service': 'full'}))
    with pytest.raises(ValueError):
        render_reply('{{route_full}}', tap)


def test_payee_name_is_a_backend_slot_only():
    assert render_reply('Payment goes to *{{payee_name}}*.', None, payee_name='Synthetic Receiver') == \
        'Payment goes to *Synthetic Receiver*.'
    with pytest.raises(ValueError):  # no backend value (flag off): rejected, as an unknown slot was before
        render_reply('Payment goes to {{payee_name}}.', None)


def test_proof_ids_only_take_real_sample_photos_at_most_three():
    from app.services.customer_pilot_media import samples
    photos = [item['id'] for item in samples() if item.get('asset_kind') == 'sample_photo']
    assert len(photos) >= 4
    assert qr.proof_ids({}) == []
    cfg = {'qr_moment_v2': {'proof_sample_ids': ['missing', photos[0], photos[0], photos[1], photos[2], photos[3]]}}
    assert qr.proof_ids(cfg) == photos[:3]
    assert qr.proof_ids({'qr_moment_v2': {'proof_sample_ids': 'sample'}}) == []
