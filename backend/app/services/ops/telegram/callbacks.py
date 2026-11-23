"""callback_data protocol (ARCHITECTURE.md §5), ≤ 64 bytes, versioned prefixes.

    t1:<order_number>:<transition>:<version>   stage transition on an order card
    a1:<action_id>:<choice>                    proposal decision (yes | no | alt)
    n1:<kind>:<arg>                            navigation (details, card, timeline, assign, snooze, undo, ...)

encode_* raise ValueError if the result would exceed 64 bytes or a field contains ':' where it must not.
decode() returns None for anything it does not recognise (old buttons, other bots); never raises.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional, Union

MAX_BYTES = 64
_FIELD = re.compile(r"^[A-Za-z0-9_\-.#]+$")


def _check(data: str) -> str:
    n = len(data.encode("utf-8"))
    if n > MAX_BYTES:
        raise ValueError(f"callback_data is {n} bytes (max {MAX_BYTES}): {data[:20]}…")
    return data


def _field(name: str, value: object) -> str:
    s = str(value)
    if not s or not _FIELD.match(s):
        raise ValueError(f"callback field {name} must match {_FIELD.pattern}: {s!r}")
    return s


@dataclass(frozen=True)
class TransitionCb:
    order_number: str
    transition: str
    version: int


@dataclass(frozen=True)
class ActionCb:
    action_id: str
    choice: str


@dataclass(frozen=True)
class NavCb:
    kind: str
    arg: str


Callback = Union[TransitionCb, ActionCb, NavCb]


def encode_transition(order_number: str, transition: str, version: int) -> str:
    return _check(f"t1:{_field('order_number', order_number)}:{_field('transition', transition)}:{int(version)}")


def encode_action(action_id: str, choice: str) -> str:
    if choice not in ("yes", "no", "alt"):
        raise ValueError(f"choice must be yes|no|alt, got {choice!r}")
    return _check(f"a1:{_field('action_id', action_id)}:{choice}")


def encode_nav(kind: str, arg: object = "") -> str:
    """arg may contain ':' (kept verbatim); kind may not."""
    return _check(f"n1:{_field('kind', kind)}:{arg}")


def encode(cb: Callback) -> str:
    if isinstance(cb, TransitionCb):
        return encode_transition(cb.order_number, cb.transition, cb.version)
    if isinstance(cb, ActionCb):
        return encode_action(cb.action_id, cb.choice)
    return encode_nav(cb.kind, cb.arg)


def decode(data: Optional[str]) -> Optional[Callback]:
    if not data or len(data.encode("utf-8")) > MAX_BYTES:
        return None
    try:
        if data.startswith("t1:"):
            parts = data.split(":")
            if len(parts) != 4 or not parts[1] or not parts[2]:
                return None
            return TransitionCb(parts[1], parts[2], int(parts[3]))
        if data.startswith("a1:"):
            parts = data.split(":")
            if len(parts) != 3 or parts[2] not in ("yes", "no", "alt") or not parts[1]:
                return None
            return ActionCb(parts[1], parts[2])
        if data.startswith("n1:"):
            _, kind, arg = data.split(":", 2)
            return NavCb(kind, arg) if kind else None
    except ValueError:
        return None
    return None
