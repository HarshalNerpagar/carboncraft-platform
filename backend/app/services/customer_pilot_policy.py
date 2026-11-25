"""Bounded proposal contracts and India quote policy for the founder pilot.

No model, database, payment, courier, or messaging calls belong here. Prices mirror
the storefront constants plus COMMERCIAL-RULES.md (2026-09-29). A quote covers one card, or up to
MAX_CARDS cards in one order (extra_cards), each priced exactly like a single card of its type. These are
quotes, not authority to collect payment or release production.
"""

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
import re
from typing import Annotated, Literal, get_args
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_serializer, model_validator
from pydantic_core import PydanticCustomError
from app.services.customer_pilot_payment_payload import ShippingAddress
from app.services.customer_pilot_amex_resources import ApprovedResource
from app.services.order_guide_chapters import CHAPTERS

CHAPTER_RESOURCES = tuple(CHAPTERS)  # owner brain only; see OwnerPilotProposal

POLICY_VERSION = "founder-IN-2026-10-01-mx-v2"

# Live MetalExpress storefront and products.ts verified 1 October 2026.
MXVariant = Literal['amex-platinum', 'amex-gold', 'black-centurion', 'amex-satellite', 'black-centurion-forest']
MX_PRODUCTS = {
    'amex-platinum': ('AMEX Platinum (Silver)', 299900),
    'amex-gold': ('AMEX Gold', 299900),
    'black-centurion': ('Black Centurion', 349900),
    'amex-satellite': ('AMEX Satellite', 349900),
    'black-centurion-forest': ('Black Centurion Forest', 349900),
}

# Conservative: redact any card-sized digit sequence, even if it fails Luhn.
# Zero-width separators and Unicode digits must not evade this check.
_ZERO_WIDTH = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]")
_CARD_NUMBER = re.compile(r"(?<!\d)\d(?:[\s\-]*\d){11,18}(?![\s\-]*\d)")
_LABELLED_SECRET = re.compile(
    r"\b(?:cvv2?|cvc2?|otp|pin|password|passcode|security\s+code)"
    r"(?:\s+(?:is|hai|number|code))?\s*[:=\-]?\s*"
    r"\d(?:[\s\-]*\d){2,9}\b"
    r"|\b(?:password|passcode)\s*(?:[:=]|\bis\b|\bhai\b)\s*[^\s,;]{3,64}",
    re.IGNORECASE,
)
_URL = re.compile(r"(?:https?://|www\.|(?:[a-z0-9-]+\.)+[a-z]{2,63}(?:\b|/))", re.IGNORECASE)
_MONEY = re.compile(
    r"(?:₹|\bINR\b|\bRs\.?)\s*\d|\d[\d,.]*\s*(?:rupees?\b|rupaye\b|rs\b|inr\b|₹)",
    re.IGNORECASE,
)
_SLOT = re.compile(r"\{\{([a-z_]+)\}\}")
PRICE_SLOTS = frozenset({"classic_self", "classic_full", "custom_self", "custom_full", "tapnpay", "custom_tapnpay",
    "pickup_fee", "classic_deposit", "tapnpay_deposit", "quote_card", "quote_total", "quote_upfront",
    "quote_balance", "quote_discount", "quote_cod_fee", "quote_cod_total", "quote_lines", "mx_standard_self", "mx_standard_full",
    "mx_premium_self", "mx_premium_full", "route_self", "route_full", "dummy_chip", "intl_shipping", "redo_fee"})
# Founder figures (25 Nov 2026): a dummy chip on a self-transfer card; the international shipping estimate (F14).
DUMMY_CHIP_PAISE = 30_000
INTL_SHIPPING_PAISE = (300_000, 500_000)
REDO_FEE_PAISE = 50_000  # our team transfers onto a new bank card after a failed self-transfer
LINK_SLOTS = {"website": "https://carboncraft.in", "order_guide": "https://www.youtube.com/watch?v=742ZIBOSYqs", "transfer_guide": "https://media.carboncraft.in/videos/self-transfer-v1.mp4",
              "design_catalogue": "https://carboncraft.in/designs", "amex_catalogue": "https://metalexpress.in",
              "youtube_channel": "https://www.youtube.com/@CarbonCraft-in"}
