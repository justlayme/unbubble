"""Right-to-left text for a renderer that only draws left to right.

ReportLab places characters one after another from the left. For Hebrew and Arabic that prints words
backwards, and Arabic letters unjoined. This module works out, without new dependencies:

* `levels`: the direction of every character, by the Unicode Bidirectional Algorithm (UAX #9);
* `visual_order`: the order in which a line has to be drawn from left to right;
* `mirrored`: the bracket to draw where a bracket stands in right-to-left text;
* `arabic_forms`: the joined shape of each Arabic letter, from the presentation forms Unicode lists.

Scripts that need a font's own shaping rules (Devanagari and its relatives, Khmer, Burmese, Syriac...)
can't be done this way. `unshaped_scripts` finds them, so the page and the report can say so.
"""

from __future__ import annotations

import unicodedata
from functools import lru_cache
from typing import Optional

# Around a name or quotation inside our own sentence, so its direction can't rearrange the sentence.
# They act as FSI and PDI, and are left out of the drawing. A message can hold any character, also one
# that Unicode reserves for programs, so these are halves of one: no text that was stored has them,
# because neither UTF-8 nor SQLite can.
ISOLATE, END_ISOLATE = "\ud800", "\udc00"

_MAX_DEPTH = 125
_STRONG_RTL = ("R", "AL")
_ISOLATES = ("LRI", "RLI", "FSI")
_REMOVED = ("LRE", "RLE", "LRO", "RLO", "PDF", "BN")  # rule X9


@lru_cache(maxsize=4096)
def _class(ch: str) -> str:
    if ch == ISOLATE:
        return "FSI"
    if ch == END_ISOLATE:
        return "PDI"
    found = unicodedata.bidirectional(ch)
    if found:
        return found
    # Unassigned characters take the direction of their block.
    code = ord(ch)
    if 0xFDD0 <= code <= 0xFDEF or code & 0xFFFE == 0xFFFE:
        return "BN"  # never a character, so it has no say in the direction
    if 0x0590 <= code <= 0x05FF or 0x07C0 <= code <= 0x085F or 0xFB1D <= code <= 0xFB4F or 0x10800 <= code <= 0x10FFF:
        return "R"
    if 0x0600 <= code <= 0x07BF or 0x0860 <= code <= 0x08FF or 0xFB50 <= code <= 0xFDCF or 0xFDF0 <= code <= 0xFDFF:
        return "AL"
    return "L"


def needs_bidi(text: str) -> bool:
    """Whether drawing `text` from left to right would show it wrongly."""
    return not text.isascii() and any(_class(c) in ("R", "AL", "AN", "RLE", "RLO", "RLI") for c in text)


def without_marks(text: str) -> str:
    """`text` without the marks of `isolated`."""
    return text.replace(ISOLATE, "").replace(END_ISOLATE, "")


def isolated(text: str) -> str:
    """`text` for use inside a sentence of ours. Unchanged unless it has right-to-left writing."""
    return f"{ISOLATE}{text}{END_ISOLATE}" if needs_bidi(text) else text


def _isolate_ends(classes: list[str]) -> dict[int, int]:
    """Rule BD9: the matching PDI of each isolate initiator."""
    out, open_ = {}, []
    for i, c in enumerate(classes):
        if c in _ISOLATES:
            open_.append(i)
        elif c == "PDI" and open_:
            out[open_.pop()] = i
    return out


def _first_strong(classes: list[str], start: int, end: int, ends: dict[int, int]) -> Optional[int]:
    """Rules P2 and P3: 0 or 1 by the first strong character outside isolates, None without one."""
    i = start
    while i < end:
        if classes[i] == "L":
            return 0
        if classes[i] in _STRONG_RTL:
            return 1
        i = ends.get(i, end) if classes[i] in _ISOLATES else i + 1
    return None


def base_level(text: str) -> int:
    """1 for a paragraph that reads from right to left."""
    classes = [_class(c) for c in text]
    return _first_strong(classes, 0, len(classes), _isolate_ends(classes)) or 0


