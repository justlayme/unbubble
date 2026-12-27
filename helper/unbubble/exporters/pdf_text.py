"""Drawing any message text in a PDF without losing or changing a character.

ReportLab draws one glyph per code point from left to right, so on its own it splits joined emoji (a
family becomes three people), prints Hebrew and Arabic backwards, and writes a broken text layer for
anything outside the basic plane. Three additions fix that without new dependencies:

* `UnicodeFont` can draw a glyph under an alias and record the exact characters it stands for, so
  copying or searching the PDF gives the original text back.
* `Fonts.runs` finds whole emoji and looks up the font's own picture for the sequence (its GSUB
  ligatures). Where the font has no faithful picture it shows the difference instead of hiding it:
  the parts joined by a plus, skin tones as patterned squares, unknown characters as a box or a name.
* Text with right-to-left writing is broken into lines here, and each line put in drawing order with
  its Arabic letters joined (see `bidi`).

What still can't be drawn as a phone shows it is collected in `Fonts.undrawn` and `Fonts.unshaped`, so
that the page and the export report can say so.
"""

from __future__ import annotations

import os
import re
import struct
import unicodedata
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Callable, Optional

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from . import bidi

FONT_DIR = Path(__file__).resolve().parent.parent / "fonts"

_WINDOWS_FONTS = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
_REGULAR_CANDIDATES = [
    FONT_DIR / "NotoSans-Regular.ttf",
    Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf"),
    Path("/Library/Fonts/Arial Unicode.ttf"),
    _WINDOWS_FONTS / "segoeui.ttf",
    _WINDOWS_FONTS / "arial.ttf",
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
]
_BOLD_CANDIDATES = [
    FONT_DIR / "NotoSans-SemiBold.ttf",
    FONT_DIR / "NotoSans-Bold.ttf",
    Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
    _WINDOWS_FONTS / "segoeuib.ttf",
    _WINDOWS_FONTS / "arialbd.ttf",
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
]
_EMOJI_CANDIDATES = [FONT_DIR / "NotoEmoji-Regular.ttf"]
# Asked in this order for a character the regular font lacks, and only opened when one is needed. The
# bundled fonts have no Hebrew, Arabic, Korean, Chinese-only characters, Thai or Indic, so those come
# from the system.
_FALLBACK_CANDIDATES = [
    FONT_DIR / "NotoSansSymbols2-Regular.ttf",
    FONT_DIR / "NotoSansJP-Regular.ttf",
    Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf"),
    _WINDOWS_FONTS / "segoeui.ttf",  # Hebrew, Arabic
    _WINDOWS_FONTS / "arial.ttf",
    _WINDOWS_FONTS / "malgun.ttf",  # Korean
    _WINDOWS_FONTS / "msyh.ttc",  # simplified Chinese
    _WINDOWS_FONTS / "msjh.ttc",  # traditional Chinese
    _WINDOWS_FONTS / "leelawui.ttf",  # Thai, Lao, Khmer
    _WINDOWS_FONTS / "tahoma.ttf",
    _WINDOWS_FONTS / "nirmala.ttf",  # Indic; a .ttc on newer Windows
    _WINDOWS_FONTS / "nirmala.ttc",
    _WINDOWS_FONTS / "seguisym.ttf",
    _WINDOWS_FONTS / "seguiemj.ttf",
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
]

_ZWJ, _TEXT_STYLE, _EMOJI_STYLE, _KEYCAP = "\u200d", "\ufe0e", "\ufe0f", "\u20e3"
_TONE = "[\U0001F3FB-\U0001F3FF]"
_ELEMENT = f"[^\\s\u200d\ufe0e\ufe0f\U0001F3FB-\U0001F3FF]\ufe0f?{_TONE}?\ufe0f?"
# One emoji as a person sees it: a keycap, a flag, a flag with tag letters, or pictures joined by
# zero-width joiners, each with an optional style mark and skin tone.
_EMOJI = re.compile(
    f"[0-9#*]\ufe0f?{_KEYCAP}"
    "|[\U0001F1E6-\U0001F1FF]{2}"
    "|\U0001F3F4[\U000E0020-\U000E007E]+\U000E007F"
    f"|{_ELEMENT}(?:\u200d{_ELEMENT})+"
    f"|[^\\s\u200d\ufe0e\ufe0f](?:\ufe0f?{_TONE}\ufe0f?|[\ufe0e\ufe0f])"
)
_NOT_ASCII_SAFE = re.compile(r"[^\x20-\x7e\n]")
_ALIAS_FIRST, _ALIAS_LAST = 0x100000, 0x10FFFD  # private plane 16

