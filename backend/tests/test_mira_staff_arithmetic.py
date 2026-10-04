"""Pure decimal arithmetic and untrusted-expression boundaries for reviewed prices."""
from decimal import Decimal
import pytest
from app.services.customer_pilot_staff_prices import calculate, PriceResolutionError, approved_numbers


@pytest.mark.parametrize('expression,source,expected', [
    ('3499 * 2 - 1000', '₹3,499 per card; ₹1,000 off for two cards.', '5998'),
    ('(3499 - 1000) * 2', '₹3,499 per card; ₹1,000 off each of two cards.', '4998'),
    ('(3499 * 2 - 1000) / 2', '₹3,499 each, two cards and ₹1,000 discount.', '2999'),
    ('3499 × 2 − 1000 + 400', 'Two cards at 3499, discount 1000, single pickup 400.', '6398'),
    ('3499 * 2 * (1 - 10 / 100)', 'Two cards at ₹3499. Approve 10% off.', '6298.2'),
    ('1999.99 + 400', 'Price 1,999.99 with pickup 400.', '2399.99'),
    ('100000 - 1000', 'Approved ₹1,00,000 less ₹1,000.', '99000'),
    ('5999 / 2', 'Total 5999 split between two cards.', '2999.5'),
])
def test_checked_price_math(expression, source, expected):
    assert calculate(expression, source)[0] == Decimal(expected)


@pytest.mark.parametrize('expression,source', [
    ('3499 * 2 - 1500', '3499 each, two cards with 1000 discount'),
    ('3499 / 0', '3499 and 0'),
    ('1 / 3', '1 and 3'),
    ('1000 - 3499', '1000 and 3499'),
    ('3499 ** 2', '3499 and two'),
    ('__import__("os")', '3499'),
    ('3499 // 2', '3499 and two'),
    ('1e3', '1000'),
    ('(3499).real', '3499'),
    ('True', '1'),
    ('3499 +', '3499'),
    ('1000000 * 1000000', '1000000'),
    ('1+' * 30 + '1', '1'),
])
def test_invalid_or_unsupported_math_has_no_result(expression, source):
    with pytest.raises(PriceResolutionError): calculate(expression, source)


def test_numbers_keep_paise_and_sentence_punctuation_without_partial_matches():
    assert approved_numbers('Use ₹3,499.99, plus ₹400. Total ₹1,00,000.') == {Decimal('3499.99'), Decimal(400), Decimal(100000)}
    assert approved_numbers('Not a supported amount: 1.234 or accountABC5998.') == set()


@pytest.mark.parametrize('text,expected', [
    ('addition Rs.1000 cost', '1000'), ('Rs1000', '1000'), ('rs. 1,000', '1000'),
    ('INR1000', '1000'), ('inr 1,000.50', '1000.50'), ('₹1000', '1000'),
    ('Rupees1000', '1000'), ('RS.1,00,000.25', '100000.25'),
])
def test_currency_prefixes_authorize_exact_staff_literal(text, expected):
    assert approved_numbers(text) == {Decimal(expected)}


@pytest.mark.parametrize('text', ['ARS1000', 'ORDERINR1000', 'priceRs.1000', 'Rs.1000abc', 'Rs.1.234'])
def test_currency_normalization_does_not_accept_partial_identifiers(text):
    assert approved_numbers(text) == set()