@lru_cache(maxsize=1024)
def mirrored(ch: str) -> str:
    """The character that looks like the mirror image of `ch`, or `ch` when there is none."""
    if not unicodedata.mirrored(ch):
        return ch
    name = unicodedata.name(ch, "")
    for a, b in (("LEFT", "RIGHT"), ("RIGHT", "LEFT"), ("LESS-THAN", "GREATER-THAN"), ("GREATER-THAN", "LESS-THAN")):
        if a in name:
            try:
                return unicodedata.lookup(name.replace(a, b))
            except KeyError:
                pass
    return ch


def _bracket(ch: str) -> Optional[str]:
    kind = unicodedata.category(ch)
    if kind not in ("Ps", "Pe") or mirrored(ch) == ch:
        return None
    return "open" if kind == "Ps" else "close"


def levels(text: str, base: Optional[int] = None) -> list[int]:
    """The embedding level of every character of one paragraph: even is left to right, odd right to left."""
    original = [_class(c) for c in text]
    ends = _isolate_ends(original)
    if base is None:
        base = _first_strong(original, 0, len(text), ends) or 0
    classes = list(original)
    out = [base] * len(text)

    # X1 to X8: explicit embeddings, overrides and isolates.
    stack: list[tuple[int, Optional[str], bool]] = [(base, None, False)]
    too_deep_isolates = too_deep_embeddings = valid_isolates = 0
    closed = {end: start for start, end in ends.items()}
    for i, c in enumerate(original):
        level, override, _ = stack[-1]
        if c in ("RLE", "LRE", "RLO", "LRO"):
            out[i] = level
            up = (level + 1) | 1 if c[0] == "R" else (level + 2) & ~1
            if up <= _MAX_DEPTH and not too_deep_isolates and not too_deep_embeddings:
                stack.append((up, {"RLO": "R", "LRO": "L"}.get(c), False))
            elif not too_deep_isolates:
                too_deep_embeddings += 1
        elif c in _ISOLATES:
            out[i] = level
            classes[i] = override or c
            rtl = c == "RLI" or (c == "FSI" and _first_strong(original, i + 1, ends.get(i, len(text)), ends) == 1)
            up = (level + 1) | 1 if rtl else (level + 2) & ~1
            if up <= _MAX_DEPTH and not too_deep_isolates and not too_deep_embeddings:
                valid_isolates += 1
                stack.append((up, None, True))
            else:
                too_deep_isolates += 1
        elif c == "PDI":
            if too_deep_isolates:
                too_deep_isolates -= 1
            elif valid_isolates and i in closed:
                too_deep_embeddings = 0
                while not stack[-1][2]:
                    stack.pop()
                stack.pop()
                valid_isolates -= 1
            level, override, _ = stack[-1]
            out[i] = level
            classes[i] = override or c
        elif c == "PDF":
            out[i] = level
            if too_deep_isolates:
                pass
            elif too_deep_embeddings:
                too_deep_embeddings -= 1
            elif not stack[-1][2] and len(stack) > 1:
                stack.pop()
        elif c == "B":
            out[i] = base
        else:
            out[i] = level
            if override and c != "BN":
                classes[i] = override

    # X9 and X10: runs of one level, joined across isolates into sequences.
    kept = [i for i, c in enumerate(original) if c not in _REMOVED]
    runs: list[list[int]] = []
    for i in kept:
        if runs and out[runs[-1][-1]] == out[i]:
            runs[-1].append(i)
        else:
            runs.append([i])
    run_starting = {run[0]: run for run in runs}
    position = {i: n for n, i in enumerate(kept)}
    explicit = list(out)
    for run in runs:
        if original[run[0]] == "PDI" and run[0] in closed:
            continue  # it continues the sequence of its initiator
        sequence = list(run)
        while original[sequence[-1]] in _ISOLATES and sequence[-1] in ends and ends[sequence[-1]] in run_starting:
            sequence += run_starting[ends[sequence[-1]]]
        level = explicit[sequence[0]]
        before = position[sequence[0]] - 1
        after = position[sequence[-1]] + 1
        unfinished = original[sequence[-1]] in _ISOLATES and sequence[-1] not in ends
        previous_level = explicit[kept[before]] if before >= 0 else base
        next_level = explicit[kept[after]] if after < len(kept) and not unfinished else base
        _resolve(text, classes, sequence, level, "R" if max(level, previous_level) % 2 else "L",
                 "R" if max(level, next_level) % 2 else "L")
        for i in sequence:  # I1 and I2
            if level % 2 == 0:
                out[i] = level + {"R": 1, "AN": 2, "EN": 2}.get(classes[i], 0)
            else:
                out[i] = level + (classes[i] in ("L", "EN", "AN"))
    # Removed characters take the level before them, so they never split a word.
    for i, c in enumerate(original):
        if c in _REMOVED:
            out[i] = out[i - 1] if i else base
    return out


