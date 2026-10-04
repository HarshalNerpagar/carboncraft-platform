"""Payment payload correctness, separate from the live founder scan trial."""
from urllib.parse import parse_qs, urlparse

import pytest

from app.services.customer_pilot_qr import direct_upi_uri, fixed_qr_request, validate_fixed_qr


def test_direct_qr_preserves_exact_recipient_amount_and_reference():
    uri = direct_upi_uri(upi_id="test.receiver@bank", recipient="Test & Receiver",
                         amount_paise=199999, reference="CC-TEST-01")
    assert urlparse(uri).scheme == "upi"
    assert parse_qs(urlparse(uri).query) == {"pa": ["test.receiver@bank"],
        "pn": ["Test & Receiver"], "am": ["1999.99"], "cu": ["INR"],
        "tn": ["CarbonCraft CC-TEST-01"], "tr": ["CC-TEST-01"]}


@pytest.mark.parametrize("changes", [{"amount_paise": 0}, {"amount_paise": -1},
    {"amount_paise": True}, {"amount_paise": 100.1}, {"upi_id": "x@bank&pa=other@bank"},
    {"reference": "bad&am=1"}, {"recipient": "Test\nOther"}])
def test_invalid_direct_payment_details_are_rejected(changes):
    args = dict(upi_id="test.receiver@bank", recipient="Test Receiver",
                amount_paise=100, reference="CC-TEST-01")
    with pytest.raises(ValueError):
        direct_upi_uri(**(args | changes))


@pytest.mark.parametrize("changes", [{"payment_amount": 101}, {"usage": "multiple_use"},
    {"fixed_amount": False}, {"status": "closed"}, {"notes": {"test_id": "another"}},
    {"close_by": 1}, {"id": None}, {"type": "other"}, {"payment_amount": True}])
def test_provider_response_must_match_prepared_amount_and_identity(changes):
    request = fixed_qr_request(amount_paise=100, reference="CC-TEST-01", expires_at=1800000000)
    good = request | {"id": "qr_test", "status": "active"}
    validate_fixed_qr(good, request)
    with pytest.raises(ValueError):
        validate_fixed_qr(good | changes, request)
