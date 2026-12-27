"""Recover plain text from `message.attributedBody`.

Since iOS 16 / macOS Ventura the `text` column is often NULL and the real body is only stored as
an NSAttributedString serialised with NeXTSTEP `typedstream`. We decode it with our own reader
(`typedstream_reader`), which is bounded and can't be sent in circles by damaged data, then with the
`typedstream` library, then with a byte-level search that understands the one layout Messages uses, so
an edge case never costs the user a message.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Optional

from .typedstream_reader import TextRun, read_attributed_string

_MARKER = b"NSString"
# Messages writes U+FFFC where an attachment sits, and U+FFFD as the whole text of an app message.
# They are kept in the raw text and left out of the display text. Anywhere else U+FFFD is a character
# somebody received (text garbled on its way), so it is part of the message and stays.
_ATTACHMENT, _APP = "\ufffc", "\ufffd"
# A photo between two texts separates them, as it does on the phone; it must not glue words together.
_BETWEEN_WORDS = re.compile("(?<=[^\\s\ufffc])\ufffc+(?=[^\\s\ufffc])")


@dataclass
class MessageText:
    """What a message row says. `raw` is exactly what was stored; `display` is `raw` without
    placeholders and outer spaces. `undecodable` means there is a body that no reader understood,
    and `damaged` that some bytes were not valid text and show as U+FFFD."""

    display: Optional[str] = None
    raw: Optional[str] = None
    undecodable: bool = False
    damaged: bool = False


def _walk_for_string(obj: Any, depth: int = 0, budget: Optional[list[int]] = None) -> Optional[str]:
    budget = budget if budget is not None else [20_000]  # damaged data can refer to itself
    budget[0] -= 1
    if depth > 12 or obj is None or budget[0] < 0:
        return None
    value = getattr(obj, "value", None)
    if isinstance(value, str) and type(obj).__name__ in ("NSString", "NSMutableString"):
        return value
    if isinstance(obj, (bytes, bytearray)):
        return None
    if isinstance(obj, str):
        return None
    contents = getattr(obj, "contents", None)
    candidates = contents if isinstance(contents, (list, tuple)) else []
    if not candidates and isinstance(obj, (list, tuple)):
        candidates = obj
    for child in candidates:
        inner = getattr(child, "value", child)
        found = _walk_for_string(inner, depth + 1, budget)
        if found is not None:
            return found
        if inner is not child:
            found = _walk_for_string(child, depth + 1, budget)
            if found is not None:
                return found
    for attr in ("values", "elements"):
        seq = getattr(obj, attr, None)
        if isinstance(seq, (list, tuple)):
            for child in seq:
                found = _walk_for_string(child, depth + 1, budget)
                if found is not None:
                    return found
    return None


def _heuristic(blob: bytes) -> Optional[bytes]:
    """Byte-level reader: `NSString` class record, 5 bytes of class/version info, then a length.

    Lengths below 0x80 are a single byte; 0x81 prefixes a little-endian uint16 and 0x82 a uint32.
    """
    idx = blob.find(_MARKER)
    if idx < 0:
        return None
    pos = idx + len(_MARKER) + 5
    if pos >= len(blob):
        return None
    lead = blob[pos]
    if lead == 0x81:
        length = int.from_bytes(blob[pos + 1 : pos + 3], "little")
        start = pos + 3
    elif lead == 0x82:
        length = int.from_bytes(blob[pos + 1 : pos + 5], "little")
        start = pos + 5
    else:
        length = lead
        start = pos + 1
    raw = blob[start : start + length]
    return raw if len(raw) == length else None


def clean_text(raw: Optional[str], app: bool = False) -> Optional[str]:
    """Display form of raw text: no placeholders, no outer spaces, None when nothing is left. `app`
    says the message belongs to an app, whose text is only a placeholder."""
    if not raw:
        return None
    text = without_placeholders(_BETWEEN_WORDS.sub("\n", raw)).strip()
    if app and not text.strip(_APP):
        return None
    return text or None


def without_placeholders(raw: str) -> str:
    return raw.replace(_ATTACHMENT, "")


_ARRAY_COUNT = re.compile(rb"\[(\d+)")


def _library_text(blob: bytes) -> Optional[str]:
    """The `typedstream` library trusts the array lengths it reads, so data asking for absurd ones
    isn't given to it."""
    size = 1
    for count in _ARRAY_COUNT.findall(blob):
        size *= max(int(count[:12]), 1)
        if size > 1_000_000:  # at once: the product of thousands of them is a number that takes seconds
            return None
    try:
        import typedstream

        return _walk_for_string(typedstream.unarchive_from_data(blob))
    except Exception:
        return None


def decode_raw(blob: Optional[bytes]) -> tuple[Optional[str], bool]:
    """(exact text, damaged) from an attributedBody, or (None, False) if nothing can read it."""
    if not blob:
        return None, False
    blob = bytes(blob)
    try:
        raw: Optional[bytes] = read_attributed_string(blob)[0]
    except Exception:  # whatever damaged data does to the reader, it costs this body only
        text = _library_text(blob)
        if text is not None:
            return text, False
        raw = _heuristic(blob)
    if raw is None:
        return None, False
    try:
        return raw.decode("utf-8"), False
    except UnicodeDecodeError:
        return raw.decode("utf-8", errors="replace"), True


def decode_attributed_body(blob: Optional[bytes]) -> Optional[str]:
    return clean_text(decode_raw(blob)[0])


def read_message_text(text: Optional[str], attributed_body: Optional[bytes], damaged: bool = False,
                      app: bool = False) -> MessageText:
    """Prefer the `text` column and fall back to `attributedBody`. `damaged` says the text column
    itself held bytes that were not valid text, `app` that the message belongs to an app."""
    display = clean_text(text, app and not damaged)
    if display:
        return MessageText(display, text, damaged=damaged)
    raw, body_damaged = decode_raw(attributed_body)
    if raw is None:
        return MessageText(None, text or None, undecodable=bool(attributed_body))
    return MessageText(clean_text(raw, app and not body_damaged), raw, damaged=body_damaged)


def best_text(text: Optional[str], attributed_body: Optional[bytes]) -> Optional[str]:
    return read_message_text(text, attributed_body).display


def decode_parts(attributed_body: Optional[bytes]) -> list[TextRun]:
    """The message's parts in order (runs with the same part number joined), or [] if unknown."""
    if not attributed_body:
        return []
    try:
        _, runs = read_attributed_string(bytes(attributed_body))
    except Exception:
        return []
    parts: list[TextRun] = []
    for run in runs:
        if run.part is None:
            return []
        if parts and parts[-1].part == run.part:
            parts[-1].text += run.text
            parts[-1].attachment_guid = parts[-1].attachment_guid or run.attachment_guid
        else:
            parts.append(run)
    return parts