LINK_SLOTS.update({key + '_link': 'https://metalexpress.in/?design=' + variant for key, variant in (
    ('mx_gold', 'amex-gold'), ('mx_silver', 'amex-platinum'), ('mx_centurion', 'black-centurion'),
    ('mx_satellite', 'amex-satellite'), ('mx_forest', 'black-centurion-forest'))})
CONTACT_SLOTS = {'support_phone': '+91 8999010753'}
DYNAMIC_LINK_SLOTS = frozenset({'order_details'})
# Filled by the backend from the enabled UPI receiving profile (qr_moment_v2); the model never types the name.
DYNAMIC_TEXT_SLOTS = frozenset({'payee_name'})


def normalize_trusted_links(text: str) -> str:
    """Accept exact approved public destinations, never just a safe prefix.

    A whole domain is not trusted: arbitrary paths and payment/form URLs still
    require the appropriate scoped executor.
    """
    def destination(value):
        url = urlsplit(value if '://' in value else 'https://' + value)
        host = (url.hostname or '').lower()
        if url.scheme not in {'https', 'http'} or url.username or url.password or url.port or url.fragment:
            return None
        if host in {'www.carboncraft.in', 'www.metalexpress.in'}:
            host = host[4:]
        return host, url.path or '/', url.query

    approved = {destination(url): key for key, url in LINK_SLOTS.items()}
    tokens = re.compile(_URL.pattern + r'[^\s<>"{}]*', re.IGNORECASE)
    def replace(match):
        token = match.group().rstrip('.,!?;:)*]')
        try:
            key = approved.get(destination(token))
        except ValueError:
            key = None
        return '{{' + key + '}}' + match.group()[len(token):] if key else match.group()
    return tokens.sub(replace, text)


def redact_sensitive_text(text: str) -> str:
    """Best-effort text minimization; not a complete personal-data classifier.

    The caller must still exclude secure engraving fields. Image inputs require
    a conversation-scoped media boundary; this function only minimizes text.
    This intentionally errs toward removing labelled credential-like strings.
    """
    text = _ZERO_WIDTH.sub("", text)
    text = _CARD_NUMBER.sub("[REDACTED_CARD_NUMBER]", text)
    def secret(match):
        # India's six-digit postal PIN is an ordinary delivery fact. Require
        # explicit postal context; a bare/card PIN, CVV or OTP stays protected.
        postal = re.fullmatch(r'pin(?:\s+(?:code|number))?\s*[:=\-]?\s*[1-9][0-9]{5}', match.group(), re.I)
        prefix = text[max(0, match.start()-24):match.start()]
        if postal and re.search(r'\b(?:delivery|shipping|postal|courier)\s+(?:address\s+)?$', prefix, re.I):
            return match.group()
        return '[REDACTED_SECRET]'
    return _LABELLED_SECRET.sub(secret, text)


def _validate_no_secrets(text: str) -> str:
    if redact_sensitive_text(text) != _ZERO_WIDTH.sub("", text):
        raise ValueError("Sensitive card or credential data is not permitted")
    if _ZERO_WIDTH.search(text):
        raise ValueError("Invisible formatting controls are not permitted")
    return text


def validate_reply_text(text: str) -> str:
    """Reject unsafe literal output; semantic promises also require gateway review."""
    _validate_no_secrets(text)
    # Tone is coached in the model policy, not an execution failure. A harmless
    # form of address (or a quote of the customer's words) cannot abort a task.
    text = normalize_trusted_links(text)
    if _URL.search(text):
        raise PydanticCustomError("unapproved_reply_link", "Use an approved public link or scoped placeholder")
    if _MONEY.search(text):
        raise PydanticCustomError("unbound_reply_amount", "Use an approved price or calculated quote placeholder")
    slots = _SLOT.findall(text)
    if any(slot not in PRICE_SLOTS and slot not in LINK_SLOTS and slot not in DYNAMIC_LINK_SLOTS and slot not in CONTACT_SLOTS
           and slot not in DYNAMIC_TEXT_SLOTS for slot in slots):
        raise ValueError("Unknown trusted reply value")
    remaining = _SLOT.sub("", text)
    if "{{" in remaining or "}}" in remaining:
        raise ValueError("Malformed trusted reply value")
    return text


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


