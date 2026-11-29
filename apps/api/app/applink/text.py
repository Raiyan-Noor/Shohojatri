"""How many SMS segments a message costs, and in which encoding.

This matters more than it looks: Bangla is outside GSM-7, so a Bangla SMS is UCS-2 and gets
**70 characters per segment, not 160**. Two short Bangla lines are already three segments and
three times the price. The admin composer shows this live (CLAUDE.md §6: test every screen in
Bangla, it runs longer than English).

Pure functions, no I/O.
"""

from typing import Literal

Encoding = Literal["gsm7", "ucs2"]

# GSM 03.38 basic character set: one septet each.
_GSM7_BASIC = set(
    "@£$¥èéùìòÇ\nØø\rÅå"
    "Δ_ΦΓΛΩΠΨΣΘΞÆæßÉ"
    " !\"#¤%&'()*+,-./0123456789:;<=>?"
    "¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§"
    "¿abcdefghijklmnopqrstuvwxyzäöñüà"
)
# Escape-table characters: two septets each, because each is sent as ESC + the character.
_GSM7_EXTENDED = set("^{}\\[~]|€")

# Segment sizes. The smaller figure applies once a message is split, because each part spends
# room on a concatenation header (UDH).
_GSM7_SINGLE, _GSM7_MULTI = 160, 153
_UCS2_SINGLE, _UCS2_MULTI = 70, 67


def encoding(text: str) -> Encoding:
    """GSM-7 only when every character fits GSM 03.38; any Bangla character forces UCS-2."""
    return "gsm7" if all(c in _GSM7_BASIC or c in _GSM7_EXTENDED for c in text) else "ucs2"


def length(text: str) -> int:
    """Billable length: GSM-7 septets, or UTF-16 code units for UCS-2.

    UTF-16 rather than `len`, so an emoji (a surrogate pair) counts as the two units it
    actually occupies on the wire.
    """
    if encoding(text) == "gsm7":
        return sum(2 if c in _GSM7_EXTENDED else 1 for c in text)
    return len(text.encode("utf-16-le")) // 2


def segments(text: str) -> int:
    """How many SMS this message is sent as. An empty message is still one."""
    size = length(text)
    single, multi = (
        (_GSM7_SINGLE, _GSM7_MULTI) if encoding(text) == "gsm7" else (_UCS2_SINGLE, _UCS2_MULTI)
    )
    if size <= single:
        return 1
    # Ceiling division: the last part may be short, and it is still charged in full.
    return (size + multi - 1) // multi