def _resolve(text: str, classes: list[str], seq: list[int], level: int, sos: str, eos: str) -> None:
    """Rules W1 to W7 and N0 to N2 for one sequence."""
    originally = {i: classes[i] for i in seq}
    previous = sos
    for i in seq:  # W1
        if classes[i] == "NSM":
            classes[i] = "ON" if previous in (*_ISOLATES, "PDI") else previous
        previous = classes[i]
    strong = sos
    for i in seq:  # W2 and W3
        if classes[i] in ("L", "R", "AL"):
            strong = classes[i]
        elif classes[i] == "EN" and strong == "AL":
            classes[i] = "AN"
    for i in seq:
        if classes[i] == "AL":
            classes[i] = "R"
    for a, i, b in zip(seq, seq[1:], seq[2:]):  # W4
        if classes[a] == classes[b] and ((classes[i] == "ES" and classes[a] == "EN")
                                         or (classes[i] == "CS" and classes[a] in ("EN", "AN"))):
            classes[i] = classes[a]
    n = 0
    while n < len(seq):  # W5
        if classes[seq[n]] != "ET":
            n += 1
            continue
        end = n
        while end < len(seq) and classes[seq[end]] == "ET":
            end += 1
        if (n and classes[seq[n - 1]] == "EN") or (end < len(seq) and classes[seq[end]] == "EN"):
            for i in seq[n:end]:
                classes[i] = "EN"
        n = end
    strong = sos
    for i in seq:  # W6 and W7
        if classes[i] in ("ES", "ET", "CS"):
            classes[i] = "ON"
        if classes[i] in ("L", "R"):
            strong = classes[i]
        elif classes[i] == "EN" and strong == "L":
            classes[i] = "L"

    def direction(c: str) -> Optional[str]:
        return "L" if c == "L" else "R" if c in ("R", "EN", "AN") else None

    # N0: a pair of brackets takes one direction.
    embedding = "R" if level % 2 else "L"
    opened: list[tuple[str, int]] = []
    pairs = []
    for n, i in enumerate(seq):
        kind = _bracket(text[i]) if classes[i] == "ON" else None
        if kind == "open":
            if len(opened) == 63:
                break
            opened.append((mirrored(text[i]), n))
        elif kind == "close":
            for k in range(len(opened) - 1, -1, -1):
                if opened[k][0] == text[i]:
                    pairs.append((opened[k][1], n))
                    del opened[k:]
                    break
    for start, end in sorted(pairs):
        inside = {direction(classes[i]) for i in seq[start + 1:end]} - {None}
        if embedding in inside:
            chosen = embedding
        elif inside:
            context = next((d for k in range(start - 1, -1, -1) if (d := direction(classes[seq[k]]))), sos)
            chosen = context if context != embedding else embedding
        else:
            continue
        for n in (start, end):
            classes[seq[n]] = chosen
            for k in range(n + 1, len(seq)):  # by index: a copy of the rest for every bracket is quadratic
                if originally[seq[k]] != "NSM":
                    break
                classes[seq[k]] = chosen

    n = 0
    while n < len(seq):  # N1 and N2
        if direction(classes[seq[n]]):
            n += 1
            continue
        end = n
        while end < len(seq) and not direction(classes[seq[end]]):
            end += 1
        left = direction(classes[seq[n - 1]]) if n else sos
        right = direction(classes[seq[end]]) if end < len(seq) else eos
        for i in seq[n:end]:
            classes[i] = left if left == right else embedding
        n = end