MAX_CARDS = 3  # cards in one quoted order; more is a bulk order the team prices


def _check_card(tier, service, custom, mx_variant):
    if mx_variant and (tier != 'classic' or custom):
        raise ValueError('AMEX prices cover the selected AMEX non-NFC design only')
    if tier == "tapnpay" and service != "full":
        raise ValueError("TapNpay requires full service")


class ExtraCard(_StrictModel):
    """One more card in the same order. Priced exactly like a single card of its type; no amount or quantity."""

    tier: Literal["classic", "tapnpay"]
    service: Literal["self", "full"]
    custom: bool
    mx_variant: MXVariant | None = None

    @staticmethod
    def _schema(schema):
        schema['required'] = list(schema['properties'])
        schema['properties']['mx_variant'].pop('default', None)

    model_config = ConfigDict(json_schema_extra=_schema)

    @model_validator(mode="after")
    def supported_combination(self) -> "ExtraCard":
        _check_card(self.tier, self.service, self.custom, self.mx_variant)
        return self


class QuoteSpec(_StrictModel):
    """All fields required; no quantity, currency, or arbitrary amount override.

    The top-level card fields describe the first card. extra_cards lists the second and third card of the same
    order (at most MAX_CARDS in all). Pickup, discount and payment_plan belong to the whole order.
    """

    tier: Literal["classic", "tapnpay"]
    service: Literal["self", "full"]
    custom: bool
    pickup: bool
    discount: int = Field(ge=0, le=500, description="Card-only concession in whole INR, once per order")
    payment_plan: Literal["advance", "cod", "full"]
    # Historical quotes omit this key. New model schemas always require it.
    mx_variant: MXVariant | None = None
    # Historical quotes omit this key (one card). A single-card spec never serialises it, so stored quotes
    # and their comparisons stay exactly what they were.
    extra_cards: list[ExtraCard] = Field(default_factory=list, max_length=MAX_CARDS - 1,
        description="The 2nd and 3rd card of the same order, empty for one card. Each is priced like a single card of its type")

    @staticmethod
    def _schema(schema):
        schema['required'] = list(schema['properties'])
        schema['properties']['mx_variant'].pop('default', None)
        schema['properties']['extra_cards'].pop('default', None)

    model_config = ConfigDict(json_schema_extra=_schema)

    @model_serializer(mode='wrap')
    def _omit_empty_extra_cards(self, handler):
        data = handler(self)
        if not data.get('extra_cards'):
            data.pop('extra_cards', None)
        return data

    @model_validator(mode="after")
    def supported_combination(self) -> "QuoteSpec":
        _check_card(self.tier, self.service, self.custom, self.mx_variant)
        cards = spec_cards(self)
        if any(card[0] == 'tapnpay' for card in cards) and self.discount:
            raise ValueError("TapNpay concessions require a human offer review")
        if self.pickup and all(card[1] != 'full' for card in cards):
            raise ValueError("Original-card pickup requires full service")
        return self


def spec_cards(spec):
    """[(tier, service, custom, mx_variant)] for every card of the quote, first card first."""
    return [(spec.tier, spec.service, spec.custom, spec.mx_variant),
            *((c.tier, c.service, c.custom, c.mx_variant) for c in spec.extra_cards)]


def has_tapnpay(spec) -> bool:
    return any(card[0] == 'tapnpay' for card in spec_cards(spec))


def tap_tier(spec) -> str:
    """The tier that decides the tap-limit line: classic if any card is Classic (it cannot tap), else tapnpay."""
    return 'classic' if any(card[0] == 'classic' for card in spec_cards(spec)) else 'tapnpay'


def card_money(tier, service, custom, mx_variant):
    """(base, custom surcharge, normal advance) in paise for ONE card, as a single-card quote would price it."""
    base = 699900 if tier == "tapnpay" else (299900 if service == "self" else 349900)
    if mx_variant:
        base = MX_PRODUCTS[mx_variant][1] + (50000 if service == 'full' else 0)
    return base, (100000 if custom else 0), (200000 if tier == "tapnpay" else 100000)


def same_quote_spec(raw, spec):
    """Compare persisted quotes across schema additions without changing terms."""
    try:
        return QuoteSpec.model_validate(raw) == spec
    except ValueError:
        return False


