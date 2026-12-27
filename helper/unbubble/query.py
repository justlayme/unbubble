"""The search language, and how text is cut into searchable pieces.

What can be typed:

    dinner friday          both words, anywhere in the message (AND is optional)
    dinner OR lunch        either word
    dinner NOT friday      the first without the second
    "dinner on friday"     these words next to each other, in this order
    din*                   words that begin like this
    dinner NEAR/5 friday   at most 5 words between them, in any order (NEAR alone means 10)
    ^hello                 at the start
    (a OR b) AND c         grouping

Operators are capitals; in quotes they are ordinary words. Capitals, accents and punctuation don't
matter when matching. Chinese, Japanese, Korean, Thai, Lao, Khmer and Burmese are searched letter by
letter, because they don't put spaces between words (Korean attaches endings to them): any run of
characters is found wherever it stands. Emoji can be searched too.

The same `tokens` cuts up messages for the index and searches for a query, so they can't disagree.
"""

from __future__ import annotations

import functools
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Iterator, Optional

from .settings import OptionsError

TOKENS_VERSION = 1  # raise it when `tokens` changes, so that indexes are made again


class QueryError(OptionsError):
    """The search can't be understood; the message says what to change."""


# ---- cutting text up ----------------------------------------------------------------------------

# Written without spaces between words (or, for Korean, with endings attached), so each letter is a token.
_UNSPACED = (
    "\u0e01-\u0e3a\u0e40-\u0e4e\u0e81-\u0ecd\u0edc-\u0edf"  # Thai, Lao
    "\u1000-\u103f\u1050-\u108f\u109a-\u109f\ua9e0-\ua9ef\ua9fa-\ua9fe\uaa60-\uaa7f\u1780-\u17dd"  # Burmese, Khmer
    "\u1100-\u11ff\u3130-\u318f\ua960-\ua97f\uac00-\ud7ff\uffa0-\uffdc"  # Hangul
    "\u2e80-\u2fdf\u3005-\u3007\u3021-\u3029\u3031-\u3035\u3038-\u303c\u3040-\u30fa\u30fc-\u312f\u31a0-\u31bf\u31f0-\u31ff"
    "\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff66-\uff9f\U0001aff0-\U0001b16f\U00020000-\U0003ffff")  # Han, kana
# Vowel points and accents that are often left out when typing.
_POINTS = re.compile("[\u0591-\u05bd\u05bf\u05c1\u05c2\u05c4\u05c5\u05c7\u0610-\u061a\u0640\u064b-\u065f\u0670\u06d6-\u06dc"
                     "\u06df-\u06e8\u06ea-\u06ed]")
_VARIATION = "\ufe0e\ufe0f"


@functools.lru_cache(maxsize=1)
def _pattern() -> re.Pattern:
    marks, symbols = [], []
    for cp in (*range(0xA0, 0x20000), *range(0xE0100, 0xE01F0)):
        c = chr(cp)
        category = unicodedata.category(c)
        if category[0] == "M" and c not in _VARIATION:
            marks.append(cp)
        elif category == "So" or 0x1F3FB <= cp <= 0x1F3FF:
            symbols.append(cp)

    def ranges(cps: list[int]) -> str:
        out, start, last = [], cps[0], cps[0]
        for cp in [*cps[1:], -1]:
            if cp != last + 1:
                out.append(f"{chr(start)}-{chr(last)}")
                start = cp
            last = cp
        return "".join(out)

    m = ranges(marks)
    # A Korean syllable spelled in its parts (as macOS writes file names); or one letter of an unspaced
    # script with its marks (the two at the end are half-width kana marks); or a run of other letters
    # and digits, with the invisible joiners of Persian and Indic words; or a symbol.
    return re.compile("[\u1100-\u115f\ua960-\ua97c][\u1160-\u11a7\ud7b0-\ud7c6]+[\u11a8-\u11ff\ud7cb-\ud7fb]*"
                      rf"|[{_UNSPACED}][{m}\uff9e\uff9f]*|(?:(?![{_UNSPACED}])[^\W_][{m}\u200c\u200d]*)+|[{ranges(symbols)}]")


_ASCII = re.compile(r"[a-z0-9]+")