LEGEND = ("Emoji are drawn in black and white. A skin tone follows its emoji as a patterned square, joined emoji without a "
          "picture of their own are shown as their parts with a plus sign, and a character no font here can draw is a box or "
          "its name in brackets. Apart from those names, copying the text gives the original characters.")


@dataclass(slots=True)
class Line:
    """One line as it is drawn, from left to right."""

    runs: list[tuple[Optional[str], str]]  # (font name or None for the surrounding font, characters)
    width: float
    rtl: bool = False  # belongs to a paragraph that reads from right to left


@dataclass(slots=True)
class _Unit:
    """Something a line is never broken inside: a character with its marks, or one emoji."""

    level: int
    pieces: list[tuple[Optional[str], str]]
    width: float
    space: bool = False
    may_break_after: bool = False



class UnicodeFont(TTFont):
    """A TrueType font that can draw any of its glyphs as a stand-in for given characters."""

    def __init__(self, name: str, filename: str) -> None:
        super().__init__(name, filename)
        self.coverage = frozenset(self.face.charToGlyph)
        self.meaning: dict[int, str] = {}
        self._aliases: dict[tuple[int, str, Optional[float]], str] = {}

    def alias(self, glyph: int, text: str, width: Optional[float] = None) -> str:
        """A character that draws `glyph` and copies as `text`. `width` (in thousandths of the font
        size) replaces how far the next character is moved on."""
        key = (glyph, text, width)
        found = self._aliases.get(key)
        if found is None:
            code = _ALIAS_FIRST + len(self._aliases)
            if code > _ALIAS_LAST:
                raise ValueError("too many different emoji in one export")
            same = self.face.glyphToChar.get(glyph)
            self.face.charWidths[code] = (
                width if width is not None else self.face.charWidths[same[0]] if same else self.glyph_width(glyph))
            self.face.charToGlyph[code] = glyph
            self.meaning[code] = text
            found = self._aliases[key] = chr(code)
        return found

    def glyph_width(self, glyph: int) -> float:
        tables = self._tables()
        hhea, hmtx, head = tables["hhea"], tables["hmtx"], tables["head"]
        count = struct.unpack(">H", hhea[34:36])[0]
        at = min(glyph, count - 1) * 4
        return struct.unpack(">H", hmtx[at:at + 2])[0] * 1000 / struct.unpack(">H", head[18:20])[0]

    def _tables(self) -> dict[str, bytes]:
        if not hasattr(self, "_table_data"):
            data = memoryview(Path(self.face.filename).read_bytes())
            # A .ttc holds several fonts and starts with where each begins; ReportLab uses the first.
            start = struct.unpack(">I", data[12:16])[0] if data[:4] == b"ttcf" else 0
            count = struct.unpack(">H", data[start + 4:start + 6])[0]
            self._table_data = {}
            for i in range(count):
                tag, _, offset, length = struct.unpack(">4sIII", data[start + 12 + 16 * i:start + 28 + 16 * i])
                if tag in (b"GSUB", b"hhea", b"hmtx", b"head", b"loca", b"glyf"):
                    self._table_data[tag.decode()] = data[offset:offset + length]
        return self._table_data

    def glyph_middle(self, glyph: int) -> Optional[float]:
        """The middle of a glyph's drawing, in thousandths of the font size; None if it draws nothing."""
        try:
            tables = self._tables()
            units, long_offsets = struct.unpack(">H", tables["head"][18:20])[0], struct.unpack(">h", tables["head"][50:52])[0]
            if long_offsets:
                start, end = struct.unpack(">II", tables["loca"][4 * glyph:4 * glyph + 8])
            else:
                start, end = (2 * x for x in struct.unpack(">HH", tables["loca"][2 * glyph:2 * glyph + 4]))
            if start == end:
                return None
            left, _, right = struct.unpack(">hhh", tables["glyf"][start + 2:start + 8])
            return (left + right) / 2 * 1000 / units
        except (KeyError, struct.error):
            return None

    def ligatures(self) -> dict[tuple[int, ...], int]:
        """Glyph sequences the font draws as one picture (GSUB lookup type 4)."""
        try:
            return _read_ligatures(self._tables()["GSUB"])
        except (KeyError, struct.error, IndexError):
            return {}

    def addObjects(self, doc) -> None:
        subsets = [list(s) for s in self.state[doc].subsets] if doc in self.state else []
        super().addObjects(doc)
        prefix = "toUnicodeCMap:"
        streams = {k: v for k, v in doc.idToObject.items() if isinstance(k, str) and k.startswith(prefix)}
        fonts = doc.idToObject["BasicFonts"].dict
        for n, subset in enumerate(subsets):
            for font in fonts.values():
                if getattr(font, "__Comment__", "") == f"Font {self.fontName} subset {n}":
                    streams[prefix + font.BaseFont].content = self._to_unicode(font.BaseFont, subset)

    def _to_unicode(self, name: str, subset: list[int]) -> str:
        def target(code: int) -> str:
            return self.meaning.get(code, chr(code)).encode("utf-16-be", "replace").hex().upper()

        entries = [f"<{i:02X}> <{target(code)}>" for i, code in enumerate(subset)]
        blocks = [entries[i:i + 100] for i in range(0, len(entries), 100)]  # the format's limit per block
        return "\n".join([
            "/CIDInit /ProcSet findresource begin", "12 dict begin", "begincmap",
            "/CIDSystemInfo", f"<< /Registry ({name})", f"/Ordering ({name})", "/Supplement 0", ">> def",
            f"/CMapName /{name} def", "/CMapType 2 def",
            "1 begincodespacerange", "<00> <FF>", "endcodespacerange",
            *(line for b in blocks for line in (f"{len(b)} beginbfchar", *b, "endbfchar")),
            "endcmap", "CMapName currentdict /CMap defineresource pop", "end", "end"])


