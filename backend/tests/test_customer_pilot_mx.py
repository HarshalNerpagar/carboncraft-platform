"""Storefront prices must survive quoting, rendering and historical quote reads."""
import pytest
from app.services.customer_pilot_policy import QuoteSpec, PilotProposal, compute_quote, render_reply, same_quote_spec

BASE = dict(tier='classic', service='self', custom=False, pickup=False, discount=0, payment_plan='advance')

@pytest.mark.parametrize('variant,self_price', [
    ('amex-gold', 299900), ('amex-platinum', 299900), ('black-centurion', 349900),
    ('black-centurion-forest', 349900), ('amex-satellite', 349900)])
@pytest.mark.parametrize('service,extra', [('self', 0), ('full', 50000)])
def test_all_live_mx_service_prices(variant, self_price, service, extra):
    quote = compute_quote(QuoteSpec(**(BASE | {'mx_variant': variant, 'service': service})))
    assert quote.total_paise == self_price + extra
    assert quote.pay_now_paise == 100000
    assert quote.balance_paise == self_price + extra - 100000
    assert quote.custom_surcharge_paise == 0

def test_mx_pickup_and_discount_do_not_change_the_deposit_or_discount_shipping():
    q = compute_quote(QuoteSpec(**(BASE | {'mx_variant':'amex-satellite','service':'full','pickup':True,'discount':500})))
    assert (q.card_total_paise, q.total_paise, q.pay_now_paise, q.balance_paise) == (349900,389900,140000,249900)

@pytest.mark.parametrize('change', [{'custom':True}, {'tier':'tapnpay','service':'full'}, {'mx_variant':'unknown-mx'}])
def test_unverified_mx_combinations_cannot_be_priced(change):
    with pytest.raises(ValueError):
        QuoteSpec(**(BASE | {'mx_variant':'amex-gold'} | change))

def test_trusted_mx_price_slots_and_variant_link():
    assert render_reply('{{mx_standard_self}} / {{mx_standard_full}}; {{mx_premium_self}} / {{mx_premium_full}}', None) == '₹2,999 / ₹3,499; ₹3,499 / ₹3,999'
    assert render_reply('{{mx_forest_link}}', None) == 'https://metalexpress.in/?design=black-centurion-forest'

def test_legacy_quotes_still_match_but_different_sku_never_matches():
    assert same_quote_spec(BASE, QuoteSpec(**BASE))
    gold = QuoteSpec(**BASE, mx_variant='amex-gold')
    assert not same_quote_spec(BASE, gold)
    assert not same_quote_spec(gold.model_dump(), QuoteSpec(**BASE, mx_variant='amex-platinum'))
    assert not same_quote_spec({'payment_plan':'advance'}, gold)
    schema = PilotProposal.model_json_schema()['$defs']['QuoteSpec']
    assert set(schema['properties']) == set(schema['required'])
    assert 'default' not in schema['properties']['mx_variant']