def _fold(raw: str) -> str:
    text = unicodedata.normalize("NFKD", raw).casefold()
    out: list[str] = []
    base = ""
    for c in text:
        if unicodedata.combining(c) or unicodedata.category(c)[0] == "M":
            if "\u0300" <= c <= "\u036f" and base and base < "\u0400":
                continue  # an accent on a Latin or Greek letter. On other letters it can make another letter.
        else:
            base = c
        out.append(c)
    text = unicodedata.normalize("NFC", _POINTS.sub("", "".join(out))).replace("ё", "е")
    return "".join(c for c in text if c.isalnum() or unicodedata.category(c)[0] in "MS")


def tokens(text: str) -> list[tuple[str, int, int]]:
    """[(token, start, end)]: what can be searched for in `text`, and where it stands."""
    if text.isascii():
        return [(m[0], m.start(), m.end()) for m in _ASCII.finditer(text.lower())]
    out = []
    for m in _pattern().finditer(text):
        raw = m[0]
        token = raw.lower() if raw.isascii() else _fold(raw)
        if token:
            out.append((token, m.start(), m.end()))
    return out


# ---- the query ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Phrase:
    """One or more tokens in a row; a single word is a phrase of one."""

    raw: str
    words: tuple[str, ...]
    prefix: bool = False
    first: bool = False

    def fts(self) -> str:
        return f'{"^" if self.first else ""}"{" ".join(self.words)}"{"*" if self.prefix else ""}'

    def __str__(self) -> str:
        plain = re.fullmatch(r"[^\s()\"“”„^*]+", self.raw) and not _OPERATOR.fullmatch(self.raw)
        return f'{"^" if self.first else ""}{self.raw if plain else chr(34) + self.raw + chr(34)}{"*" if self.prefix else ""}'

    def phrases(self) -> Iterator["Phrase"]:
        yield self


@dataclass(frozen=True)
class Near:
    items: tuple[Phrase, ...]
    distance: int

    def fts(self) -> str:
        return f"NEAR({' '.join(p.fts() for p in self.items)}, {self.distance})"

    def __str__(self) -> str:
        return f"NEAR({' '.join(map(str, self.items))}, {self.distance})"

    def phrases(self) -> Iterator[Phrase]:
        yield from self.items


@dataclass(frozen=True)
class All:
    wanted: tuple
    unwanted: tuple = ()

    def fts(self) -> str:
        inner = " AND ".join(n.fts() for n in self.wanted)
        return f"(({inner}) NOT ({' OR '.join(n.fts() for n in self.unwanted)}))" if self.unwanted else f"({inner})"

    def __str__(self) -> str:
        return " AND ".join(map(_grouped, self.wanted)) + "".join(f" NOT {_grouped(n)}" for n in self.unwanted)

    def phrases(self) -> Iterator[Phrase]:
        for n in self.wanted:
            yield from n.phrases()


@dataclass(frozen=True)
class Any:
    items: tuple

    def fts(self) -> str:
        return f"({' OR '.join(n.fts() for n in self.items)})"

    def __str__(self) -> str:
        return " OR ".join(map(_grouped, self.items))

    def phrases(self) -> Iterator[Phrase]:
        for n in self.items:
            yield from n.phrases()


def _grouped(node: object) -> str:
    return f"({node})" if isinstance(node, (All, Any)) else str(node)


_QUOTES = '"“”„'
_OPERATOR = re.compile(r"AND|OR|NOT|NEAR(?:/(\d+))?")
_LEX = re.compile(rf"\s+|NEAR\((?P<near>(?:[{_QUOTES}][^{_QUOTES}]*[{_QUOTES}]|[^(){_QUOTES}])*)(?P<near_end>\)?)|(?P<open>\()|(?P<close>\))|(?P<first>\^?)(?:[{_QUOTES}](?P<quoted>[^{_QUOTES}]*)(?P<end>[{_QUOTES}]|$)(?P<star>\*?)"
                  rf"|(?P<word>[^\s(){_QUOTES}]+))|(?P<caret>\^)")
MAX_LENGTH, MAX_TERMS, MAX_DEPTH, NEAR_DEFAULT, NEAR_MAX = 2000, 100, 20, 10, 1000