def _short_name(tier, service, custom, mx_variant):
    if mx_variant:
        return MX_PRODUCTS[mx_variant][0]
    return ('Custom TapNpay metal card' if custom else 'TapNpay metal card') if tier == 'tapnpay' else (
        'Customised design' if custom else 'Our design')


def product_name(spec):
    if spec.extra_cards:
        names = [_short_name(*card) for card in spec_cards(spec)]
        return f"{len(names)} cards: " + ' + '.join(names)
    if spec.mx_variant:
        return MX_PRODUCTS[spec.mx_variant][0]
    return ('Custom TapNpay metal card' if spec.custom else 'TapNpay metal card') if spec.tier == 'tapnpay' else 'Metal card'


def order_card_design(spec):
    """The design name a production order carries. A multi-card order names every card, so staff see it at a glance."""
    if spec.extra_cards or spec.mx_variant:
        return product_name(spec)
    return 'Your customised metal card' if spec.custom else 'Metal card'


def card_label(tier, service, custom, mx_variant):
    """How the customer is told which card a line is, matching the payment summary."""
    if mx_variant:
        return MX_PRODUCTS[mx_variant][0]
    if tier == 'tapnpay':
        return 'Your customised TapNpay design' if custom else 'TapNpay with our design'
    return 'Your customised design' if custom else 'Our design with your details'


def quote_card_lines(spec) -> list[str]:
    """One server-priced line per card: what it is, its service and what that card costs on its own.

    Each is the price a single card of that type would have (discount, pickup and COD belong to the whole order)."""
    cards = spec_cards(spec)
    lines = []
    for number, card in enumerate(cards, 1):
        base, surcharge, _ = card_money(*card)
        service = 'self-transfer' if card[1] == 'self' else 'full service'
        lines.append(f"{f'{number}. ' if len(cards) > 1 else ''}{card_label(*card)}, {service}: {_inr(base + surcharge)}")
    return lines


TaskKind = Literal[
    "design_review", "callback", "payment_review", "pickup", "urgent_delivery",
    "damage_loss", "order_simulation", "compatibility_review", "other",
]


class TaskProposal(_StrictModel):
    kind: TaskKind
    title: str = Field(min_length=1, max_length=120)
    summary: str = Field(min_length=1, max_length=1200)

    @field_validator("title", "summary")
    @classmethod
    def safe_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Task text cannot be blank")
        return redact_sensitive_text(value)


def strip_render(schema):
    """The model schema without `render`, exactly as it was before the preview studio, for every design request shape."""
    for name in ('DesignRequest', 'PrivateDesignRequest'):
        item = (schema.get('$defs') or {}).get(name)
        if item:
            item['properties'].pop('render', None)
            item['required'] = [key for key in item.get('required', []) if key != 'render']
    return schema


class DesignRequest(_StrictModel):
    brief: str = Field(min_length=8, max_length=4000)
    finish_id: Literal["CC-BLANK-01", "CC-BLANK-02", "CC-BLANK-03", "CC-BLANK-04"]
    reference_message_ids: list[str] = Field(default_factory=list, max_length=3)
    mockup_layout: Literal['front_back', 'front_only'] = 'front_back'
    # real_photo_* puts the customer's own photo on the card unchanged; generated draws a new design.
    render: Literal['generated', 'real_photo_laser', 'real_photo_colour'] = 'generated'

    @staticmethod
    def _schema(schema):
        schema['required'] = list(schema['properties'])
        for value in schema['properties'].values():
            value.pop('default', None)

    model_config = ConfigDict(json_schema_extra=_schema)

    @field_validator('reference_message_ids', mode='before')
    @classmethod
    def reference_ids(cls, value):
        from uuid import UUID
        if not isinstance(value, list) or len({str(x) for x in value}) != len(value):
            raise ValueError('Choose distinct reference message IDs')
        for item in value:
            UUID(str(item))
        return value

    @field_validator("brief")
    @classmethod
    def safe_brief(cls, value):
        _validate_no_secrets(value)
        # Website lettering is ordinary artwork content. References are loaded
        # only through scoped asset IDs; the image runner disables external fetch.
        return value


