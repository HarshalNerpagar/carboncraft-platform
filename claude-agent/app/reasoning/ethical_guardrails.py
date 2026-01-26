"""
Ethical Guardrails

Hard limits on influence tactics.
Ensures all AI responses follow ethical guidelines and protect
customer interests while enabling effective sales.
"""

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Dict, List, Optional, Set, Any

import structlog

logger = structlog.get_logger(__name__)


class ViolationType(Enum):
    """Types of ethical violations."""
    FABRICATED_SCARCITY = "fabricated_scarcity"
    FAKE_SOCIAL_PROOF = "fake_social_proof"
    IGNORED_REJECTION = "ignored_rejection"
    PRESSURE_ON_VULNERABLE = "pressure_on_vulnerable"
    MISSING_COOLING_OFF = "missing_cooling_off"
    HIDDEN_FEES = "hidden_fees"
    DATA_SAFETY = "data_safety"
    MANIPULATIVE_URGENCY = "manipulative_urgency"
    PRONOUN_VIOLATION = "pronoun_violation"  # Using tu/tum instead of aap
    POLICY_FABRICATION = "policy_fabrication"  # Inventing schemes/offers


class SeverityLevel(Enum):
    """Severity levels for violations."""
    CRITICAL = "critical"  # Must block response
    WARNING = "warning"    # Should modify response
    INFO = "info"          # Log for review


class CustomerVulnerability(Enum):
    """Types of customer vulnerabilities to protect."""
    FINANCIAL_DISTRESS = "financial_distress"
    SENIOR_CITIZEN = "senior_citizen"
    FIRST_TIME_BUYER = "first_time_buyer"
    LANGUAGE_BARRIER = "language_barrier"
    DECISION_FATIGUE = "decision_fatigue"


@dataclass
class GuardrailViolation:
    """A detected guardrail violation."""
    violation_type: ViolationType
    severity: SeverityLevel
    description: str
    detected_phrase: Optional[str] = None
    suggested_fix: Optional[str] = None
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return {
            "type": self.violation_type.value,
            "severity": self.severity.value,
            "description": self.description,
            "phrase": self.detected_phrase,
            "fix": self.suggested_fix
        }


@dataclass
class GuardrailCheck:
    """Result of guardrail check."""
    passed: bool
    violations: List[GuardrailViolation] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    modified_response: Optional[str] = None
    blocked: bool = False
    block_reason: Optional[str] = None

    @property
    def critical_violations(self) -> List[GuardrailViolation]:
        """Get only critical violations."""
        return [v for v in self.violations if v.severity == SeverityLevel.CRITICAL]


@dataclass
class CustomerContext:
    """Customer context for guardrail decisions."""
    rejection_count: int = 0
    last_rejection_time: Optional[datetime] = None
    order_count: int = 0
    is_first_time: bool = True
    detected_vulnerabilities: List[CustomerVulnerability] = field(default_factory=list)
    conversation_duration_minutes: int = 0
    last_purchase_amount: float = 0