def _read_ligatures(gsub: bytes) -> dict[tuple[int, ...], int]:
    def u16(at: int) -> int:
        return struct.unpack(">H", gsub[at:at + 2])[0]

    def covered(at: int) -> list[int]:
        if u16(at) == 1:
            return [u16(at + 4 + 2 * i) for i in range(u16(at + 2))]
        out: list[int] = []
        for i in range(u16(at + 2)):
            out += range(u16(at + 4 + 6 * i), u16(at + 6 + 6 * i) + 1)
        return out

    found: dict[tuple[int, ...], int] = {}
    lookups = u16(8)
    for i in range(u16(lookups)):
        lookup = lookups + u16(lookups + 2 + 2 * i)
        for j in range(u16(lookup + 4)):
            table, kind = lookup + u16(lookup + 6 + 2 * j), u16(lookup)
            if kind == 7:  # extension: the real table is further away
                kind, table = u16(table + 2), table + struct.unpack(">I", gsub[table + 4:table + 8])[0]
            if kind != 4:
                continue
            for first, k in zip(covered(table + u16(table + 2)), range(u16(table + 4))):
                group = table + u16(table + 6 + 2 * k)
                for m in range(u16(group)):
                    lig = group + u16(group + 2 + 2 * m)
                    rest = [u16(lig + 4 + 2 * x) for x in range(u16(lig + 2) - 1)]
                    found.setdefault((first, *rest), u16(lig))
    return found


def _is_invisible(ch: str) -> bool:
    """Characters that draw nothing by nature: joiners, direction marks, variation selectors."""
    return "\ufe00" <= ch <= "\ufe0f" or "\U000E0100" <= ch <= "\U000E01EF" or unicodedata.category(ch) == "Cf"