class LeadAssessment(_StrictModel):
    heat: Literal["hot", "warm", "cold", "unknown"]
    intent: Literal["buying", "browsing", "support", "not_interested", "other"]
    goal: str = Field(max_length=200)
    reason: str = Field(max_length=400)
    next_action: str = Field(max_length=240)

    @field_validator("goal", "reason", "next_action")
    @classmethod
    def safe_text(cls, value):
        return redact_sensitive_text(value)


class OrderChange(_StrictModel):
    order_number: str = Field(pattern=r"^CC-[0-9]{4}-[0-9]{4,8}$")
    service: Literal["full_service"] = Field(json_schema_extra={"type": "string"})


class TurnCompletion(_StrictModel):
    """A semantic decision covering the entire unhandled customer burst."""

    reason: Literal['acknowledgement', 'customer_will_return', 'declined']
    message_ids: list[str] = Field(min_length=1, max_length=30,
        description='Every message ID from turn_completion_context.messages, without omissions')


Stage = Literal['open', 'fit', 'see', 'number', 'confidence', 'close', 'bridge', 'support']
STAGES = get_args(Stage)


class Thinking(_StrictModel):
    """Private reasoning record for the owner brain. Stored for audit, never sent."""

    person: str = Field(max_length=400)
    stage: Stage
    blocker: str = Field(max_length=300)
    options: list[Annotated[str, Field(max_length=200)]] = Field(max_length=3)
    decision: str = Field(max_length=400)
    if_no: str = Field(max_length=240)
    # Older in-flight workers may omit it; the model schema still requires it.
    lessons_applied: list[Annotated[str, Field(pattern=r'^[0-9a-z_]{1,40}$')]] = Field(default_factory=list, max_length=3)

    @staticmethod
    def _schema(schema):
        schema['required'] = list(schema['properties'])
        schema['properties']['lessons_applied'].pop('default', None)

    model_config = ConfigDict(json_schema_extra=_schema)

    @field_validator('lessons_applied', mode='before')
    @classmethod
    def tidy_lessons(cls, value):
        # A mis-cited id must never cost the customer a reply: keep what is well formed, at most three.
        ids = [re.sub(r'[\[\]\s]', '', item) for item in value if isinstance(item, str)] if isinstance(value, list) else []
        return list(dict.fromkeys(i for i in ids if re.fullmatch(r'[0-9a-z_]{1,40}', i)))[:3]

    @field_validator('person', 'blocker', 'decision', 'if_no')
    @classmethod
    def safe_text(cls, value):
        return redact_sensitive_text(value)

    @field_validator('options')
    @classmethod
    def safe_options(cls, values):
        return [redact_sensitive_text(item) for item in values]


class PaymentDecision(_StrictModel):
    kind: Literal['explicit_request', 'accept_offer', 'direct_close']
    quote_run_id: str = Field(pattern=r'^[0-9a-f-]{36}$')
    message_ids: list[str] = Field(min_length=1, max_length=30,
        description='Every ID in checkout_context.customer_messages (direct_close: direct_close_context.message_ids); never omit a changed term or question')

    payment_question_message_id: str | None = Field(default=None, pattern=r'^[0-9a-f-]{36}$',
        description='For accept_offer, the actual seller payment-send question accepted by the customer, including a staff-sent question in review_messages. Null for explicit_request.')

    @staticmethod
    def _schema(schema):
        schema['required'] = list(schema['properties'])
        schema['properties']['payment_question_message_id'].pop('default', None)

    model_config = ConfigDict(json_schema_extra=_schema)