@dataclass
class _Parser:
    text: str
    typing: bool
    items: list = field(default_factory=list)  # ("(",) (")",) ("op", name, distance) ("term", Phrase | Near | None)
    at: int = 0

    def lex(self) -> None:
        for m in _LEX.finditer(self.text):
            if m["near"] is not None:
                self.near_call(m["near"], bool(m["near_end"]))
            elif m["open"] or m["close"]:
                self.items.append((m[0],))
            elif m["quoted"] is not None:
                if not m["end"] and not self.typing:
                    raise QueryError('A quotation mark is missing: put one at both ends of the phrase')
                self.term(m["quoted"], bool(m["star"]), bool(m["first"]), quoted=True)
            elif m["word"]:
                op = _OPERATOR.fullmatch(m["word"]) if not m["first"] else None
                if op:
                    distance = int(op[1]) if op[1] else NEAR_DEFAULT if m["word"] == "NEAR" else None
                    self.items.append(("op", m["word"].split("/")[0], distance))
                else:
                    word = m["word"]
                    self.term(word.removesuffix("*"), word.endswith("*"), bool(m["first"]))
            elif m["caret"]:
                raise QueryError("^ goes right before the word a message starts with, as in ^hello")

    def term(self, raw: str, prefix: bool, first: bool, quoted: bool = False) -> None:
        words = tuple(t for t, _, _ in tokens(raw))
        if "*" in raw and words and not quoted:
            raise QueryError(f"* can only stand at the end of a word. To search for “{raw}” as it is, put it in quotes")
        if not words and (prefix or first):
            raise QueryError(f"{'* needs the beginning of a word before it' if prefix else '^ needs a word after it'}")
        self.items.append(("term", Phrase(" ".join(raw.split()), words, prefix, first) if words else None))

    def peek(self) -> tuple:
        return self.items[self.at] if self.at < len(self.items) else ("end",)

    def take(self) -> tuple:
        item = self.peek()
        self.at += 1
        return item

    def is_op(self, *names: str) -> bool:
        return self.peek()[0] == "op" and self.peek()[1] in names

    def either(self, depth: int = 0) -> Optional[object]:
        if depth > MAX_DEPTH:
            raise QueryError("There are too many brackets inside each other")
        found = [self.together(depth)]
        while self.is_op("OR"):
            self.take()
            found.append(self.together(depth))
        if len(found) == 1:
            return found[0]
        if None in found:
            raise QueryError("OR needs a word on both sides")
        return Any(tuple(found))

    def together(self, depth: int) -> Optional[object]:
        wanted, unwanted = [], []
        while True:
            operator = None
            if self.is_op("AND", "NOT"):
                operator = self.take()[1]
                if operator == "AND" and self.is_op("NOT"):
                    self.take()
                    operator = "NOT"
                if not wanted:
                    raise QueryError("NOT needs something to search in before it, as in dinner NOT friday" if operator == "NOT"
                                     else "AND needs a word on both sides")
            elif self.peek()[0] in ("end", ")") or self.is_op("OR"):
                break
            node = self.near(depth)
            if node is None:
                if operator:
                    raise QueryError(f"{operator} needs a word after it")
                continue  # punctuation on its own
            (unwanted if operator == "NOT" else wanted).append(node)
        if not wanted:
            return None
        return wanted[0] if len(wanted) == 1 and not unwanted else All(tuple(wanted), tuple(unwanted))

    def near(self, depth: int) -> Optional[object]:
        node = self.one(depth)
        if not self.is_op("NEAR"):
            return node
        items, distances = [node], set()
        while self.is_op("NEAR"):
            distances.add(self.take()[2])
            items.append(self.one(depth))
        if len(distances) > 1:
            raise QueryError("Use the same distance for every NEAR in a row")
        return self.make_near(items, distances.pop())

    def near_call(self, inside: str, closed: bool) -> None:
        """NEAR(dinner friday, 5)"""
        distance = re.search(r",\s*(\d+)\s*$", inside)
        p = _Parser(inside[:distance.start()] if distance else inside, typing=False)
        p.lex()
        if not closed or any(i[0] != "term" for i in p.items):
            raise QueryError("NEAR( ) takes words or phrases and a distance, as in NEAR(dinner friday, 5)")
        self.items.append(("term", self.make_near([i[1] for i in p.items if i[1]], int(distance[1]) if distance else NEAR_DEFAULT)))

    @staticmethod
    def make_near(items: list, distance: int) -> Near:
        if distance > NEAR_MAX:
            raise QueryError(f"NEAR can look at most {NEAR_MAX} words away")
        if len(items) < 2 or not all(isinstance(i, Phrase) for i in items):
            raise QueryError("NEAR needs a word or phrase on both sides, as in dinner NEAR/5 friday")
        if any(i.first for i in items):
            raise QueryError("^ can't be used with NEAR")
        return Near(tuple(items), distance)

    def one(self, depth: int) -> Optional[object]:
        item = self.take()
        if item[0] == "term":
            return item[1]
        if item[0] == "(":
            inner = self.either(depth + 1)
            if self.take()[0] != ")":
                raise QueryError("A closing bracket ) is missing. To search for a bracket's words, put them in quotes")
            if inner is None:
                raise QueryError("There is nothing to search for between the brackets")
            return inner
        if item[0] == ")":
            raise QueryError("There is a ) without a ( before it. If it belongs to the words, put them in quotes")
        raise QueryError(f"{item[1]} needs a word on both sides. To search for the word itself, put it in quotes" if item[0] == "op"
                         else "The search ends too early: a word is missing at the end")