class Fonts:
    _instance: Optional["Fonts"] = None

    def __init__(self) -> None:
        # Raises when the person stopped the export. One message can take long to lay out.
        self.check_stop: Callable[[], None] = lambda: None
        self.regular_font = self._register("GMRegular", _REGULAR_CANDIDATES)
        bold = self._register("GMBold", _BOLD_CANDIDATES)
        self.regular = self.regular_font.fontName if self.regular_font else "Helvetica"
        self.bold = bold.fontName if bold else self.regular if self.regular_font else "Helvetica-Bold"
        self.coverage = self.regular_font.coverage if self.regular_font else frozenset(range(32, 256))
        self.emoji_font = self._register("GMEmoji", _EMOJI_CANDIDATES)
        self.fallbacks = [f for f in [self.emoji_font] if f]
        self._unopened = [(f"GMFallback{i}", path) for i, path in enumerate(_FALLBACK_CANDIDATES)]
        self._font_of: dict[int, Optional[UnicodeFont]] = {}
        self._pictures = self._faithful_pictures() if self.emoji_font else {}
        self.start_document()

    def start_document(self) -> None:
        """Forget what the last document couldn't show."""
        # Set when something was drawn differently from how a phone shows it; the page then says so.
        self.substituted = False
        self.undrawn: Counter = Counter()  # characters no font here has, by how often they were drawn
        self.unshaped: set[str] = set()  # scripts whose letters are drawn one by one

    @classmethod
    def get(cls) -> "Fonts":
        if cls._instance is None:
            cls._instance = Fonts()
        return cls._instance

    @staticmethod
    def _register(name: str, candidates: list[Path]) -> Optional[UnicodeFont]:
        for path in candidates:
            try:
                if path.exists():
                    if name not in pdfmetrics.getRegisteredFontNames():
                        pdfmetrics.registerFont(UnicodeFont(name, str(path)))
                    return pdfmetrics.getFont(name)  # the one drawing by name uses; it holds the aliases
            except Exception:
                continue
        return None

    def _faithful_pictures(self) -> dict[tuple[int, ...], int]:
        """Sequences (without style marks and skin tones) that have a picture no other emoji shares.

        The font draws, for example, a man and a woman at a laptop with the same picture. Using it
        would lose which one was sent, so shared pictures are left out."""
        cmap = self.emoji_font.face.charToGlyph
        ignored = {cmap[c] for c in (0xFE0E, 0xFE0F, *range(0x1F3FB, 0x1F400)) if c in cmap}
        single = {glyph for code, glyph in cmap.items() if not 0xE000 <= code <= 0xF8FF and code < 0xF0000}
        meanings: dict[int, set[tuple[int, ...]]] = {}
        for sequence, glyph in self.emoji_font.ligatures().items():
            bare = tuple(g for g in sequence if g not in ignored)
            if len(bare) > 1:
                meanings.setdefault(glyph, set()).add(bare)
        joiner = cmap.get(0x200D)
        pictures: dict[tuple[int, ...], int] = {}
        for glyph, sequences in meanings.items():
            # The font also lists joined emoji back to front, for right-to-left text: same emoji.
            different = {min(s, s[::-1]) if joiner in s else s for s in sequences}
            if len(different) == 1 and glyph not in single:
                pictures.update((s, glyph) for s in sequences)
        return pictures

    # ---- text to runs -------------------------------------------------------------------------

    def runs(self, text: str) -> list[tuple[Optional[str], str]]:
        """[(font name or None for the surrounding font, characters to draw)]."""
        if not _NOT_ASCII_SAFE.search(text):
            return [(None, text)] if text else []
        out: list[tuple[Optional[str], list[str]]] = []  # joined at the end: a text can have a million characters
        added = 0

        def add(font: Optional[UnicodeFont], chars: str) -> None:
            nonlocal added
            added += 1
            if added % 10_000 == 0:
                self.check_stop()
            name = font.fontName if font else None
            if out and out[-1][0] == name:
                out[-1][1].append(chars)
            else:
                out.append((name, [chars]))

        at = 0
        for match in _EMOJI.finditer(text):
            pieces = self._emoji(match.group())
            if pieces is None:
                continue
            for ch in text[at:match.start()]:
                add(*self._char(ch))
            for font, chars in pieces:
                add(font, chars)
            at = match.end()
        for ch in text[at:]:
            add(*self._char(ch))
        return [(name, "".join(chars)) for name, chars in out]

    def original(self, runs: list[tuple[Optional[str], str]]) -> str:
        """The text the runs stand for: what copying them out of the PDF gives."""
        out = []
        for name, chars in runs:
            font = pdfmetrics.getFont(name) if name else None
            out += [font.meaning.get(ord(c), c) if font else c for c in chars]
        return "".join(out)

    def _emoji(self, cluster: str) -> Optional[list[tuple[Optional[UnicodeFont], str]]]:
        """Draw one emoji, or None when it isn't one this font knows (then it is ordinary text)."""
        font = self.emoji_font
        if font is None:
            return None
        cmap = font.face.charToGlyph
        # Split into (base characters, trailing marks) so every mark is kept in the text layer.
        bare = [c for c in cluster if c not in (_TEXT_STYLE, _EMOJI_STYLE) and not "\U0001F3FB" <= c <= "\U0001F3FF"]
        if any(ord(c) not in font.coverage for c in bare):
            return None
        # A skin tone with nothing before it leaves `bare` empty. It is drawn as its square below.
        if cluster[-1] == _TEXT_STYLE and bare and ord(bare[0]) in self.coverage:
            return [(self.regular_font, self.regular_font.alias(self.regular_font.face.charToGlyph[ord(bare[0])], cluster))] \
                if self.regular_font else None
        tones = [i for i, c in enumerate(cluster) if "\U0001F3FB" <= c <= "\U0001F3FF"]
        self.substituted = self.substituted or bool(tones)
        glyphs = tuple(cmap[ord(c)] for c in bare)
        picture = glyphs[0] if len(glyphs) == 1 else self._pictures.get(glyphs)
        if picture is not None:
            # The picture stands for everything up to the first skin tone, each square for the rest.
            cuts = [*tones, len(cluster)]
            out = [(font, font.alias(picture, cluster[:cuts[0]]))]
            for start, end in zip(cuts, cuts[1:]):
                out.append((font, font.alias(cmap[ord(cluster[start])], cluster[start:end])))
            return out
        # No faithful picture: the parts, with a visible plus where they are joined.
        self.substituted = True
        out = []
        if _ZWJ in cluster:
            for n, part in enumerate(cluster.split(_ZWJ)):
                if n:
                    out.append(self._joiner())
                out += self._emoji(part) if len(part) > 1 else [(font, part)]
            return out
        for c in cluster:
            if ord(c) in font.coverage and c not in (_TEXT_STYLE, _EMOJI_STYLE) and not "\U000E0020" <= c <= "\U000E007F":
                out.append((font, c))
            elif out:
                previous = out.pop()[1]
                meaning = font.meaning.get(ord(previous), previous)
                out.append((font, font.alias(cmap[ord(previous)], meaning + c)))
        return out

    def _fallback(self, code: int) -> Optional[UnicodeFont]:
        """The first other font that has this character."""
        if code not in self._font_of:
            found = next((f for f in self.fallbacks if code in f.coverage), None)
            while found is None and self._unopened:
                font = self._register(self._unopened[0][0], [self._unopened.pop(0)[1]])
                if font:
                    self.fallbacks.append(font)
                    found = font if code in font.coverage else None
            self._font_of[code] = found
        return self._font_of[code]

    def _take_note(self, text: str) -> None:
        if text.isascii():
            return
        self.unshaped |= bidi.unshaped_scripts(text)
        for n, ch in enumerate(text):
            if n % 10_000 == 0:
                self.check_stop()
            code = ord(ch)
            if not (code < 0x20 or code in self.coverage or _is_invisible(ch) or ch in (bidi.ISOLATE, bidi.END_ISOLATE)
                    or self._fallback(code)):
                self.undrawn[ch] += 1

    # ---- right-to-left text ---------------------------------------------------------------------

    def _units(self, line: str, size: float, base: Optional[int], font_name: str) -> list[_Unit]:
        """One paragraph (no line breaks) in the order it is stored."""
        mixed = bidi.needs_bidi(line)
        levels = bidi.levels(line, base) if mixed else [0] * len(line)
        shapes = bidi.arabic_forms(line) if mixed else {}
        emoji = {}
        for match in _EMOJI.finditer(line):
            pieces = self._emoji(match.group())
            if pieces is not None:
                emoji[match.start()] = (match.end(), pieces)
        units: list[_Unit] = []

        def add(level: int, pieces: list[tuple[Optional[UnicodeFont], str]], **kw) -> None:
            named = [(f.fontName if f else None, chars.replace(" ", "\u00a0")) for f, chars in pieces]
            width = sum(pdfmetrics.stringWidth(chars, name or font_name, size) for name, chars in named)
            units.append(_Unit(level, named, width, **kw))

        at = 0
        while at < len(line):
            if len(units) % 10_000 == 0:
                self.check_stop()
            ch, level = line[at], levels[at]
            if at in emoji:
                at, pieces = emoji[at]
                add(level, pieces, may_break_after=True)
                continue
            if ch in (bidi.ISOLATE, bidi.END_ISOLATE):
                at += 1
                continue
            if ch in " \t":
                add(level, [self._space(ch)], space=True, may_break_after=True)
                at += 1
                continue
            if _is_invisible(ch):  # nothing before it to belong to
                add(level, [self._space(ch, 0)], space=True)
                at += 1
                continue
            glyph, count = shapes.get(at, (ch, 1))
            end = at + count
            stands_for = line[at:end]
            if glyph != ch and not self._has(glyph):
                self.unshaped.add("Arabic")
                glyph = stands_for
            elif glyph == ch and level % 2:
                glyph = bidi.mirrored(ch)
                if not self._has(glyph):
                    glyph = ch
            marks = end
            while marks < len(line) and marks not in emoji and (
                    unicodedata.category(line[marks]) in ("Mn", "Me") or _is_invisible(line[marks])):
                marks += 1
            add(level, self._with_marks(glyph, stands_for, line[end:marks]),
                may_break_after=ch == "-" or unicodedata.east_asian_width(ch) in "WF")
            at = marks
        return units

    def _has(self, chars: str) -> bool:
        return all(ord(c) in self.coverage or self._fallback(ord(c)) for c in chars)

    def _space(self, ch: str, width: Optional[float] = None) -> tuple[Optional[UnicodeFont], str]:
        """A space the paragraph can't break at or fold, which still copies as a space."""
        font = self.regular_font
        if font is None:
            return None, "\u00a0" if width is None else ""
        if ch == "\t":
            width = 4 * font.face.charWidths[0x20] if width is None else width
        return font, font.alias(font.face.charToGlyph[0x20], ch, width)

    def _with_marks(self, glyph: str, stands_for: str, marks: str) -> list[tuple[Optional[UnicodeFont], str]]:
        """A character, drawn as `glyph`, with the marks above and below it in the middle of it."""
        if glyph != stands_for or marks:
            pieces = []
            font, chars = self._char(glyph) if len(glyph) == 1 else (None, glyph)
            font = font or self.regular_font
            if font is None or len(chars) != 1 or len(glyph) != 1 or ord(chars) not in font.face.charToGlyph:
                return [self._char(c) for c in glyph + marks]
            number = font.face.charToGlyph[ord(chars)]
            whole = font.face.charWidths[ord(chars)]
            meaning = font.meaning.get(ord(chars), chars) if glyph == stands_for else stands_for
            middle = font.glyph_middle(number)
            placed = []
            for mark in marks:
                if _is_invisible(mark):
                    if self.regular_font:
                        placed.append((0.0, self.regular_font, self.regular_font.face.charToGlyph[0x20], mark))
                    continue
                mark_font, mark_char = self._char(mark)
                mark_font = mark_font or self.regular_font
                if len(mark_char) != 1 or mark_font is None:
                    pieces.append((mark_font, mark_char))
                    continue
                mark_number = mark_font.face.charToGlyph.get(ord(mark_char), 0)
                own = mark_font.glyph_middle(mark_number)
                shift = min(max(middle - own, 0.0), whole) if middle is not None and own is not None else whole
                placed.append((shift, mark_font, mark_number, mark))
            # Each piece moves on by the distance to the next one, so all of them end where the
            # character alone would. That needs them from left to right, but the order in which they
            # were written is part of the text. So each piece copies as the mark whose turn it is there.
            written = [p[3] for p in placed]
            placed.sort(key=lambda p: p[0])
            stops = [p[0] for p in placed] + [whole]
            out: list[tuple[Optional[UnicodeFont], str]] = [(font, font.alias(number, meaning, round(stops[0], 2)))]
            for n, ((shift, mark_font, mark_number, _), mark) in enumerate(zip(placed, written)):
                out.append((mark_font, mark_font.alias(mark_number, mark, round(stops[n + 1] - shift, 2))))
            return out + pieces
        return [self._char(glyph)]

    def _drawn_lines(self, line: str, size: float, base: Optional[int], font_name: str,
                     max_width: Optional[float]) -> list[list[tuple[Optional[str], str]]]:
        """One paragraph as lines of (font, characters) from left to right, broken at `max_width`."""
        units = self._units(line, size, base, font_name)
        if base is None:
            base = bidi.base_level(line)
        lines: list[list[_Unit]] = [[]]
        used, can_break = 0.0, 0
        for n, unit in enumerate(units):
            if n % 10_000 == 0:
                self.check_stop()
            current = lines[-1]
            if max_width is not None and current and not unit.space and used + unit.width > max_width:
                cut = can_break or len(current)
                lines.append(current[cut:])
                del current[cut:]
                current = lines[-1]
                used, can_break = sum(u.width for u in current), 0
            current.append(unit)
            used += unit.width
            if unit.may_break_after:
                can_break = len(current)
        out = []
        for n, current in enumerate(lines):
            text_end = len(current)
            while text_end and current[text_end - 1].space:
                text_end -= 1
            if n < len(lines) - 1:  # the spaces a line was broken at take no room
                for unit in current[text_end:]:
                    font, chars = self._space(" ", 0)
                    unit.pieces = [(font.fontName if font else None, chars)]
            runs: list[tuple[Optional[str], list[str]]] = []
            for i in bidi.visual_order([u.level for u in current], text_end, base):
                for name, chars in current[i].pieces:
                    if runs and runs[-1][0] == name:
                        runs[-1][1].append(chars)
                    elif chars:
                        runs.append((name, [chars]))
            out.append([(name, "".join(chars)) for name, chars in runs])
        return out

    def _joiner(self) -> tuple[Optional[UnicodeFont], str]:
        if self.regular_font and ord("+") in self.coverage:
            return self.regular_font, self.regular_font.alias(self.regular_font.face.charToGlyph[ord("+")], _ZWJ)
        return None, "+"

    def _char(self, ch: str) -> tuple[Optional[UnicodeFont], str]:
        code = ord(ch)
        if ch in "\n\t" or code in self.coverage:
            return None, ch
        font = self._fallback(code)
        if font:
            return font, ch
        if self.regular_font is None:
            self.substituted = True
            return None, f"[U+{code:04X}]"
        if _is_invisible(ch):
            # Invisible by nature: draw nothing, keep it in the text layer.
            return self.regular_font, self.regular_font.alias(self.regular_font.face.charToGlyph[0x20], ch)
        self.substituted = True
        name = unicodedata.name(ch, "") if unicodedata.category(ch).startswith("S") else ""
        if name:
            return None, f"[{name.lower()}]"
        return self.regular_font, self.regular_font.alias(0, ch)  # glyph 0 is the font's "missing" box

    # ---- lines --------------------------------------------------------------------------------

    def note(self, text: str) -> None:
        """Look for what this document can't show as a phone does. Asked once for every text in it,
        before any is drawn, so that the first page can already say so."""
        if text.isascii():
            return
        self._take_note(text)
        for paragraph in text.split("\n"):
            if bidi.needs_bidi(paragraph):
                self._units(paragraph, 10, None, self.regular)
            else:
                self.runs(bidi.without_marks(paragraph))

    def wrap(self, text: str, size: float, width: float, base: Optional[int] = None, bold: bool = False) -> list[Line]:
        """`text` in lines no wider than `width`. `base` is the direction of the whole (0 for our own
        sentences); without it each paragraph's own first letters decide."""
        name = self.bold if bold else self.regular
        out: list[Line] = []
        for paragraph in text.split("\n"):
            if paragraph.isascii():
                out += self._wrap_plain(paragraph.expandtabs(4), size, width, name)
                continue
            rtl = bidi.needs_bidi(paragraph) and bool(bidi.base_level(paragraph) if base is None else base)
            for n, runs in enumerate(self._drawn_lines(paragraph, size, base, name, width)):
                if n % 200 == 0:
                    self.check_stop()
                out.append(Line(runs, sum(self._advance(chars, font or name, size) for font, chars in runs), rtl))
        return out

    @staticmethod
    @lru_cache(maxsize=20_000)
    def _advance(chars: str, font: str, size: float) -> float:
        return pdfmetrics.stringWidth(chars, font, size)

    def _wrap_plain(self, text: str, size: float, width: float, name: str) -> list[Line]:
        """Without characters that need another font, order or position: most messages, and much faster."""
        whole = pdfmetrics.stringWidth(text, name, size)
        if whole <= width:
            return [Line([(None, text)] if text else [], whole)]
        out: list[Line] = []
        line, used, gap = "", 0.0, ""
        for n, found in enumerate(re.finditer(r" +|[^ ]+", text)):
            word = found[0]
            if n % 2000 == 0:
                self.check_stop()
            if word[0] == " ":
                gap = word
                continue
            space, wide = self._advance(gap, name, size) if gap else 0.0, self._advance(word, name, size)
            if line and used + space + wide > width:
                out.append(Line([(None, line)], used))
                line, used, gap, space = "", 0.0, "", 0.0
            line, used, gap = line + gap + word, used + space + wide, ""
            if used > width:  # one word wider than a line, such as a link
                start, used = 0, 0.0
                for at, ch in enumerate(line):
                    wide = self._advance(ch, name, size)
                    if used + wide > width and at > start:
                        out.append(Line([(None, line[start:at])], used))
                        start, used = at, 0.0
                        if len(out) % 500 == 0:
                            self.check_stop()
                    used += wide
                line = line[start:]
        if line or not out:
            out.append(Line([(None, line)], used))
        return out

    def fit(self, text: str, size: float, width: float, bold: bool = False) -> Line:
        """One line of our own, ending in an ellipsis if it doesn't fit."""
        text = " ".join(text.split("\n"))
        line, *more = self.wrap(text, size, 1e6, base=0, bold=bold)
        if line.width <= width:
            return line
        low, high = 0, len(text)  # how many characters fit
        while low < high:
            middle = (low + high + 1) // 2
            if self.wrap(text[:middle] + "…", size, 1e6, base=0, bold=bold)[0].width <= width:
                low = middle
            else:
                high = middle - 1
        return self.wrap(text[:low].rstrip() + "…", size, 1e6, base=0, bold=bold)[0]

    def draw(self, canvas, x: float, y: float, lines: list[Line], size: float, leading: float, width: float = 0.0,
             align: str = "left", bold: bool = False) -> None:
        """Draw lines downwards; `y` is the baseline of the first. Lines that read from right to left
        go to the right edge of `width`."""
        name = self.bold if bold else self.regular
        text = canvas.beginText()
        for n, line in enumerate(lines):
            if not line.runs:
                continue
            room = width - line.width
            shift = 0.0 if align == "left" and not line.rtl or not width else room / 2 if align == "center" else room
            text.setTextOrigin(x + shift, y - n * leading)
            for font, chars in line.runs:
                text.setFont(font or name, size, leading)
                text.textOut(chars)
        canvas.drawText(text)