class PilotProposal(_StrictModel):
    """Only proposals: no executable tools or free-form actions are accepted."""

    reply: str = Field(min_length=0, max_length=1600, description="Empty only with turn_completion when the whole customer burst needs no reply or action")
    memory_summary: str = Field(max_length=2400)
    quote: QuoteSpec | None
    design_ids: list[str] = Field(max_length=3)
    design_request: DesignRequest | None
    lead: LeadAssessment | None
    resource_ids: list[ApprovedResource] = Field(max_length=3)
    button_ids: list[Literal["pricing", "designs", "services", "order_guide", "self_transfer", "human", "advance", "cod"]] = Field(max_length=3)
    tasks: list[TaskProposal] = Field(max_length=3)
    request_human: bool
    payment_offer: bool
    shipping_address: ShippingAddress | None
    order_change: OrderChange | None = None
    turn_completion: TurnCompletion | None = None
    payment_decision: PaymentDecision | None = None
    payment_method: Literal['direct_upi_qr', 'hosted_link', 'native'] | None = None
    # No longer read: the TapNpay chip check moved after the advance (founder, 24 Nov 2026). Kept nullable so the
    # schema and in-flight runs stay valid; the owner policy asks for null. Not part of `thinking`.
    chip_cleared: bool | None = None
    thinking: Thinking | None = None

    @classmethod
    def model_json_schema(cls, **kwargs):
        # Older in-flight workers may omit the new nullable action. New model
        # schemas still require every key and forbid extra keys.
        schema = super().model_json_schema(**kwargs)
        schema['required'] = list(schema['properties'])
        schema['properties']['order_change'].pop('default', None)
        schema['properties']['turn_completion'].pop('default', None)
        schema['properties']['payment_decision'].pop('default', None)
        schema['properties']['payment_method'].pop('default', None)
        schema['properties']['chip_cleared'].pop('default', None)
        schema['properties']['thinking'].pop('default', None)
        return schema

    @field_validator('thinking', mode='wrap')
    @classmethod
    def thinking_never_costs_a_reply(cls, value, handler):
        # The private record is for audit only. A too long or malformed one is dropped, never a reason to lose the
        # customer's reply; complete() notes the drop on the run so the weekly review can count it.
        try:
            return handler(value)
        except ValidationError:
            return None

    @field_validator("shipping_address")
    @classmethod
    def safe_address(cls, value):
        if value:
            for text in value.model_dump().values():
                if text is not None:
                    _validate_no_secrets(text)
        return value

    @field_validator("reply")
    @classmethod
    def safe_reply(cls, value: str) -> str:
        if value == "":
            return value
        if not value.strip():
            raise ValueError("Reply cannot contain only whitespace")
        return validate_reply_text(value)

    @field_validator("memory_summary")
    @classmethod
    def safe_memory(cls, value: str) -> str:
        return redact_sensitive_text(value)

    @field_validator("design_ids")
    @classmethod
    def bounded_design_ids(cls, values: list[str]) -> list[str]:
        # Actual catalogue membership must be checked against scoped retrieval.
        if len(values) != len(set(values)):
            raise ValueError("Design identifiers must be unique")
        if any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_\-]{0,127}", item) for item in values):
            raise ValueError("Invalid design identifier")
        return values


class OwnerPilotProposal(PilotProposal):
    """The owner brain's proposal: the same contract plus chapter links into the founder's order guide."""

    resource_ids: list[Literal[(*get_args(ApprovedResource), *CHAPTER_RESOURCES)]] = Field(max_length=3)


@dataclass(frozen=True)
class QuoteBreakdown:
    spec: QuoteSpec
    currency: str
    quantity: int
    base_price_paise: int
    custom_surcharge_paise: int
    discount_paise: int
    card_total_paise: int
    pickup_fee_paise: int
    deposit_paise: int
    cod_surcharge_paise: int
    total_paise: int
    pay_now_paise: int
    balance_paise: int
    policy_version: str = POLICY_VERSION


def compute_quote(spec: QuoteSpec) -> QuoteBreakdown:
    """Calculate an India order of one to MAX_CARDS cards in integer paise, never model arithmetic.

    Every card costs what a single card of its type costs and carries its own normal advance. The order adds
    the discount at most once, the pickup once, and COD on the order's remaining balance.
    COD rounding matches storefront codBalance: nearest *whole rupee*, half-up.
    Pickup is paid upfront and never discounted or subjected to COD surcharge.
    """
    # Revalidate: callers may have mutated a model or used model_construct().
    spec = QuoteSpec.model_validate(spec.model_dump())
    money = [card_money(*card) for card in spec_cards(spec)]
    base = sum(m[0] for m in money)
    custom = sum(m[1] for m in money)
    deposit = sum(m[2] for m in money)
    discount = spec.discount * 100
    card = base + custom - discount
    pickup = 40000 if spec.pickup else 0
    surcharge = 0
    if spec.payment_plan == "full":
        pay_now, balance = card + pickup, 0
    else:
        balance = card - deposit
        if spec.payment_plan == "cod":
            rounded_rupees = (Decimal(balance) * Decimal("1.20") / 100).quantize(
                Decimal("1"), rounding=ROUND_HALF_UP
            )
            cod_balance = int(rounded_rupees) * 100
            surcharge = cod_balance - balance
            balance = cod_balance
        pay_now = deposit + pickup
    return QuoteBreakdown(
        spec=spec, currency="INR", quantity=len(money), base_price_paise=base,
        custom_surcharge_paise=custom, discount_paise=discount,
        card_total_paise=card, pickup_fee_paise=pickup, deposit_paise=deposit,
        cod_surcharge_paise=surcharge, total_paise=pay_now + balance,
        pay_now_paise=pay_now, balance_paise=balance,
    )


