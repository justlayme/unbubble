"""Pieces of a page (text, bubbles, photos) and the `Pager` that fills columns and pages with them.

A piece has a `height`, draws itself with `draw(canvas, fonts, x, top, width)` and may `split` at a
height into the part that fits and the rest. Pieces are placed as they are made and then forgotten,
so a conversation of any length needs the same memory.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable, Optional

from reportlab.lib import colors

from .pdf_text import Fonts, Line


@dataclass(frozen=True)
class Palette:
    text: colors.Color
    quiet: colors.Color  # small print
    rule: colors.Color
    mine: Optional[colors.Color]  # fill of a bubble; None leaves it empty
    mine_sms: Optional[colors.Color]
    mine_text: colors.Color
    theirs: Optional[colors.Color]
    mine_edge: tuple[colors.Color, float]
    theirs_edge: tuple[colors.Color, float]


INK, GRAPHITE, HAZE, SILVER = (colors.HexColor(x) for x in ("#16181D", "#4A505A", "#B9BEC6", "#F1F2F4"))
BLUE, GREEN = colors.HexColor("#0B5FCC"), colors.HexColor("#1D7A3A")  # white text on either has a contrast above 5 to 1
PALETTES = {
    "ink": Palette(INK, GRAPHITE, HAZE, INK, INK, colors.white, SILVER, (INK, 0.6), (HAZE, 0.6)),
    "color": Palette(INK, GRAPHITE, HAZE, BLUE, GREEN, colors.white, SILVER, (BLUE, 0), (HAZE, 0.6)),
    # Nothing but black lines and black text: it survives a fax and a photocopy of a photocopy. The
    # two sides differ by a heavy and a fine outline, besides their place and their names.
    "black_and_white": Palette(colors.black, colors.black, colors.black, None, None, colors.black, None,
                               (colors.black, 1.6), (colors.black, 0.5)),
}


@dataclass
class Text:
    lines: list[Line]
    size: float
    leading: float
    color: colors.Color
    align: str = "left"
    bold: bool = False
    indent: float = 0.0  # from the left edge of the column
    before: float = 0.0  # space above
    right: Optional[Line] = None  # small print at the right end of the first line, such as the time
    left: Optional[Line] = None  # and in the margin made by `indent`, such as the number
    side_size: float = 0.0
    side_color: Optional[colors.Color] = None
    link: Optional[str] = None  # where a click on it goes

    @property
    def height(self) -> float:
        return self.before + len(self.lines) * self.leading

    def split(self, room: float) -> Optional[tuple["Text", "Text"]]:
        fit = _lines_that_fit(len(self.lines), room - self.before, self.leading)
        if not fit:
            return None
        return replace(self, lines=self.lines[:fit]), replace(self, lines=self.lines[fit:], before=0.0, right=None, left=None)

    def draw(self, canvas, fonts: Fonts, x: float, top: float, width: float) -> None:
        base = top - self.before - self.leading + (self.leading - self.size) / 2 + self.size * 0.2
        # In the order it is read, which is also the order in which a PDF reader copies it.
        if self.left:
            canvas.setFillColor(self.side_color or self.color)
            fonts.draw(canvas, x, base, [self.left], self.side_size, self.leading)
        canvas.setFillColor(self.color)
        fonts.draw(canvas, x + self.indent, base, self.lines, self.size, self.leading, width - self.indent, self.align, self.bold)
        if self.right:
            canvas.setFillColor(self.side_color or self.color)
            fonts.draw(canvas, x + width - self.right.width, base, [self.right], self.side_size, self.leading)
        if self.link:
            canvas.linkRect("", self.link, (x + self.indent, top - self.height, x + width, top - self.before), relative=1)


def _lines_that_fit(count: int, room: float, leading: float) -> int:
    """How many lines go on this page so that no line is left alone on either side; 0 for none."""
    fit = min(count, int((room + 0.01) / leading))
    if fit == count - 1:
        fit -= 1
    return fit if fit >= min(2, count) else 0


@dataclass
class Bubble:
    lines: list[tuple[Line, bool]]  # (line, whether it is bold)
    size: float
    leading: float
    mine: bool
    width: float
    color: colors.Color
    fill: Optional[colors.Color]
    edge: tuple[colors.Color, float]
    before: float = 0.0

    PAD_X, PAD_TOP, PAD_BOTTOM, RADIUS = 10, 5, 6, 9

    @property
    def height(self) -> float:
        return self.before + len(self.lines) * self.leading + self.PAD_TOP + self.PAD_BOTTOM

    def split(self, room: float) -> Optional[tuple["Bubble", "Bubble"]]:
        fit = _lines_that_fit(len(self.lines), room - self.before - self.PAD_TOP - self.PAD_BOTTOM, self.leading)
        return (replace(self, lines=self.lines[:fit]), replace(self, lines=self.lines[fit:], before=0.0)) if fit else None

    def draw(self, canvas, fonts: Fonts, x: float, top: float, width: float) -> None:
        left = x + width - self.width if self.mine else x
        height = self.height - self.before
        color, line = self.edge
        canvas.setLineWidth(line)
        canvas.setStrokeColor(color)
        if self.fill:
            canvas.setFillColor(self.fill)
        inset = line / 2  # a heavy outline stays inside the bubble's place
        canvas.roundRect(left + inset, top - self.before - height + inset, self.width - line, height - line,
                         min(self.RADIUS, height / 2 - 1), stroke=int(line > 0), fill=int(self.fill is not None))
        canvas.setFillColor(self.color)
        base = top - self.before - self.PAD_TOP - self.leading + (self.leading - self.size) / 2 + self.size * 0.2
        n = 0
        while n < len(self.lines):
            bold, end = self.lines[n][1], n
            while end < len(self.lines) and self.lines[end][1] == bold:
                end += 1
            fonts.draw(canvas, left + self.PAD_X, base - n * self.leading, [line for line, _ in self.lines[n:end]], self.size, self.leading,
                       self.width - 2 * self.PAD_X, bold=bold)
            n = end


@dataclass
class Photo:
    path: Path
    width: float
    tall: float
    mine: bool = False
    indent: float = 0.0
    before: float = 3.0
    after: float = 3.0
    center: bool = False
    key: Optional[str] = None  # a name others can link to
    link: Optional[str] = None
    border: Optional[colors.Color] = None

    @property
    def height(self) -> float:
        return self.before + self.tall + self.after

    def split(self, room: float) -> None:
        return None

    def draw(self, canvas, fonts: Fonts, x: float, top: float, width: float) -> None:
        left = x + (width - self.width) / 2 if self.center else x + width - self.width if self.mine else x + self.indent
        bottom = top - self.before - self.tall
        canvas.drawImage(str(self.path), left, bottom, self.width, self.tall)
        if self.border:
            canvas.setStrokeColor(self.border)
            canvas.setLineWidth(0.4)
            canvas.rect(left, bottom, self.width, self.tall, stroke=1, fill=0)
        if self.key:
            canvas.bookmarkPage(self.key, fit="XYZ", left=0, top=top, zoom=0)
        if self.link:
            canvas.linkRect("", self.link, (left, bottom, left + self.width, bottom + self.tall), relative=1)


@dataclass
class Rule:
    color: colors.Color
    before: float = 4.0
    after: float = 4.0
    thickness: float = 0.4

    @property
    def height(self) -> float:
        return self.before + self.after

    def split(self, room: float) -> None:
        return None

    def draw(self, canvas, fonts: Fonts, x: float, top: float, width: float) -> None:
        canvas.setStrokeColor(self.color)
        canvas.setLineWidth(self.thickness)
        canvas.line(x, top - self.before, x + width, top - self.before)


@dataclass
class Gap:
    height: float

    def split(self, room: float) -> None:
        return None

    def draw(self, canvas, fonts: Fonts, x: float, top: float, width: float) -> None:
        pass


@dataclass
class Later:
    """Room for something that is only known when the file is finished."""

    height: float
    fill: Callable  # (canvas, fonts, x, top, width), drawn with its top left corner at (0, 0)

    def split(self, room: float) -> None:
        return None

    def draw(self, canvas, fonts: Fonts, x: float, top: float, width: float) -> None:
        canvas.later(x, top, lambda: self.fill(canvas, fonts, 0, 0, width))


@dataclass
class Mark:
    """A place for bookmarks and links; `note` is called when it is drawn."""

    key: str
    note: Callable[[], None] = field(default=lambda: None)
    height: float = 0.0

    def split(self, room: float) -> None:
        return None

    def draw(self, canvas, fonts: Fonts, x: float, top: float, width: float) -> None:
        canvas.bookmarkPage(self.key, fit="XYZ", left=0, top=top + 4, zoom=0)
        self.note()


def _start(pieces: list) -> float:
    """The least that goes on a page together: a name or a day is never left alone at its end, and the
    line under a photo stays with it."""
    height = 0.0
    for n, p in enumerate(pieces):
        if isinstance(p, Photo):
            return height + p.height + (pieces[n + 1].height if n + 1 < len(pieces) and isinstance(pieces[n + 1], Text) else 0)
        if isinstance(p, (Text, Bubble)) and (len(p.lines) > 2 or isinstance(p, Bubble)):
            return height + p.height - max(len(p.lines) - 2, 0) * p.leading
        height += p.height
    return height


class Pager:
    """Fills columns from top to bottom. `turn` is called when a page is full; it ends the page and
    may start another file."""

    COLUMN_GAP = 22.0

    def __init__(self, fonts: Fonts, left: float, bottom: float, width: float, height: float, columns: int,
                 turn: Callable[[], None]) -> None:
        self.fonts, self.left, self.bottom, self.frame, self.full, self.turn = fonts, left, bottom, width, height, turn
        self.columns = columns
        self.canvas = None
        self.reset(None)

    @property
    def width(self) -> float:
        return (self.frame - (self.columns - 1) * self.COLUMN_GAP) / self.columns

    def reset(self, canvas) -> None:
        """At the top of a new page."""
        self.canvas, self.column, self.top = canvas, 0, self.bottom + self.full
        self.y = self.top

    def set_columns(self, columns: int) -> None:
        """From here down, for the rest of this page and the next ones."""
        self.columns, self.column, self.top = columns, 0, self.y

    @property
    def height(self) -> float:
        """Of the columns on this page."""
        return self.top - self.bottom

    @property
    def room(self) -> float:
        return self.y - self.bottom

    @property
    def at_top(self) -> bool:
        return self.y >= self.top - 0.01

    def next_column(self) -> None:
        if self.column + 1 < self.columns:
            self.column += 1
            self.y = self.top
        else:
            self.turn()

    def _put(self, piece) -> None:
        if self.at_top and isinstance(piece, Gap):
            return
        piece.draw(self.canvas, self.fonts, self.left + self.column * (self.width + self.COLUMN_GAP), self.y, self.width)
        self.y -= piece.height

    def fits(self, pieces: list) -> bool:
        """Whether they can start here, rather than at the top of the next column."""
        total = sum(p.height for p in pieces)
        if total <= self.room or self.at_top:
            return True
        return total > self.full * 0.5 and self.room >= min(_start(pieces), self.full * 0.9)

    def place(self, pieces: list, resumed: Optional[Callable[[], list]] = None) -> None:
        """Draw pieces that belong together: on one page when they fit on half of one, else from here
        on, over as many as it takes. `resumed` gives a line for the top of each page they continue on."""
        if not self.fits(pieces):
            self.next_column()
        todo = list(reversed(pieces))
        while todo:
            piece = todo.pop()
            if piece.height <= self.room + 0.01 or isinstance(piece, Gap):
                self._put(piece)
                continue
            parts = piece.split(self.room)
            if parts:
                self._put(parts[0])
                todo.append(parts[1])
            elif self.room > self.full - 40:
                self._put(piece)  # nothing gives it more room
                continue
            else:
                todo.append(piece)
            self.next_column()
            if resumed:
                for line in resumed():
                    self._put(line)
