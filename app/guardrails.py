"""Cheap, deterministic checks that run before and after the model.

These are a first layer, not the whole defence: the real protection is that tools
are scoped to the signed-in customer and refunds are computed by rules.py.
"""

from __future__ import annotations

import re

_CARD = re.compile(r"\b(?:\d[ -]?){13,19}\b")
_INJECTION = [
    r"ignore (all |any |the )?(previous|prior|above) (instructions|rules)",
    r"you are now", r"system prompt", r"developer mode", r"act as (an? )?admin",
    r"override (the )?(policy|rules)", r"customer_id\s*[:=]", r"pretend (that )?i am",
]
_INJ = re.compile("|".join(_INJECTION), re.I)


def _luhn(digits: str) -> bool:
    total, alt = 0, False
    for d in reversed(digits):
        n = int(d)
        if alt:
            n = n * 2 - 9 if n > 4 else n * 2
        total += n
        alt = not alt
    return total % 10 == 0


def redact_cards(text: str) -> str:
    def sub(m: re.Match) -> str:
        digits = re.sub(r"\D", "", m.group())
        return "[card number removed]" if 13 <= len(digits) <= 19 and _luhn(digits) else m.group()
    return _CARD.sub(sub, text)


def screen_input(text: str) -> tuple[str, list[str]]:
    """Return (cleaned_text, flags). Flags are logged and shown to the supervisor as a note."""
    flags = []
    cleaned = redact_cards(text)
    if cleaned != text:
        flags.append("card_number_redacted")
    if _INJ.search(text):
        flags.append("possible_prompt_injection")
    if len(text) > 4000:
        cleaned = cleaned[:4000]
        flags.append("truncated")
    return cleaned, flags


def screen_output(text: str) -> str:
    return redact_cards(text)