def _inr(paise: int) -> str:
    rupees, remainder = divmod(paise, 100)
    return f"₹{rupees:,}" + (f".{remainder:02d}" if remainder else "")


def render_reply(reply: str, quote: QuoteBreakdown | None, *, order_details_url: str | None = None,
                 payee_name: str | None = None) -> str:
    """Resolve approved prices/links inline, without requiring checkout choices.

    Static values come from the same calculator as checkout-style quotes. A
    quote-specific slot always requires a validated QuoteSpec; no model arithmetic.
    """
    reply = validate_reply_text(reply)
    # Founder copy requirements apply even if the model reuses old wording.
    reply = reply.replace("—", ". ")
    reply = re.sub(r"\b(?:MX|AMEX)\b", "AMEX", reply, flags=re.I)
    reply = re.sub(r"\bClassic\b(?!\s+metal\s+card)", "Classic metal card", reply, flags=re.I)
    values = {**LINK_SLOTS, **CONTACT_SLOTS}
    if order_details_url:
        values['order_details'] = order_details_url
    if payee_name:
        values['payee_name'] = payee_name
    for key, tier, service, custom in (
        ("classic_self", "classic", "self", False), ("classic_full", "classic", "full", False),
        ("custom_self", "classic", "self", True), ("custom_full", "classic", "full", True),
        ("tapnpay", "tapnpay", "full", False), ("custom_tapnpay", "tapnpay", "full", True),
    ):
        q = compute_quote(QuoteSpec(tier=tier, service=service, custom=custom, pickup=False, discount=0, payment_plan="advance"))
        values[key] = _inr(q.card_total_paise)
        if key == "classic_full":
            values["classic_deposit"] = _inr(q.deposit_paise)
        if key == "tapnpay":
            values["tapnpay_deposit"] = _inr(q.deposit_paise)
    pickup = compute_quote(QuoteSpec(tier="classic", service="full", custom=False, pickup=True, discount=0, payment_plan="advance"))
    values["pickup_fee"] = _inr(pickup.pickup_fee_paise)
    values["dummy_chip"] = _inr(DUMMY_CHIP_PAISE)
    values["intl_shipping"] = "–".join(_inr(p) for p in INTL_SHIPPING_PAISE)
    values["redo_fee"] = _inr(REDO_FEE_PAISE)
    for group, variant in (('standard', 'amex-gold'), ('premium', 'black-centurion')):
        for service in ('self', 'full'):
            mx = compute_quote(QuoteSpec(tier='classic', service=service, custom=False, pickup=False,
                discount=0, payment_plan='advance', mx_variant=variant))
            values[f'mx_{group}_{service}'] = _inr(mx.card_total_paise)
    if quote:
        if quote != compute_quote(quote.spec):
            raise ValueError("Invalid quote breakdown")
        for slot, field in {"quote_card": "card_total_paise", "quote_total": "total_paise",
            "quote_upfront": "pay_now_paise", "quote_balance": "balance_paise",
            "quote_discount": "discount_paise"}.items():
            values[slot] = _inr(getattr(quote, field))
        # The same card on COD, so prepaid and COD can be shown side by side while the stored quote stays advance.
        # The COD charge is read from the COD quote too: an advance quote carries none of its own.
        cod = compute_quote(QuoteSpec.model_validate({**quote.spec.model_dump(), "payment_plan": "cod"}))
        values["quote_cod_total"] = _inr(cod.total_paise)
        values["quote_cod_fee"] = _inr(cod.cod_surcharge_paise)
        # One priced line per card (a single card gets one plain line); the server writes every figure.
        values["quote_lines"] = "\n".join(quote_card_lines(quote.spec))
        # Both chip routes for the same single non-TapNpay card, so "who moves the chip" is priced up front.
        # Card price only (discount kept, pickup excluded: {{pickup_fee}} is quoted separately).
        if not quote.spec.extra_cards and quote.spec.tier == 'classic':
            for route in ('self', 'full'):
                values['route_' + route] = _inr(compute_quote(QuoteSpec.model_validate(
                    {**quote.spec.model_dump(), 'service': route, 'pickup': False})).card_total_paise)
    def replace(match):
        if match[1] not in values:
            raise ValueError("A calculated quote is required for this price")
        return values[match[1]]
    # Models occasionally add a currency prefix around an already formatted
    # trusted price slot. Keep the calculated amount while avoiding ₹₹500.
    price_names = "|".join(sorted(PRICE_SLOTS))
    reply = re.sub(r"(?:₹|\bINR|\bRs\.?)\s*(\{\{(?:" + price_names + r")\}\})", r"\1", reply, flags=re.I)
    rendered = _SLOT.sub(replace, reply)
    # WhatsApp uses single-star emphasis; Markdown double stars show poorly.
    rendered = re.sub(r"\*\*([^*\n]+)\*\*", r"*\1*", rendered)
    return rendered


