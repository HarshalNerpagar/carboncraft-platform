"""Neutral card model (ARCHITECTURE.md §1.5). Pure: Telegram, the board and WhatsApp fallback each render a Card.

Stage-2 `flows` owns the real per-stage builders and `telegram/render.py`. `example_order_card` below shows the
intended shape only (line 1 title, 3–6 lines, ≤ 2 buttons per row, primary first) and is used by tests.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional, Sequence
from uuid import UUID

from app.services.ops import stages
from app.services.ops.stages import OrderFacts, StageState, Transition


@dataclass(frozen=True)
class Line:
    text: str                        # plain text; renderers escape it
    icon: str = ""                   # leading emoji
    kind: str = "text"               # text | what | money | customer | blocker | meta
    bold: bool = False
    link: Optional[str] = None       # e.g. tel:+91…, https://…


@dataclass(frozen=True)
class Button:
    label: str
    kind: str                        # transition | action | nav | url | web_app
    arg: str = ""                    # transition name | "<action_id>:<choice>" | "<nav kind>:<arg>" | url
    style: Optional[str] = None      # success | danger | primary
    order_number: Optional[str] = None
    version: Optional[int] = None

    def callback_data(self) -> Optional[str]:
        """Telegram callback_data for callback buttons (None for url/web_app)."""
        from app.services.ops.telegram import callbacks
        if self.kind == "transition":
            return callbacks.encode_transition(self.order_number or "", self.arg, self.version or 0)
        if self.kind == "action":
            aid, choice = self.arg.split(":", 1)
            return callbacks.encode_action(aid, choice)
        if self.kind == "nav":
            k, _, a = self.arg.partition(":")
            return callbacks.encode_nav(k, a)
        return None


@dataclass(frozen=True)
class Card:
    title: str                                   # e.g. "CC-2611-0042"
    stage: Optional[str] = None
    badge: str = ""                              # e.g. "2d", "due today"
    lines: tuple[Line, ...] = ()
    buttons: tuple[tuple[Button, ...], ...] = () # rows, ≤ 2 per row
    order_id: Optional[UUID] = None
    version: Optional[int] = None
    mention_staff_keys: tuple[str, ...] = ()     # whose action it is (@mention only them)

    @property
    def stage_word(self) -> str:
        return stages.STAGE_LABELS.get(self.stage or "", ("", (self.stage or "").upper()))[1]

    def flat_buttons(self) -> list[Button]:
        return [b for row in self.buttons for b in row]


def rows(buttons: Sequence[Button], per_row: int = 2) -> tuple[tuple[Button, ...], ...]:
    """Primary first, at most `per_row` per row."""
    return tuple(tuple(buttons[i:i + per_row]) for i in range(0, len(buttons), per_row))


def money(amount: Decimal, currency: str = "INR") -> str:
    sym = "₹" if currency == "INR" else currency + " "
    return f"{sym}{amount:,.0f}"


def transition_button(t: Transition, facts: OrderFacts, state: StageState) -> Button:
    return Button(label=t.label, kind="transition", arg=t.name, style=t.style, order_number=facts.order_number,
                  version=state.version)


def example_order_card(facts: OrderFacts, state: StageState, *, max_buttons: int = 4) -> Card:
    """Illustrative builder: neutral card for one order at its current stage (group view, no role filter)."""
    emoji, word = stages.STAGE_LABELS.get(state.stage, ("", state.stage.upper()))
    service = "FULL SERVICE" if facts.full_service else "DIY"
    lines = [Line(" · ".join(x for x in (facts.card_design or facts.card_type or "Card", service) if x), "🪪", "what")]
    paid = money(facts.total_paid, facts.currency) + " / " + money(facts.amount, facts.currency)
    bal = f" · balance {money(facts.balance, facts.currency)}" if facts.balance > 0 else " · paid in full"
    lines.append(Line(paid + bal + (" · COD" if facts.is_cod else ""), "💰", "money"))
    if facts.customer_name or facts.phone:
        lines.append(Line(" · ".join(x for x in (facts.customer_name, facts.phone) if x), "👤", "customer",
                          link=("tel:" + facts.phone) if facts.phone else None))
    if state.hold_reason:
        lines.append(Line(state.hold_reason, "⚠️", "blocker", bold=True))
    buttons = [transition_button(t, facts, state)
               for t in stages.available_transitions(state, facts) if t.style != "danger"][:max_buttons]
    return Card(title=facts.order_number or "", stage=state.stage, badge=f"{emoji} {word}",
                lines=tuple(lines), buttons=rows(buttons), order_id=facts.order_id, version=state.version,
                mention_staff_keys=())