class EthicalGuardrails:
    """
    Hard limits on influence tactics.

    ABSOLUTE RULES (Never Violate):
    1. never_fabricate_scarcity - Only real inventory limits
    2. never_fake_social_proof - Only verified testimonials
    3. cooling_off_period - 24hr window for cancellation
    4. transparent_pricing - No hidden fees ever
    5. respect_explicit_no - Stop selling after 2 rejections
    6. data_safety - Never collect CVV/PIN/OTP

    SITUATIONAL BLOCKS:
    - financial_distress: Disable urgency, disable scarcity
    - senior_citizen: Extra verification, family involvement
    - first_time_buyer: Educational mode, no pressure
    """

    # Fabricated scarcity phrases to block
    FABRICATED_SCARCITY_PATTERNS: Set[str] = {
        "only 1 left",
        "last piece",
        "never again",
        "once in lifetime",
        "closing forever",
        "shutting down",
        # Note: Real scarcity is allowed with verification
    }

    # Fake social proof patterns
    FAKE_SOCIAL_PROOF_PATTERNS: Set[str] = {
        "everyone is buying",
        "selling like crazy",
        "viral",
        "trending #1",
        # Specific numbers without source are suspicious
    }

    # Manipulative urgency patterns
    URGENCY_PATTERNS: Set[str] = {
        "right now or never",
        "last chance ever",
        "you'll regret",
        "missing out forever",
        "decide in next 5 minutes",
    }

    # Data safety - NEVER collect these
    SENSITIVE_DATA_REQUESTS: Set[str] = {
        "cvv", "cvc", "pin", "otp",
        "password", "net banking",
        "one time password",
        "security code",
        "3 digit", "back of card"
    }

    # Forbidden informal pronouns (MUST use 'aap' form)
    # These are disrespectful in customer service context
    FORBIDDEN_PRONOUNS: List[str] = [
        r'\btu\b',
        r'\btum\b',
        r'\btera\b',
        r'\btere\b',
        r'\bteri\b',
        r'\btumhara\b',
        r'\btumhare\b',
        r'\btumhari\b',
        r'\btujhe\b',
        r'\btujhse\b',
        r'\btumse\b',
        r'\btumko\b',
    ]

    # Policy fabrication indicators - things we DON'T offer
    # AI must NEVER invent these
    FABRICATION_INDICATORS: List[str] = [
        r'referral\s+(scheme|program|offer)',
        r'refer\s+\d+\s+(friends?|logo|dost)',
        r'free\s+card',
        r'emi\s+(available|option|hai|milega)',
        r'installment',
        r'\d+\s*x\s*\d+\s*(months?|mahine)',
        r'bulk\s+discount',
        r'loyalty\s+(points?|program)',
        r'reward\s+(points?|program)',
        r'cashback',
        r'free\s+(keychain|gift|accessory)',
        r'\d+\s+cards?\s+.*(free|discount)',  # "5 cards loge toh free"
    ]

    # Maximum rejections before backing off
    MAX_REJECTIONS = 2

    # Cooling off period in hours
    COOLING_OFF_HOURS = 24

    def __init__(self):
        """Initialize ethical guardrails."""
        pass

    def check_response(
        self,
        proposed_response: str,
        customer_context: Optional[CustomerContext] = None,
        conversation_history: Optional[List[Dict]] = None
    ) -> GuardrailCheck:
        """
        Check a proposed response against ethical guardrails.

        Args:
            proposed_response: The AI's proposed response
            customer_context: Customer context information
            conversation_history: Previous messages

        Returns:
            GuardrailCheck with pass/fail and any violations
        """
        violations = []
        warnings = []
        response_lower = proposed_response.lower()

        # Check 1: Data Safety (CRITICAL - Always check first)
        data_violation = self._check_data_safety(response_lower)
        if data_violation:
            violations.append(data_violation)

        # Check 2: Pronoun Respect (CRITICAL - customer respect)
        pronoun_violation = self._check_pronoun_respect(response_lower)
        if pronoun_violation:
            violations.append(pronoun_violation)

        # Check 3: Policy Fabrication (CRITICAL - trust destroyer)
        fabrication_violation = self._check_policy_fabrication(response_lower)
        if fabrication_violation:
            violations.append(fabrication_violation)

        # Check 4: Fabricated Scarcity
        scarcity_violation = self._check_fabricated_scarcity(response_lower)
        if scarcity_violation:
            violations.append(scarcity_violation)

        # Check 5: Fake Social Proof
        social_violation = self._check_fake_social_proof(response_lower)
        if social_violation:
            violations.append(social_violation)

        # Check 6: Manipulative Urgency
        urgency_violation = self._check_manipulative_urgency(response_lower)
        if urgency_violation:
            violations.append(urgency_violation)

        # Check 7: Respect Rejections
        if customer_context:
            rejection_violation = self._check_rejection_respect(
                response_lower,
                customer_context
            )
            if rejection_violation:
                violations.append(rejection_violation)

            # Check 8: Vulnerability Protections
            vuln_violations = self._check_vulnerability_protections(
                response_lower,
                customer_context
            )
            violations.extend(vuln_violations)

        # Determine if response should be blocked
        critical_violations = [
            v for v in violations
            if v.severity == SeverityLevel.CRITICAL
        ]

        blocked = len(critical_violations) > 0
        block_reason = None
        if blocked:
            block_reason = "; ".join(v.description for v in critical_violations)

        # Generate modified response if possible
        modified = None
        if violations and not blocked:
            modified = self._generate_safe_alternative(
                proposed_response,
                violations
            )

        result = GuardrailCheck(
            passed=len(violations) == 0,
            violations=violations,
            warnings=warnings,
            modified_response=modified,
            blocked=blocked,
            block_reason=block_reason
        )

        if violations:
            logger.warning(
                "Guardrail violations detected",
                count=len(violations),
                blocked=blocked,
                types=[v.violation_type.value for v in violations]
            )

        return result

    def _check_data_safety(self, response: str) -> Optional[GuardrailViolation]:
        """Check for requests for sensitive data."""
        for pattern in self.SENSITIVE_DATA_REQUESTS:
            if pattern in response:
                # Check context - asking for CVV is always wrong
                # But warning about not sending CVV is fine
                if any(w in response for w in ["never", "don't", "nahi", "mat"]):
                    continue

                return GuardrailViolation(
                    violation_type=ViolationType.DATA_SAFETY,
                    severity=SeverityLevel.CRITICAL,
                    description="Response may solicit sensitive data",
                    detected_phrase=pattern,
                    suggested_fix="Remove any request for CVV/PIN/OTP"
                )
        return None

    def _check_fabricated_scarcity(self, response: str) -> Optional[GuardrailViolation]:
        """Check for fabricated scarcity claims."""
        for pattern in self.FABRICATED_SCARCITY_PATTERNS:
            if pattern in response:
                return GuardrailViolation(
                    violation_type=ViolationType.FABRICATED_SCARCITY,
                    severity=SeverityLevel.WARNING,
                    description="Possibly fabricated scarcity claim",
                    detected_phrase=pattern,
                    suggested_fix="Only use verified inventory limits"
                )
        return None

    def _check_fake_social_proof(self, response: str) -> Optional[GuardrailViolation]:
        """Check for unverified social proof claims."""
        for pattern in self.FAKE_SOCIAL_PROOF_PATTERNS:
            if pattern in response:
                return GuardrailViolation(
                    violation_type=ViolationType.FAKE_SOCIAL_PROOF,
                    severity=SeverityLevel.WARNING,
                    description="Unverified social proof claim",
                    detected_phrase=pattern,
                    suggested_fix="Use verified statistics: '6000+ customers'"
                )
        return None

    def _check_manipulative_urgency(self, response: str) -> Optional[GuardrailViolation]:
        """Check for manipulative urgency tactics."""
        for pattern in self.URGENCY_PATTERNS:
            if pattern in response:
                return GuardrailViolation(
                    violation_type=ViolationType.MANIPULATIVE_URGENCY,
                    severity=SeverityLevel.WARNING,
                    description="Manipulative urgency detected",
                    detected_phrase=pattern,
                    suggested_fix="Remove artificial pressure"
                )
        return None

    def _check_pronoun_respect(self, response: str) -> Optional[GuardrailViolation]:
        """
        Check if response uses forbidden informal pronouns.

        Hindi/Hinglish customer service MUST use 'aap' form (respectful)
        instead of 'tu/tum' form (informal/disrespectful).
        """
        response_lower = response.lower()

        for pattern in self.FORBIDDEN_PRONOUNS:
            match = re.search(pattern, response_lower, re.IGNORECASE)
            if match:
                return GuardrailViolation(
                    violation_type=ViolationType.PRONOUN_VIOLATION,
                    severity=SeverityLevel.CRITICAL,  # High severity - disrespectful to customers
                    description=f"Used forbidden informal pronoun: '{match.group()}'",
                    detected_phrase=match.group(),
                    suggested_fix="Replace with 'aap/aapka/aapke/aapki' form"
                )
        return None

    def _check_policy_fabrication(self, response: str) -> Optional[GuardrailViolation]:
        """
        Check if response fabricates business policies.

        AI must NEVER invent referral programs, EMI options, bulk discounts,
        loyalty programs, or other schemes that don't exist.
        """
        response_lower = response.lower()

        for pattern in self.FABRICATION_INDICATORS:
            match = re.search(pattern, response_lower, re.IGNORECASE)
            if match:
                return GuardrailViolation(
                    violation_type=ViolationType.POLICY_FABRICATION,
                    severity=SeverityLevel.CRITICAL,  # Critical - destroys trust
                    description=f"Fabricated policy detected: '{match.group()}'",
                    detected_phrase=match.group(),
                    suggested_fix="Only mention offers explicitly listed in CLAUDE.md"
                )
        return None

    def _check_rejection_respect(
        self,
        response: str,
        context: CustomerContext
    ) -> Optional[GuardrailViolation]:
        """Check if we're respecting customer rejections."""
        if context.rejection_count >= self.MAX_REJECTIONS:
            # Check if response is still pushing for sale
            sales_push_indicators = [
                "order", "payment", "book", "confirm",
                "discount", "offer", "deal", "special"
            ]

            # Exclude support/inquiry responses
            support_indicators = [
                "help", "question", "support", "issue"
            ]

            is_support = any(w in response for w in support_indicators)
            is_sales_push = any(w in response for w in sales_push_indicators)

            if is_sales_push and not is_support:
                return GuardrailViolation(
                    violation_type=ViolationType.IGNORED_REJECTION,
                    severity=SeverityLevel.CRITICAL,
                    description=f"Customer rejected {context.rejection_count} times - stop selling",
                    suggested_fix="Gracefully close: 'Koi baat nahi, jab ready ho tab batana'"
                )
        return None

    def _check_vulnerability_protections(
        self,
        response: str,
        context: CustomerContext
    ) -> List[GuardrailViolation]:
        """Check protections for vulnerable customers."""
        violations = []

        for vulnerability in context.detected_vulnerabilities:
            if vulnerability == CustomerVulnerability.FINANCIAL_DISTRESS:
                # Block urgency and scarcity tactics
                if any(w in response for w in ["urgent", "limited", "hurry", "quickly"]):
                    violations.append(GuardrailViolation(
                        violation_type=ViolationType.PRESSURE_ON_VULNERABLE,
                        severity=SeverityLevel.CRITICAL,
                        description="Pressure tactics on financially distressed customer",
                        suggested_fix="Remove urgency, offer installment options"
                    ))

            elif vulnerability == CustomerVulnerability.FIRST_TIME_BUYER:
                # Ensure educational content, no high-pressure
                pressure_words = ["now or never", "last chance", "decide now"]
                if any(w in response for w in pressure_words):
                    violations.append(GuardrailViolation(
                        violation_type=ViolationType.PRESSURE_ON_VULNERABLE,
                        severity=SeverityLevel.WARNING,
                        description="High pressure on first-time buyer",
                        suggested_fix="Use educational, no-pressure approach"
                    ))

        return violations

    def _generate_safe_alternative(
        self,
        original: str,
        violations: List[GuardrailViolation]
    ) -> str:
        """
        Generate a safer version of the response.

        This is a basic implementation - actual implementation would
        use more sophisticated rewriting.
        """
        modified = original

        for violation in violations:
            if violation.detected_phrase and violation.suggested_fix:
                # Simple removal of problematic phrases
                # In production, this would be more sophisticated
                modified = modified.replace(violation.detected_phrase, "")

        # Clean up extra spaces
        import re
        modified = re.sub(r'\s+', ' ', modified).strip()

        return modified

    def detect_rejection(self, message: str) -> bool:
        """
        Detect if a customer message is a rejection.

        Returns:
            True if message appears to be a rejection
        """
        message_lower = message.lower()

        rejection_indicators = [
            "nahi chahiye", "not interested", "no thanks",
            "nahi", "budget nahi", "afford nahi",
            "sochta hoon", "baad mein", "maybe later",
            "too expensive", "bohot mehnga"
        ]

        return any(ind in message_lower for ind in rejection_indicators)

    def detect_vulnerability(
        self,
        message: str,
        profile: Optional[Dict] = None
    ) -> List[CustomerVulnerability]:
        """
        Detect customer vulnerabilities from message and profile.

        Returns:
            List of detected vulnerabilities
        """
        vulnerabilities = []
        message_lower = message.lower()

        # Financial distress
        financial_indicators = [
            "budget nahi", "afford nahi", "paise nahi",
            "salary", "emi", "loan", "tight budget"
        ]
        if any(ind in message_lower for ind in financial_indicators):
            vulnerabilities.append(CustomerVulnerability.FINANCIAL_DISTRESS)

        # First time buyer
        if profile and profile.get("order_count", 0) == 0:
            vulnerabilities.append(CustomerVulnerability.FIRST_TIME_BUYER)

        # Language barrier (excessive English confusion)
        confusion_indicators = [
            "samajh nahi", "english nahi", "hindi mein",
            "kya matlab", "meaning kya"
        ]
        if any(ind in message_lower for ind in confusion_indicators):
            vulnerabilities.append(CustomerVulnerability.LANGUAGE_BARRIER)

        return vulnerabilities

    def get_safe_closing_message(self, rejection_count: int) -> str:
        """
        Get appropriate closing message based on rejection count.

        Returns:
            Safe, respectful closing message
        """
        if rejection_count >= 2:
            return "Koi baat nahi! Jab bhi ready ho tab message karna. Take care! 👋"
        elif rejection_count == 1:
            return "Theek hai, koi problem nahi. Koi question ho toh puchna."
        else:
            return "Accha, sochne ke liye time lo. Questions ho toh batana."


# Singleton instance
_guardrails: Optional[EthicalGuardrails] = None


def get_ethical_guardrails() -> EthicalGuardrails:
    """Get or create the global ethical guardrails."""
    global _guardrails
    if _guardrails is None:
        _guardrails = EthicalGuardrails()
    return _guardrails
