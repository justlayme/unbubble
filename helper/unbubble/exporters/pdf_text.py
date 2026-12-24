"""Drawing any message text in a PDF without losing or changing a character.

ReportLab draws one glyph per code point, so on its own it splits joined emoji (a family becomes
three people) and writes a broken text layer for anything outside the basic plane. Two additions
fix that without new dependencies:

* `UnicodeFont` can draw a glyph under an alias and record the exact characters it stands for, so
  copying or searching the PDF gives the original text back.
* `Fonts.runs` finds whole emoji and looks up the font's own picture for the sequence (its GSUB
  ligatures). Where the font has no faithful picture it shows the difference instead of hiding it:
  the parts joined by a plus, skin tones as patterned squares, unknown characters as a box or a name.
"""

from __future__ import annotations

import os
import re
import struct
import unicodedata
from pathlib import Path
from typing import Optional
from xml.sax.saxutils import escape

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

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
_FALLBACK_CANDIDATES = [
    FONT_DIR / "NotoSansSymbols2-Regular.ttf",
    FONT_DIR / "NotoSansJP-Regular.ttf",
    Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf"),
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


class UnicodeFont(TTFont):
    """A TrueType font that can draw any of its glyphs as a stand-in for given characters."""

    def __init__(self, name: str, filename: str) -> None:
        super().__init__(name, filename)
        self.coverage = frozenset(self.face.charToGlyph)
        self.meaning: dict[int, str] = {}
        self._aliases: dict[tuple[int, str], str] = {}

    def alias(self, glyph: int, text: str) -> str:
        """A character that draws `glyph` and copies as `text`."""
        key = (glyph, text)
        found = self._aliases.get(key)
        if found is None:
            code = _ALIAS_FIRST + len(self._aliases)
            if code > _ALIAS_LAST:
                raise ValueError("too many different emoji in one export")
            same = self.face.glyphToChar.get(glyph)
            self.face.charWidths[code] = self.face.charWidths[same[0]] if same else self.glyph_width(glyph)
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
            data = Path(self.face.filename).read_bytes()
            count = struct.unpack(">H", data[4:6])[0]
            self._table_data = {}
            for i in range(count):
                tag, _, offset, length = struct.unpack(">4sIII", data[12 + 16 * i:28 + 16 * i])
                if tag in (b"GSUB", b"hhea", b"hmtx", b"head"):
                    self._table_data[tag.decode()] = data[offset:offset + length]
        return self._table_data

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


class Fonts:
    _instance: Optional["Fonts"] = None

    def __init__(self) -> None:
        self.regular_font = self._register("GMRegular", _REGULAR_CANDIDATES)
        bold = self._register("GMBold", _BOLD_CANDIDATES)
        self.regular = self.regular_font.fontName if self.regular_font else "Helvetica"
        self.bold = bold.fontName if bold else self.regular if self.regular_font else "Helvetica-Bold"
        self.coverage = self.regular_font.coverage if self.regular_font else frozenset(range(32, 256))
        self.emoji_font = self._register("GMEmoji", _EMOJI_CANDIDATES)
        self.fallbacks = [f for f in [self.emoji_font] if f]
        for i, path in enumerate(_FALLBACK_CANDIDATES):
            font = self._register(f"GMFallback{i}", [path])
            if font:
                self.fallbacks.append(font)
        self._pictures = self._faithful_pictures() if self.emoji_font else {}
        self._cache: dict[str, list[tuple[Optional[str], str]]] = {}
        # Set when something was drawn differently from how a phone shows it; the page then says so.
        self.substituted = False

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
        out: list[tuple[Optional[str], str]] = []

        def add(font: Optional[UnicodeFont], chars: str) -> None:
            name = font.fontName if font else None
            if out and out[-1][0] == name:
                out[-1] = (name, out[-1][1] + chars)
            else:
                out.append((name, chars))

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
        return out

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
        if cluster[-1] == _TEXT_STYLE and ord(bare[0]) in self.coverage:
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

    def _joiner(self) -> tuple[Optional[UnicodeFont], str]:
        if self.regular_font and ord("+") in self.coverage:
            return self.regular_font, self.regular_font.alias(self.regular_font.face.charToGlyph[ord("+")], _ZWJ)
        return None, "+"

    def _char(self, ch: str) -> tuple[Optional[UnicodeFont], str]:
        code = ord(ch)
        if ch in "\n\t" or code in self.coverage:
            return None, ch
        for font in self.fallbacks:
            if code in font.coverage:
                return font, ch
        if self.regular_font is None:
            self.substituted = True
            return None, f"[U+{code:04X}]"
        if ch in (_ZWJ, _TEXT_STYLE, _EMOJI_STYLE) or unicodedata.category(ch) == "Cf":
            # Invisible by nature: draw nothing, keep it in the text layer.
            return self.regular_font, self.regular_font.alias(self.regular_font.face.charToGlyph[0x20], ch)
        self.substituted = True
        name = unicodedata.name(ch, "") if unicodedata.category(ch).startswith("S") else ""
        if name:
            return None, f"[{name.lower()}]"
        return self.regular_font, self.regular_font.alias(0, ch)  # glyph 0 is the font's "missing" box

    # ---- drawing ------------------------------------------------------------------------------

    def markup(self, text: str) -> str:
        """Paragraph markup for `text`: escaped, with the right font around every character."""
        out: list[str] = []
        for font, chars in self.runs(text):
            chunk = escape(chars.replace("\t", "    "))
            # Paragraphs fold repeated spaces; no-break spaces keep them.
            chunk = re.sub(" {2,}", lambda m: "\u00a0" * (len(m.group()) - 1) + " ", chunk).replace("\n", "<br/>")
            out.append(f'<font name="{font}">{chunk}</font>' if font else chunk)
        return "".join(out)

    def width(self, text: str, size: float) -> float:
        """Width of the widest line."""
        widest = 0.0
        for line in text.split("\n"):
            widest = max(widest, sum(pdfmetrics.stringWidth(chars, font or self.regular, size) for font, chars in self.runs(line)))
        return widest

    def draw(self, canvas, x: float, y: float, text: str, size: float, max_width: float) -> None:
        """Draw one line, ending in an ellipsis if it doesn't fit."""
        if self.width(text, size) > max_width:
            while text and self.width(text + "…", size) > max_width:
                text = text[:-1]
            text += "…"
        for font, chars in self.runs(text):
            canvas.setFont(font or self.regular, size)
            canvas.drawString(x, y, chars)
            x += pdfmetrics.stringWidth(chars, font or self.regular, size)
