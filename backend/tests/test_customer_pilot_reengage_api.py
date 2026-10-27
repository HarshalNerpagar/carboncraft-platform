"""The founder's Rs 3,000/month ceiling cannot be raised through the API."""
import pytest
from pydantic import ValidationError

from app.api.admin.customer_pilot_reengage import MAX_MONTHLY_BUDGET_PAISE, ReengageConfig


def config(**changes):
    return dict(enabled=True, tiers=[1], daily_cap=40, monthly_budget_paise=300_000) | changes


def test_ceiling_is_three_thousand_rupees():
    assert MAX_MONTHLY_BUDGET_PAISE == 300_000
    assert ReengageConfig(**config()).monthly_budget_paise == 300_000


@pytest.mark.parametrize('value', [300_001, 1_000_000, -1])
def test_budget_outside_the_ceiling_is_rejected(value):
    with pytest.raises(ValidationError):
        ReengageConfig(**config(monthly_budget_paise=value))


@pytest.mark.parametrize('changes', [{'tiers': []}, {'daily_cap': 0}, {'daily_cap': 201}, {'unknown': 1}])
def test_malformed_settings_are_rejected(changes):
    with pytest.raises(ValidationError):
        ReengageConfig(**config(**changes))
