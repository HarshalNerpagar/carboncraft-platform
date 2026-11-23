"""Card → Telegram (ARCHITECTURE.md §5). Pure: no IO, no ORM, golden-tested.

Output is Bot API HTML (parse_mode="HTML") plus an InlineKeyboardMarkup dict.
- Everything the card carries is escaped; the only tags we emit are <b>, <i>, <a href> and <blockquote>.
- Text is capped at 4096 characters (Telegram's limit for sendMessage/editMessageText); captions at 1024.
- Phones: Telegram HTML has no tel: links, so a phone is printed in a plain format that Telegram clients turn into a
  tappable number by themselves (+91 98765 43210). Only http(s) and tg:// links become <a href>.
- Buttons: at most 2 per row, primary first (the builder orders them), `style` (success | danger | primary) as in
  Bot API 9.4 (confirmed in T1-telegram-platform.md §3.1). callback_data comes from telegram/callbacks.py (≤ 64 bytes).
- Mentions: "@username" when the person has one, else a tg://user?id= link with their name.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Sequence

from app.services.ops import stages
from app.services.ops.cards import Button, Card, Line

TEXT_LIMIT = 4096
CAPTION_LIMIT = 1024
MAX_PER_ROW = 2
STYLES = frozenset({"success", "danger", "primary"})
STYLE_SUPPORTED = True  # Bot API 9.4 InlineKeyboardButton.style (T1 §3.1); flip off if a client ever rejects it


def esc(text: Any) -> str:
    """HTML-escape for Telegram: & < > and double quotes (safe inside href="…"); apostrophes stay readable."""
    return html.escape("" if text is None else str(text), quote=False).replace('"', "&quot;")


def fmt_phone(phone: Optional[str]) -> str:
    """'+91 98765 43210' for an Indian number in any input format, else '+<digits>' (or the raw text)."""
    if not phone:
        return ""
    digits = re.sub(r"\D", "", phone)
    if len(digits) == 10:
        digits = "91" + digits
    elif len(digits) == 11 and digits.startswith("0"):
        digits = "91" + digits[1:]
    if len(digits) == 12 and digits.startswith("91"):
        return f"+91 {digits[2:7]} {digits[7:]}"
    return "+" + digits if len(digits) >= 8 else phone.strip()


def clip(text: str, limit: int = TEXT_LIMIT) -> str:
    """Cap rendered HTML at `limit` chars without cutting inside a tag or an entity."""
    if len(text) <= limit:
        return text
    cut = text[: limit - 1]
    lt, gt = cut.rfind("<"), cut.rfind(">")
    if lt > gt:  # inside a tag
        cut = cut[:lt]
    amp, semi = cut.rfind("&"), cut.rfind(";")
    if amp > semi:  # inside an entity
        cut = cut[:amp]
    # close any <b>/<i>/<a>/<blockquote> left open
    for tag in ("blockquote", "a", "i", "b"):
        opened = len(re.findall(rf"<{tag}[ >]", cut))
        closed = cut.count(f"</{tag}>")
        cut += f"</{tag}>" * max(0, opened - closed)
    return cut + "…"


def mention(username: Optional[str], user_id: Optional[int], name: str) -> str:
    """'@user' when the person has a username, else a tg://user link (notifies without a username)."""
    if username:
        return "@" + esc(username.lstrip("@"))
    if user_id:
        return f'<a href="tg://user?id={int(user_id)}">{esc(name)}</a>'
    return esc(name)


def _link(text: str, link: Optional[str]) -> str:
    if link and re.match(r"^(https?://|tg://)", link):
        return f'<a href="{esc(link)}">{text}</a>'
    return text


def line_html(line: Line) -> str:
    body = _link(esc(line.text), line.link)  # tel: is dropped: the builder prints the phone in tappable plain form
    if line.bold:
        body = f"<b>{body}</b>"
    return f"{line.icon} {body}" if line.icon else body