def parse(text: str, typing: bool = False) -> object:
    """The query as a tree with `.fts()`, `.phrases()` (what to highlight) and `str()`, the same query
    in full. With `typing`, for searching while somebody types, the last word may be unfinished."""
    if len(text) > MAX_LENGTH:
        raise QueryError(f"The search is too long: at most {MAX_LENGTH:,} characters")
    p = _Parser(text, typing)
    p.lex()
    if typing and text[-1:].strip() and p.items and isinstance(p.items[-1][-1], Phrase):
        last = p.items[-1][1]
        p.items[-1] = ("term", Phrase(last.raw, last.words, last.prefix or text[-1] not in _QUOTES + "*", last.first))
    if sum(i[0] == "term" for i in p.items) > MAX_TERMS:
        raise QueryError(f"The search has too many words: at most {MAX_TERMS}")
    tree = p.either()
    if p.at < len(p.items):
        p.one(0)  # says what is wrong with what is left
    if tree is None:
        raise QueryError("Type a word to search for: punctuation alone can't be searched")
    return tree


def every_word(text: str) -> Optional[object]:
    """Words typed into a plain search field: each one may be unfinished, and nothing is an operator."""
    found = [Phrase(raw, words, prefix=True) for raw in text.split()[:MAX_TERMS]
             if (words := tuple(t for t, _, _ in tokens(raw)))]
    return All(tuple(found)) if found else None


# ---- showing what was found ---------------------------------------------------------------------


def spans(text: str, tree: object) -> list[tuple[int, int]]:
    """Where the words of the query stand in `text`, in order and without overlaps."""
    toks = tokens(text)
    words = [t for t, _, _ in toks]
    found = []
    for phrase in tree.phrases():
        n = len(phrase.words)
        for i in range(1 if phrase.first else len(words) - n + 1):
            here = words[i:i + n]
            if len(here) == n and here[:-1] == list(phrase.words[:-1]) and (
                    here[-1].startswith(phrase.words[-1]) if phrase.prefix else here[-1] == phrase.words[-1]):
                found.append((toks[i][1], toks[i + n - 1][2]))
    out: list[tuple[int, int]] = []
    for start, end in sorted(found):
        if out and start <= out[-1][1]:
            out[-1] = (out[-1][0], max(end, out[-1][1]))
        else:
            out.append((start, end))
    return out


MARK, UNMARK = "\u0002", "\u0003"  # around each match in a snippet


def snippet(text: str, marks: list[tuple[int, int]], before: int = 40, length: int = 160) -> str:
    """The words around the first match, on one line, with every match between MARK and UNMARK."""
    first = marks[0][0] if marks else 0
    start = max(0, first - before)
    if start:
        space = text.find(" ", start, first)
        start = space + 1 if space != -1 else start
    end = min(len(text), max(start + length, marks[0][1] if marks else 0))
    if end < len(text):
        space = text.rfind(" ", (marks[0][1] if marks else start + 1), end)
        end = space if space != -1 else end
    out, at = ["…" if start else ""], start

    def plain(a: int, b: int) -> str:
        return re.sub(r"\s", " ", text[a:b].replace(MARK, "").replace(UNMARK, ""))

    for a, b in marks:
        if a >= end:
            break
        out += [plain(at, a), MARK, plain(a, min(b, end)), UNMARK]
        at = min(b, end)
    return "".join([*out, plain(at, end), "…" if end < len(text) else ""])