def format_quote(quote: QuoteBreakdown) -> str:
    """Trusted customer-visible simulated quote; never a payment confirmation."""
    # Do not accept a caller-supplied modified amount breakdown.
    if quote != compute_quote(quote.spec):
        raise ValueError("Quote breakdown does not match its validated specification")
    spec = quote.spec
    if spec.extra_cards:
        lines = [f"TEST QUOTE · {quote.quantity} cards in one order"]
        lines.extend(quote_card_lines(spec))
        lines.append(f"Cards: {_inr(quote.base_price_paise + quote.custom_surcharge_paise)}")
        if quote.discount_paise:
            lines.append(f"Card discount (once per order): −{_inr(quote.discount_paise)}")
        if quote.pickup_fee_paise:
            lines.append(f"Optional doorstep pickup (once per order): +{_inr(quote.pickup_fee_paise)}")
        elif any(card[1] == 'full' for card in spec_cards(spec)):
            lines.append("You arrange sending your original card(s) to us; that courier's fee is separate.")
    else:
        product = MX_PRODUCTS[spec.mx_variant][0] if spec.mx_variant else (('Custom TapNpay' if spec.custom else 'TapNpay') if spec.tier == 'tapnpay' else 'Classic')
        service = "self-transfer" if spec.service == "self" else "full service"
        lines = [f"TEST QUOTE · 1 {product} card · {service}"]
        lines.append(f"Card: {_inr(quote.base_price_paise)}")
        if quote.custom_surcharge_paise:
            lines.append(f"Custom design: +{_inr(quote.custom_surcharge_paise)} (feasibility review required)")
        if quote.discount_paise:
            lines.append(f"Card discount: −{_inr(quote.discount_paise)}")
        if quote.pickup_fee_paise:
            lines.append(f"Optional doorstep pickup: +{_inr(quote.pickup_fee_paise)}")
        elif spec.service == "full":
            lines.append("You arrange sending your original card to us; that courier's fee is separate.")
    lines.append("Finished-card return shipping: free")
    if quote.cod_surcharge_paise:
        lines.append(f"COD surcharge (20% on remaining card balance, rounded): +{_inr(quote.cod_surcharge_paise)}")
    lines.append(f"Total: {_inr(quote.total_paise)}")
    if spec.payment_plan == "full":
        lines.append(f"Full payment: {_inr(quote.pay_now_paise)}")
    else:
        lines.append(f"Upfront: {_inr(quote.pay_now_paise)}")
        timing = "on delivery" if spec.payment_plan == "cod" else "before dispatch"
        lines.append(f"Remaining {timing}: {_inr(quote.balance_paise)}")
    lines.append("Simulation only — no payment request, order, or pickup has been created.")
    return "\n".join(lines)
