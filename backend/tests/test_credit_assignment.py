"""
Unit tests for temporal credit assignment service.

Tests the mathematical correctness of exponential decay calculations.
"""

import math
from decimal import Decimal

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.credit_assignment import CreditAssignmentService


class TestExponentialDecayMath:
    """Test the mathematical correctness of exponential decay."""

    @pytest.fixture
    def service(self, db_session: AsyncSession):
        """Create service instance."""
        return CreditAssignmentService(db_session)

    def test_decay_factor_at_zero(self, service):
        """Test that decay factor at t=0 is exactly 1.0 (100%)."""
        decay_factor = service.calculate_decay_factor(
            time_delta_days=Decimal("0"),
            lambda_value=Decimal("0.1"),
        )
        assert decay_factor == Decimal("1.00000000"), "At t=0, decay should be 1.0"

    def test_decay_factor_at_half_life(self, service):
        """Test that decay factor at half-life is approximately 0.5."""
        # Half-life = ln(2) / λ = 0.693 / 0.1 ≈ 6.93 days
        half_life = Decimal("6.93")
        decay_factor = service.calculate_decay_factor(
            time_delta_days=half_life,
            lambda_value=Decimal("0.1"),
        )

        # Should be approximately 0.5 (within 1%)
        expected = Decimal("0.5")
        tolerance = Decimal("0.01")
        assert abs(decay_factor - expected) < tolerance, \
            f"At half-life ({half_life} days), decay should be ~0.5, got {decay_factor}"

    def test_decay_factor_decreases_over_time(self, service):
        """Test that decay factor decreases monotonically."""
        lambda_value = Decimal("0.1")

        decay_0 = service.calculate_decay_factor(Decimal("0"), lambda_value)
        decay_7 = service.calculate_decay_factor(Decimal("7"), lambda_value)
        decay_14 = service.calculate_decay_factor(Decimal("14"), lambda_value)
        decay_30 = service.calculate_decay_factor(Decimal("30"), lambda_value)

        assert decay_0 > decay_7 > decay_14 > decay_30, \
            "Decay factor should decrease over time"

    def test_decay_factor_never_negative(self, service):
        """Test that decay factor is always non-negative."""
        lambda_value = Decimal("0.1")

        for days in range(0, 365, 10):  # Test up to 1 year
            decay_factor = service.calculate_decay_factor(
                Decimal(str(days)),
                lambda_value,
            )
            assert decay_factor >= 0, \
                f"Decay factor should be non-negative at {days} days"

    def test_attributed_credit_calculation(self, service):
        """Test credit attribution calculation."""
        conversion_value = Decimal("2999.00")
        time_delta_days = Decimal("7")  # 7 days ago
        lambda_value = Decimal("0.1")

        credit, decay_factor = service.calculate_attributed_credit(
            conversion_value=conversion_value,
            time_delta_days=time_delta_days,
            lambda_value=lambda_value,
        )

        # Verify decay factor
        expected_decay = math.exp(-0.1 * 7)  # e^(-0.7) ≈ 0.4966
        assert abs(float(decay_factor) - expected_decay) < 0.0001, \
            f"Decay factor mismatch: expected {expected_decay}, got {decay_factor}"

        # Verify attributed credit
        expected_credit = conversion_value * Decimal(str(expected_decay))
        tolerance = Decimal("0.01")  # 1 paisa tolerance
        assert abs(credit - expected_credit) < tolerance, \
            f"Credit mismatch: expected {expected_credit}, got {credit}"

    def test_credited_at_conversion_time_is_full_value(self, service):
        """Test that messages at conversion time receive full credit."""
        conversion_value = Decimal("2999.00")

        credit, decay_factor = service.calculate_attributed_credit(
            conversion_value=conversion_value,
            time_delta_days=Decimal("0"),
            lambda_value=Decimal("0.1"),
        )

        assert decay_factor == Decimal("1.00000000"), "Decay at t=0 should be 1.0"
        assert credit == conversion_value, "Credit at t=0 should equal conversion value"

    def test_different_lambda_values(self, service):
        """Test that different lambda values produce different decay rates."""
        conversion_value = Decimal("1000.00")
        time_delta_days = Decimal("10")

        # Fast decay (λ = 0.2, half-life ≈ 3.5 days)
        credit_fast, _ = service.calculate_attributed_credit(
            conversion_value=conversion_value,
            time_delta_days=time_delta_days,
            lambda_value=Decimal("0.2"),
        )

        # Slow decay (λ = 0.05, half-life ≈ 13.9 days)
        credit_slow, _ = service.calculate_attributed_credit(
            conversion_value=conversion_value,
            time_delta_days=time_delta_days,
            lambda_value=Decimal("0.05"),
        )

        assert credit_fast < credit_slow, \
            "Higher lambda (faster decay) should result in lower credit for same time delta"

    def test_precision_maintained(self, service):
        """Test that decimal precision is maintained in calculations."""
        conversion_value = Decimal("2999.99")  # Odd value

        credit, decay_factor = service.calculate_attributed_credit(
            conversion_value=conversion_value,
            time_delta_days=Decimal("5.5"),  # Fractional days
            lambda_value=Decimal("0.1"),
        )

        # Verify credit has 4 decimal places (₹0.0001 precision)
        assert credit.as_tuple().exponent == -4, \
            "Credit should have 4 decimal places"

        # Verify decay factor has 8 decimal places
        assert decay_factor.as_tuple().exponent == -8, \
            "Decay factor should have 8 decimal places"

    def test_negative_time_handled_as_zero(self, service):
        """Test that negative time deltas are treated as zero."""
        # This shouldn't happen in practice, but ensure robustness
        decay_negative = service.calculate_decay_factor(
            time_delta_days=Decimal("-5"),
            lambda_value=Decimal("0.1"),
        )

        decay_zero = service.calculate_decay_factor(
            time_delta_days=Decimal("0"),
            lambda_value=Decimal("0.1"),
        )

        assert decay_negative == decay_zero == Decimal("1.00000000"), \
            "Negative time should be treated as zero"

    def test_mathematical_formula_correctness(self, service):
        """
        Comprehensive test of the formula: credit(t) = V₀ * e^(-λt)

        Verify against known values calculated independently.
        """
        test_cases = [
            # (conversion_value, days, lambda, expected_credit)
            (Decimal("1000.00"), Decimal("0"), Decimal("0.1"), Decimal("1000.00")),  # t=0
            (Decimal("1000.00"), Decimal("10"), Decimal("0.1"), Decimal("367.88")),  # e^(-1) ≈ 0.3679
            (Decimal("1000.00"), Decimal("20"), Decimal("0.1"), Decimal("135.34")),  # e^(-2) ≈ 0.1353
            (Decimal("2999.00"), Decimal("7"), Decimal("0.1"), Decimal("1489.13")),  # Real scenario
        ]

        for conv_value, days, lambda_val, expected in test_cases:
            credit, _ = service.calculate_attributed_credit(
                conversion_value=conv_value,
                time_delta_days=days,
                lambda_value=lambda_val,
            )

            # Allow 1 paisa tolerance for rounding
            tolerance = Decimal("0.01")
            assert abs(credit - expected) < tolerance, \
                f"Credit mismatch for {conv_value} at {days} days: " \
                f"expected {expected}, got {credit}"