def visual_order(line: list[int], blank_from: int, base: int) -> list[int]:
    """Indexes of one line's items from left to right, given their levels. Items from `blank_from` on
    are the spaces at the end of the line (rule L1)."""
    line = [*line[:blank_from], *[base] * (len(line) - blank_from)]
    order = list(range(len(line)))
    odd = [x for x in line if x % 2]
    for level in range(max(line, default=0), min(odd, default=1) - 1, -1):  # L2
        n = 0
        while n < len(order):
            end = n
            while end < len(order) and line[order[end]] >= level:
                end += 1
            order[n:end] = reversed(order[n:end])
            n = max(end, n + 1)
    return order


# ---- Arabic letters ----------------------------------------------------------------------------

_LAM = "\u0644"
_JOINS_LIKE_A_LETTER = "\u0640\u200d"  # tatweel and the zero-width joiner


@lru_cache(maxsize=1)
def _presentation_forms() -> dict[str, dict[str, str]]:
    """{letter or lam-alef pair: {"isolated" | "initial" | "medial" | "final": character}}"""
    out: dict[str, dict[str, str]] = {}
    for code in (*range(0xFB50, 0xFDFC), *range(0xFE80, 0xFEFD)):
        kind, _, rest = unicodedata.decomposition(chr(code)).partition("> ")
        letters = "".join(chr(int(x, 16)) for x in rest.split())
        lam_alef = len(letters) == 2 and letters[0] == _LAM and letters[1] in "\u0622\u0623\u0625\u0627"
        if len(letters) == 1 or lam_alef:
            out.setdefault(letters, {}).setdefault(kind[1:], chr(code))
    return out


def _is_transparent(ch: str) -> bool:
    return unicodedata.category(ch) in ("Mn", "Me") or (unicodedata.category(ch) == "Cf" and ch not in "\u200c\u200d")


def arabic_forms(text: str) -> dict[int, tuple[str, int]]:
    """{index: (character to draw, number of letters it stands for)} for the letters that change
    shape. The second is 2 for a lam followed by an alef, which are always written as one."""
    forms = _presentation_forms()

    def joins_next(ch: str) -> bool:
        return ch in _JOINS_LIKE_A_LETTER or "initial" in forms.get(ch, ())

    def joins_previous(ch: str) -> bool:
        return ch in _JOINS_LIKE_A_LETTER or "final" in forms.get(ch, ())

    if not any("\u0600" <= c <= "\u08ff" for c in text):
        return {}
    letters = [i for i, c in enumerate(text) if not _is_transparent(c)]
    out: dict[int, tuple[str, int]] = {}
    skip = -1
    for n, i in enumerate(letters):
        ch = text[i]
        if i == skip or ch not in forms:
            continue
        before = n > 0 and joins_next(text[letters[n - 1]]) and joins_previous(ch)
        if ch == _LAM and i + 1 < len(text) and text[i:i + 2] in forms:
            out[i] = (forms[text[i:i + 2]]["final" if before else "isolated"], 2)
            skip = i + 1
            continue
        after = n + 1 < len(letters) and joins_next(ch) and joins_previous(text[letters[n + 1]])
        shape = {(True, True): "medial", (True, False): "final", (False, True): "initial"}.get((before, after), "isolated")
        out[i] = (forms[ch].get(shape, ch), 1)
    return out


# ---- what this can't do ------------------------------------------------------------------------

_SHAPED = ("DEVANAGARI", "BENGALI", "GURMUKHI", "GUJARATI", "ORIYA", "TAMIL", "TELUGU", "KANNADA", "MALAYALAM", "SINHALA",
           "TIBETAN", "MYANMAR", "KHMER", "BALINESE", "JAVANESE", "SUNDANESE", "MONGOLIAN", "SYRIAC", "NKO", "MANDAIC")


def unshaped_scripts(text: str) -> set[str]:
    """Names of the scripts in `text` whose letters combine in ways this module doesn't draw."""
    out = set()
    if text.isascii():
        return out
    for ch in set(text):
        if ord(ch) < 0x0600 or not unicodedata.category(ch).startswith(("L", "M")):
            continue
        script = unicodedata.name(ch, "").split(" ")[0]
        if script in _SHAPED:
            out.add(script.capitalize())
        elif script == "ARABIC" and "\u0620" <= ch <= "\u08ff" and unicodedata.category(ch) == "Lo" \
                and ch not in _presentation_forms() and ch != "\u0621":
            out.add("Arabic (letters of some languages)")
    return out