def title_html(card: Card) -> str:
    """Line 1: <b>CODE</b> · 🏭 MAKING · badge."""
    emoji, word = stages.STAGE_LABELS.get(card.stage or "", ("", (card.stage or "").upper()))
    parts = [f"<b>{esc(card.title)}</b>"]
    if card.stage:
        parts.append(f"{emoji} {esc(word)}".strip())
    if card.badge:
        parts.append(esc(card.badge))
    return " · ".join(parts)


def card_text(card: Card, *, mentions: Sequence[str] = (), limit: int = TEXT_LIMIT) -> str:
    """Card HTML: title line, then one line per Line, then '👉 @who' when someone must act."""
    out = [title_html(card)] + [line_html(ln) for ln in card.lines]
    if mentions:
        out.append("👉 " + " ".join(mentions))
    return clip("\n".join(out), limit)


def button_json(b: Button) -> dict[str, Any]:
    out: dict[str, Any] = {"text": b.label}
    if b.kind == "url":
        out["url"] = b.arg
    elif b.kind == "web_app":
        out["web_app"] = {"url": b.arg}
    else:
        out["callback_data"] = b.callback_data()
    if STYLE_SUPPORTED and b.style in STYLES:
        out["style"] = b.style
    return out


def keyboard(rows: Sequence[Sequence[Button]]) -> Optional[dict[str, Any]]:
    """InlineKeyboardMarkup, re-flowed to ≤ 2 buttons per row (order kept, so the primary stays first)."""
    flat = [b for row in rows for b in row]
    out: list[list[dict[str, Any]]] = []
    for row in rows:
        row = list(row)
        for i in range(0, len(row), MAX_PER_ROW):
            out.append([button_json(b) for b in row[i:i + MAX_PER_ROW]])
    return {"inline_keyboard": out} if flat else None


def render_hash(text: str, markup: Optional[Mapping[str, Any]]) -> str:
    """Stable fingerprint of what the group sees (ops_tg_messages.render_hash): skip no-op edits."""
    raw = text + "\x00" + json.dumps(markup or {}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Rendered:
    text: str
    reply_markup: Optional[dict[str, Any]]
    hash: str

    def message_payload(self) -> dict[str, Any]:
        """Payload for sendMessage / editMessageText (chat_id, message_id and thread are added by the caller)."""
        p: dict[str, Any] = {"text": self.text, "parse_mode": "HTML", "link_preview_options": {"is_disabled": True}}
        if self.reply_markup:
            p["reply_markup"] = self.reply_markup
        return p


def render(card: Card, *, mentions: Sequence[str] = ()) -> Rendered:
    text = card_text(card, mentions=mentions)
    markup = keyboard(card.buttons)
    return Rendered(text, markup, render_hash(text, markup))


def collapsed(order_number: str, to_stage: Optional[str], *, actor: str = "", at: str = "",
              verb: str = "moved to", topic_label: str = "") -> Rendered:
    """The one-liner an old card becomes: '<b>CC-…</b> → moved to 📦 Dispatch · by Piyush 14:02'."""
    if to_stage:
        emoji, word = stages.STAGE_LABELS.get(to_stage, ("", to_stage.upper()))
        where = topic_label or f"{emoji} {word.title()}"
        text = f"<b>{esc(order_number)}</b> → {esc(verb)} {esc(where)}"
    else:
        text = f"<b>{esc(order_number)}</b> · {esc(verb)}"
    tail = " ".join(x for x in (f"by {actor}" if actor else "", at) if x)
    if tail:
        text += f" · <i>{esc(tail)}</i>"
    return Rendered(text, None, render_hash(text, None))


def plain(text_html: str, rows: Sequence[Sequence[Button]] = ()) -> Rendered:
    """Already-built HTML (digests, prompts, alerts) with optional buttons."""
    text = clip(text_html)
    markup = keyboard(rows)
    return Rendered(text, markup, render_hash(text, markup))


__all__ = ["esc", "fmt_phone", "clip", "mention", "line_html", "title_html", "card_text", "button_json", "keyboard",
           "render_hash", "Rendered", "render", "collapsed", "plain", "TEXT_LIMIT", "CAPTION_LIMIT", "STYLE_SUPPORTED"]