class TestCreditAssignmentService:
    """Test the credit assignment service business logic."""

    @pytest.fixture
    def service(self, db_session: AsyncSession):
        """Create service instance."""
        return CreditAssignmentService(db_session)

    def test_min_credit_threshold(self, service):
        """Test that minimum credit threshold is respected."""
        assert service.MIN_CREDIT_THRESHOLD == Decimal("0.01"), \
            "Minimum credit threshold should be ₹0.01"

    def test_default_lambda(self, service):
        """Test default lambda value."""
        assert service.DEFAULT_LAMBDA == Decimal("0.1"), \
            "Default lambda should be 0.1 per day"

    def test_half_life_calculation(self, service):
        """Verify that half-life is approximately 6.93 days."""
        # Half-life = ln(2) / λ
        lambda_val = float(service.DEFAULT_LAMBDA)
        half_life = math.log(2) / lambda_val

        assert 6.9 < half_life < 7.0, \
            f"Half-life should be ~6.93 days, got {half_life}"


# Parametrized tests for edge cases
@pytest.mark.parametrize("time_delta,lambda_val", [
    (Decimal("0"), Decimal("0.1")),  # Immediate conversion
    (Decimal("0.5"), Decimal("0.1")),  # Half-day
    (Decimal("100"), Decimal("0.1")),  # Long time ago
    (Decimal("1"), Decimal("1.0")),  # Very fast decay
    (Decimal("100"), Decimal("0.01")),  # Very slow decay
])
def test_decay_factor_edge_cases(time_delta, lambda_val):
    """Test decay factor calculation with various edge cases."""
    service = CreditAssignmentService(None)  # No DB needed for pure math
    decay_factor = service.calculate_decay_factor(time_delta, lambda_val)

    # All decay factors should be between 0 and 1
    assert 0 <= decay_factor <= 1, \
        f"Decay factor out of range for t={time_delta}, λ={lambda_val}"

    # Verify against manual calculation
    expected = Decimal(str(math.exp(-float(lambda_val) * float(time_delta))))
    tolerance = Decimal("0.00000001")
    assert abs(decay_factor - expected) < tolerance, \
        f"Decay factor mismatch for t={time_delta}, λ={lambda_val}"
