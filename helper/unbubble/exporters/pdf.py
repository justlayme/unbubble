"""PDFs for printing, for records and for court.

`Settings` has what can be chosen. `_Work` turns one conversation, or all of them, into one or more
files: `pdf_layout` places the pieces, `pdf_text` sets the text and keeps every character, and
`pdf_file` puts each page on the disk as soon as it is full.

The number beside a message is its `id` in the archive. For messages read from an iPhone that is the
number Messages itself gave the row. It is the `message_id` of the CSV, the `id` of the JSON and the
one a filter takes, so it means the same message in every format and every export of an archive.
"""

from __future__ import annotations

import math
import os
import shutil
import threading
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterator, Optional

from reportlab.lib.pagesizes import A4, LEGAL, LETTER, landscape

from .. import __version__, describe
from ..clock import MONTHS
from ..media import browser_image, is_image
from ..settings import Block, OptionsError, option
from ..windows_support import longpath, remove
from . import PDF_INDEX, Problem
from .bidi import isolated
from .jsoncsv import CsvSettings, Table, open_csv
from .pdf_file import DiskCanvas
from .pdf_layout import PALETTES, Bubble, Gap, Later, Line, Mark, Pager, Photo, Rule, Text
from .pdf_text import LEGEND, Fonts
from .registry import Exporter, register

INCH = 72.0
PAGE_SIZES = {"letter": LETTER, "a4": A4, "legal": LEGAL}
MB = 1_000_000
_GRIDS = {1: (1, 1), 2: (1, 2), 4: (2, 2), 6: (2, 3)}  # photos on a page of the appendix: across, down
_PHOTO_EDGE = {"inline": 900, "large": 1600, "appendix": 1600}  # pixels of the longer side

COURT = {
    "layout": "transcript", "colors": "black_and_white", "text_size": 12.0, "margin": 1.0, "front": "page", "names": "address",
    "message_time": "exact", "numbers": True, "receipts": True, "edits": True, "photos": "inline", "page_numbers": "of_total",
}


@dataclass(frozen=True)
class Settings(Block):
    PRESETS = {"standard": {}, "court": COURT}

    preset: str = option("standard", "What the settings you leave out start from. court: a numbered transcript in black and white with a "
                                     "cover page, larger text, and the full name, number, date, time and time zone on every message",
                         choices=("standard", "court"))
    # paper
    page_size: str = option("letter", "Paper size", choices=tuple(PAGE_SIZES))
    orientation: str = option("portrait", "Which way the page is turned", choices=("portrait", "landscape"))
    margin: float = option(0.7, "Empty edge around the text, in inches (an inch is 25.4 mm)", min=0.4, max=2.0)
    binding: float = option(0.0, "Extra room on the left for holes or a binding, in inches", min=0.0, max=1.0)
    columns: int = option(1, "Columns on a page; two save paper", choices=(1, 2))
    # look
    layout: str = option("bubbles", "Bubbles as on the phone, or a plain transcript with a number beside every message",
                         choices=("bubbles", "transcript"))
    colors: str = option("ink", "ink: dark and light bubbles. color: blue and green ones. black_and_white: only black lines and text on "
                                "white, with grey photos, for copying and faxing", choices=("ink", "color", "black_and_white"))
    text_size: float = option(10.5, "Size of the message text, in points", min=7.0, max=20.0)
    # every page
    header: str = option("", "Text at the top of every page, as given")
    footer: str = option("", "Text at the bottom of every page, as given")
    exhibit: str = option("", "A label at the top right of every page, such as Exhibit A")
    source_line: bool = option(True, "Say on every page which conversation it is, from which device, and when and with what it was exported")
    page_numbers: str = option("of_total", "Page 3 of 240, Page 3, or none", choices=("of_total", "plain", "none"))
    first_page: int = option(1, "Number of the first page of each file, for adding it to other pages", min=1, max=999_999)
    bates: bool = option(False, "Number every page of the whole export in one row, at the bottom right (Bates numbers)")
    bates_prefix: str = option("", "Before each Bates number, such as SMITH-")
    bates_start: int = option(1, "The first Bates number", min=0, max=999_999_999_999)
    bates_digits: int = option(6, "Digits of a Bates number, filled with zeros", min=1, max=12)
    # what is said
    front: str = option("heading", "Where people, numbers, dates, counts, device, time zone and filter are: above the first message, or on a "
                                   "cover page", choices=("heading", "page"))
    names: str = option("short", "short: names in groups, where the speaker changes. every: on every message. address: on every message, "
                                 "with the number or address it came from", choices=("short", "every", "address"))
    message_time: str = option("time", "On every message: the time under a heading for each day, the date and time, or exact: with seconds "
                                       "and the distance from UTC", choices=("time", "date", "exact"))
    numbers: bool = option(False, "The message number on every message, the same in every format. A transcript always has it")
    receipts: bool = option(False, "When a message was delivered and read, where Messages stored it")
    edits: bool = option(True, "The earlier wordings of edited messages")
    photos: str = option("inline", "Photos in their place, large, at the end with the number of their message, or left out",
                         choices=("inline", "large", "appendix", "none"))
    photos_per_page: int = option(2, "Photos on a page at the end", choices=tuple(_GRIDS))
    # files
    files: str = option("per_conversation", "One PDF for each conversation, or one with all of them", choices=("per_conversation", "combined"))
    by_month: bool = option(False, "A new file for each month of a conversation, in the export's time zone")
    max_pages: Optional[int] = option(None, "Start a new file before one has more pages than this", min=5, max=100_000)
    max_mb: Optional[float] = option(None, "Start a new file before one is larger than this many megabytes (1 MB is 1,000,000 bytes)",
                                     min=1.0, max=10_000.0)

    def check(self) -> None:
        if self.by_month and self.files == "combined":
            raise OptionsError("a new file for each month needs a PDF for each conversation (files: per_conversation)", "by_month")
        if len(str(self.bates_start)) > self.bates_digits:
            raise OptionsError(f"must fit in the {self.bates_digits} digits of a Bates number: choose more digits or a lower number", "bates_start")
        for name in ("header", "footer", "exhibit", "bates_prefix"):
            if any(c in getattr(self, name) for c in "\r\n"):
                raise OptionsError("must be one line", name)
        if len(self.exhibit) > 60 or len(self.bates_prefix) > 40:
            raise OptionsError("is too long for the edge of a page", "exhibit" if len(self.exhibit) > 60 else "bates_prefix")

    @property
    def numbered(self) -> bool:
        return self.numbers or self.layout == "transcript"

    @property
    def splits(self) -> bool:
        return self.by_month or self.max_pages is not None or self.max_mb is not None


_make = Settings.__init__


def _with_preset(self, *args, **given) -> None:
    """A preset only fills in what wasn't given, so what `to_dict` wrote reads back unchanged."""
    preset = given.get("preset", args[0] if args else "standard")
    _make(self, *args, **{**(Settings.PRESETS.get(preset, {}) if isinstance(preset, str) else {}), **given})


Settings.__init__ = _with_preset


# ---- the export ---------------------------------------------------------------------------------


@dataclass
class _Span:
    """The messages of one conversation in one file."""

    title: str
    page: int  # it starts on, as printed
    first: dict  # id and ts of its first and last message there
    last: dict
    messages: int = 0  # that start in it


@dataclass
class _Part:
    """One file, while and after it is written."""

    path: Path
    number: int
    month: Optional[str]  # "2024-03", when there is a file for each month
    pages: int = 0
    bates: tuple[str, str] = ("", "")
    goes_on: bool = False  # it starts with the rest of a message of the file before
    spans: dict[int, _Span] = field(default_factory=dict)  # by conversation
    closed_pages: int = 0  # with the appendix, once it is finished
    is_last: bool = False
    bytes: int = 0
    final: Optional[Path] = None


class _Bates:
    """One row of numbers over all files of an export."""

    def __init__(self, s: Settings) -> None:
        self.next, self.s = s.bates_start, s

    def take(self) -> str:
        self.next += 1
        return f"{self.s.bates_prefix}{self.next - 1:0{self.s.bates_digits}d}"


# Fonts are shared and remember what the document being made needed, so there is one PDF at a time.
_ONE_AT_A_TIME = threading.Lock()


class _Enough(Exception):
    """A preview has the pages it wants."""


def preview(ctx, settings: Settings, pages: int) -> dict:
    """See `exporters.preview_pdf`."""
    with _ONE_AT_A_TIME:
        combined = settings.files == "combined"
        fonts = Fonts.get()
        fonts.check_stop = ctx.check_stop
        work = _Work(ctx, ctx.root, ctx.root, "Preview", fonts, settings, _Bates(settings), ctx.threads if combined else ctx.threads[:1], pages)
        try:
            for t in work.conversations:
                work.conversation(t, lambda n: None)
            work.finish()
        except _Enough:
            work.stop_here()
        except BaseException:
            work.abandon()
            raise
        part = work.parts[0]
        return {"pdf": part.path.read_bytes(), "pages": part.pages, "conversation": None if work.combined else ctx.threads[0]["title"],
                "more": work.cut}


def write_pdfs(ctx, settings: Settings, progress) -> None:
    with _ONE_AT_A_TIME:
        _write_pdfs(ctx, settings, progress)


def _write_pdfs(ctx, settings: Settings, progress) -> None:
    out_dir = ctx.root / "PDF"
    out_dir.mkdir(parents=True, exist_ok=True)
    fonts, bates = Fonts.get(), _Bates(settings)
    fonts.check_stop = ctx.check_stop
    parts: list[_Part] = []
    total = max(sum(t["message_count"] for t in ctx.threads), 1)
    done = 0

    def step(t: dict) -> Callable[[int], None]:
        start = done
        return lambda n: progress((start + n) / total, f"Writing PDF · {t['title']}")

    with ctx.unfinished("pdf") as unfinished:
        if settings.files == "combined":
            name = ctx.thread_dirs[ctx.threads[0]["id"]] if len(ctx.threads) == 1 else "All conversations"
            parts = _write_combined_pdf(ctx, out_dir, unfinished, name, fonts, settings, bates, step)
        else:
            for t in ctx.threads:
                step(t)(0)
                first_bates, before = bates.next, len(parts)
                base = ctx.thread_dirs[t["id"]]

                def undo(first_bates: int = first_bates, before: int = before) -> None:
                    bates.next = first_bates
                    del parts[before:]
                    for partial in os.listdir(longpath(unfinished)):
                        remove(unfinished / partial)

                with ctx.conversation(t, "pdf", undo):
                    parts += _write_thread_pdf(ctx, t, out_dir, unfinished, base, fonts, settings, bates, step(t))
                done += t["message_count"]
    ctx.file_counts["pdf"] = len(parts)
    if (settings.bates or settings.splits) and parts:
        _write_index(ctx, parts, out_dir)


def _write_thread_pdf(ctx, t: dict, out_dir: Path, unfinished: Path, base: str, fonts: Fonts, s: Settings, bates: _Bates,
                      step: Callable[[int], None]) -> list[_Part]:
    work = _Work(ctx, out_dir, unfinished, base, fonts, s, bates, conversations=[t])
    try:
        work.conversation(t, step)
        work.finish()
        return work.put_in_place()
    except BaseException:
        work.abandon()
        raise


def _write_combined_pdf(ctx, out_dir: Path, unfinished: Path, base: str, fonts: Fonts, s: Settings, bates: _Bates, step) -> list[_Part]:
    """What was written of a conversation that fails stays, with a line that says that it isn't whole."""
    work = _Work(ctx, out_dir, unfinished, base, fonts, s, bates, conversations=ctx.threads)
    try:
        for t in ctx.threads:
            with ctx.conversation(t, "pdf", work.say_incomplete):
                work.conversation(t, step(t))
        work.finish()
        return work.put_in_place()
    except BaseException:
        work.abandon()
        raise


def _write_index(ctx, parts: list[_Part], out_dir: Path) -> None:
    """Which pages and messages are in which file: a row for each conversation in it."""
    with open_csv(out_dir / PDF_INDEX) as fh:
        table = Table(fh, CsvSettings(), ["file", "pages_in_file", "first_bates", "last_bates", "bytes", "conversation", "starts_on_page", "messages",
                        "first_message_id", "last_message_id", "first_time_local", "last_time_local", "time_zone"])
        for p in parts:
            for x in p.spans.values():
                table.row([
                    p.final.relative_to(out_dir).as_posix(), p.closed_pages, *p.bates, p.bytes, x.title, x.page, x.messages, x.first["id"],
                    x.last["id"], ctx.clock.iso(x.first["ts"]), ctx.clock.iso(x.last["ts"]), ctx.clock.zone_name])


def _limits(fonts: Fonts) -> list[str]:
    """Sentences on what the document being made doesn't show as a phone does."""
    out = []
    if fonts.unshaped:
        out.append(f"The {', '.join(sorted(fonts.unshaped))} writing is drawn letter by letter, without joining or "
                   "rearranging the letters as this writing needs. Every letter is there, but it doesn't look right.")
    if fonts.undrawn:
        n, different = sum(fonts.undrawn.values()), len(fonts.undrawn)
        out.append(f"{n:,} character{'s' if n != 1 else ''} ({different:,} different) couldn't be drawn with the fonts on "
                   "this computer, and show as a box or a name in brackets.")
    return out


# ---- what is in a conversation -----------------------------------------------------------------


@dataclass
class _Scan:
    """What has to be known about a conversation before its first page can be drawn."""

    months: Counter = field(default_factory=Counter)  # (year, month) or None -> messages
    lines: list[str] = field(default_factory=list)  # numbers and addresses of yours stored with its messages
    highest: int = 0
    edited: int = 0
    unsent: int = 0
    not_delivered: int = 0
    scheduled: int = 0
    receipts: int = 0
    earlier: int = 0  # messages with an earlier wording
    photos: int = 0

    @property
    def years(self) -> int:
        return len({m and m[0] for m in self.months})


def _month(clock, ts: Optional[int]) -> Optional[tuple[int, int]]:
    d = clock.at(ts)
    return (d.year, d.month) if d else None


def _scan(ctx, t: dict, fonts: Fonts) -> _Scan:
    found, names = _Scan(), {t["title"], *(p["name"] for p in t["participants"])}
    for m in ctx.archive.iter_thread(t["id"]):
        found.months[_month(ctx.clock, m["ts"])] += 1
        found.highest = max(found.highest, m["id"])
        found.edited += m["edited"]
        found.unsent += (m["unsend"] or {}).get("state") in ("all", "part")
        found.not_delivered += m["send_state"] == "failed"
        found.scheduled += m["send_state"] == "scheduled"
        found.receipts += m["delivered_ts"] is not None or m["read_ts"] is not None
        if m["line"] and m["line"] not in found.lines:
            found.lines.append(m["line"])
        names.add(m["sender_label"])
        for text in (m["text"], m["subject"], m["system_text"]):
            if text:
                fonts.note(text)
        if m["edits"]:
            earlier = describe.earlier_versions(m)
            found.earlier += bool(earlier)
            for _, versions in earlier:
                for v in versions:
                    fonts.note(describe.version_text(v))
        for a in m["attachments"]:
            fonts.note(a["name"] or "")
            found.photos += is_image(Path(a["name"] or ""), a["mime"])
        for r in m["reactions"]:
            fonts.note(r["emoji"] or "")
            names.add(r["sender_label"])
    for name in names:
        fonts.note(name)
    return found


_HOW = {
    "iphone": "read from the iPhone over a cable",
    "import": "read from a Messages database file",
    "screen_recording": "read from a screen recording by recognising the text on it",
}


# ---- one work: a conversation, or all of them ---------------------------------------------------


class _Work:
    def __init__(self, ctx, out_dir: Path, unfinished: Path, base: str, fonts: Fonts, s: Settings, bates: _Bates, conversations: list[dict],
                 only_pages: Optional[int] = None) -> None:
        self.ctx, self.out_dir, self.base, self.fonts, self.s, self.bates = ctx, out_dir, base, fonts, s, bates
        self.unfinished = unfinished  # where the files are until they get their names
        self.folder: Optional[Path] = None  # the one made for several files
        self.conversations, self.combined = conversations, s.files == "combined" and len(conversations) > 1
        self.look = PALETTES[s.colors]
        self.size, self.leading = s.text_size, round(s.text_size * 1.34, 2)
        self.small = min(max(7.0, s.text_size * 0.75), 11.0)
        self.small_leading = round(self.small * 1.36, 2)

        width, height = landscape(PAGE_SIZES[s.page_size]) if s.orientation == "landscape" else PAGE_SIZES[s.page_size]
        margin = s.margin * INCH
        self.page_size = (width, height)
        self.left, self.right = margin + s.binding * INCH, width - margin
        # The page's own lines are inside the margin when it has room for them.
        edge = max(0.3 * INCH, margin * 0.45)
        self.foot_rows = int(s.source_line or s.page_numbers != "none") + int(bool(s.footer) or s.bates)
        self.foot_base = edge
        bottom = max(margin, edge + self.foot_rows * 11 + 12) if self.foot_rows else margin
        self.head_base = height - edge - 9
        top = max(margin, edge + 9 + 14) if s.header or s.exhibit else margin
        self.pager = Pager(fonts, self.left, bottom, self.right - self.left, height - top - bottom, 1, self.turn)

        source = ctx.archive.manifest
        self.source = source.get("device_name") or source.get("label") or "Messages"
        self.exported = f"{ctx.clock.day(ctx.exported_at).partition(', ')[2]} at {ctx.clock.time(ctx.exported_at)}"
        self.only_pages, self.cut = only_pages, False  # for a preview: stop after these; whether there was more
        self.parts: list[_Part] = []
        self.canvas: Optional[DiskCanvas] = None
        self.thread: Optional[dict] = None
        self.scan: Optional[_Scan] = None
        self.month: Optional[tuple[int, int]] = None
        self.starts: dict[int, tuple[int, int]] = {}  # conversation -> (part, page) it starts on, when combined
        self.writing: Optional[dict] = None  # id and ts of the message being put on the page
        self.front_pages = 0
        self.started = self.resuming = False  # the conversation has its heading; it goes on in another file
        self.not_drawn = 0  # photos of the conversation that can't be drawn
        self.pool = ThreadPoolExecutor(min(4, os.cpu_count() or 1)) if s.photos != "none" else None

    # -- files and pages ------------------------------------------------------------------------

    @property
    def part(self) -> _Part:
        return self.parts[-1]

    @property
    def split_month(self) -> Optional[str]:
        if not self.s.by_month:
            return None
        return f"{self.month[0]}-{self.month[1]:02}" if self.month else "undated"

    def begin(self) -> None:
        """A new file, up to where its first message goes."""
        if self.only_pages and self.parts:
            raise _Enough
        self.parts.append(_Part(self.unfinished / f"{len(self.parts) + 1}.part", len(self.parts) + 1, self.split_month))
        self.canvas = DiskCanvas(self.part.path, self.page_size)
        self.photos: list[tuple] = []  # (message, attachment, picture, which of how many) for the appendix
        self.photo_bytes = 0
        self.outline: list[int] = []  # levels of its bookmarks, to know how many there are
        title = "Messages" if self.combined else self.thread["title"]
        self.canvas.setTitle(f"Messages from {self.source}" if self.combined else title)
        self.canvas.setAuthor("")
        self.canvas.setSubject(f"Messages from {self.source}, exported on {self.exported}")
        self.canvas.setCreator(f"Unbubble {__version__}")
        self.new_page()
        self.front()
        self.front_pages = self.part.pages

    def new_page(self) -> None:
        if self.only_pages and self.part.pages >= self.only_pages:
            raise _Enough
        self.part.pages += 1
        number = self.bates.take() if self.s.bates else ""
        self.part.bates = (self.part.bates[0] or number, number)
        self.page_bates = number
        self.pager.reset(self.canvas)

    @property
    def page_number(self) -> int:
        return self.s.first_page + self.part.pages - 1

    def end_page(self) -> None:
        c, fonts, s, look = self.canvas, self.fonts, self.s, self.look
        wide = self.right - self.left
        if s.header or s.exhibit:
            taken = 0.0
            if s.exhibit:
                label = fonts.fit(s.exhibit, 10, wide * 0.5, bold=True)
                taken = label.width + 24
                c.setStrokeColor(look.text)
                c.setLineWidth(0.8)
                c.rect(self.right - label.width - 12, self.head_base - 5, label.width + 12, 17, stroke=1, fill=0)
                c.setFillColor(look.text)
                fonts.draw(c, self.right - label.width - 6, self.head_base, [label], 10, 12, bold=True)
            if s.header:
                c.setFillColor(look.quiet)
                fonts.draw(c, self.left, self.head_base, [fonts.fit(s.header, 8.5, wide - taken)], 8.5, 11)
        if self.foot_rows:
            y = self.foot_base + (self.foot_rows - 1) * 11
            c.setStrokeColor(look.rule)
            c.setLineWidth(0.5)
            c.line(self.left, y + 11, self.right, y + 11)
            c.setFillColor(look.quiet)
            if s.source_line or s.page_numbers != "none":
                if s.source_line:
                    fonts.draw(c, self.left, y, [self.source_text()], 7.5, 10)
                if s.page_numbers == "plain":
                    fonts.draw(c, self.left, y, [fonts.fit(f"Page {self.page_number:,}", 7.5, 200)], 7.5, 10, wide, "right")
                elif s.page_numbers == "of_total":
                    part, number = self.part, self.page_number

                    def draw() -> None:
                        c.setFillColor(look.quiet)
                        last = "…" if self.cut else f"{s.first_page + part.closed_pages - 1:,}"
                        line = fonts.fit(f"Page {number:,} of {last}", 7.5, 200)
                        fonts.draw(c, -line.width, 0, [line], 7.5, 10)

                    c.later(self.right, y, draw)
                y -= 11
            if s.footer or s.bates:
                taken = 0.0
                if s.bates:
                    label = fonts.fit(self.page_bates, 9.5, wide * 0.6, bold=True)
                    taken = label.width + 16
                    c.setFillColor(look.text)
                    fonts.draw(c, self.right - label.width, y - 1, [label], 9.5, 11, bold=True)
                if s.footer:
                    c.setFillColor(look.quiet)
                    fonts.draw(c, self.left, y, [fonts.fit(s.footer, 8, wide - taken)], 8, 10)
        c.showPage()

    def source_text(self) -> Line:
        t = self.thread
        key = t["id"] if t else None
        if getattr(self, "_source", (0, None))[0] != key or key is None:
            room = self.right - self.left - 84
            text = f"xported from {self.source} by Unbubble on {self.exported}"
            if t:  # a long name is cut, so that what follows it is always there
                text = f"{' (excerpt)' if self.ctx.excerpt(t) else ''} — e{text}"
                name = isolated(t["title"])
                while len(name) > 6 and self.fonts.fit(name + text, 7.5, 1e6).width > room:
                    name = isolated(t["title"][:int(len(name) * 0.85) - 2].rstrip() + "…")
                text = name + text
            else:
                text = f"E{text}"
            self._source = (key, self.fonts.fit(text, 7.5, room))
        return self._source[1]

    def appendix_pages(self, more: int = 0) -> int:
        return math.ceil((len(self.photos) + more) / self.s.photos_per_page)

    def turn(self) -> None:
        """The page is full."""
        limit = self.s.max_pages
        # Only in the middle of a message, and with a page of it in this file: the front must never start another one.
        if limit and self.writing and self.part.pages > self.front_pages and self.part.pages + self.appendix_pages() >= limit:
            self.roll()
            return
        self.end_page()
        self.new_page()

    def roll(self) -> None:
        """Go on in a new file, perhaps with the rest of a message."""
        writing, self.writing = self.writing, None
        self.close_part()
        self.begin()
        if writing:
            self.part.goes_on = True
            self.touch(writing)
        self.writing = writing

    def touch(self, at: dict) -> _Span:
        """This file has a message, or some of it."""
        t = self.thread
        span = self.part.spans.setdefault(t["id"], _Span(t["title"], self.page_number, at, at))
        span.last = at
        return span

    def is_full(self, pieces: list, pictures: list) -> bool:
        """Whether a new file has to start before this message, so that it stays under the limits."""
        s, pager = self.s, self.pager
        if not self.part.spans:
            return False
        if s.max_pages:
            wanted, room = sum(p.height for p in pieces), pager.room + (pager.columns - 1 - pager.column) * pager.height
            extra = 0 if wanted <= pager.room else math.ceil(max(wanted - room, 1) / (pager.full * pager.columns)) + (wanted > pager.full / 2)
            appendix = self.appendix_pages(sum(bool(p.path) for p in pictures) if s.photos == "appendix" else 0)
            pages = self.part.pages + appendix
            # A message longer than a whole file is split wherever it starts, so it can as well start here.
            if pages + extra > s.max_pages and (self.front_pages + extra <= s.max_pages or pages > s.max_pages):
                return True
        if s.max_mb:
            photos = sum(p.bytes for p in pictures)
            waiting = 600 * (self.part.pages + len(self.photos) + len(self.outline)) + 40_000
            if self.canvas.bytes_written + self.canvas.fonts_size() + self.photo_bytes + photos + waiting > s.max_mb * MB:
                return True
        return False

    def close_part(self, last: bool = False) -> None:
        self.appendix()
        self.end_page()
        part = self.part
        part.closed_pages, part.is_last = part.pages, last
        if len(self.outline) > 1:
            self.canvas.showOutline()
        part.bytes = self.canvas.close()
        self.canvas = None
        if self.s.max_pages and part.pages > self.s.max_pages:
            self.ctx.limits.append(Problem("conversation", self.thread["title"] if self.thread else self.base,
                                           f"File {part.number} has {part.pages} pages, more than the {self.s.max_pages} chosen, because one "
                                           "message with its photos, or the list at the front, doesn't fit in fewer.", "pdf"))
        if self.s.max_mb and part.bytes > self.s.max_mb * MB:
            self.ctx.limits.append(Problem("conversation", self.thread["title"] if self.thread else self.base,
                                           f"File {part.number} is {part.bytes / MB:.1f} MB, more than the {self.s.max_mb:g} MB chosen, because "
                                           "one message with its photos doesn't fit in less.", "pdf"))

    def finish(self) -> None:
        self.close_part(last=True)
        self._stop()

    def stop_here(self) -> None:
        """Close a preview after its last page. If the file ended by itself, its numbers are the real ones."""
        self._stop()
        if self.canvas:
            self.cut, self.part.closed_pages = True, self.part.pages
            self.canvas.close()
            self.canvas = None
        else:
            self.cut = True  # the first file is whole, and there are more

    def _stop(self) -> None:
        if self.pool:
            self.pool.shutdown(wait=True, cancel_futures=True)

    def abandon(self) -> None:
        self._stop()
        if self.canvas:
            self.canvas.abandon()
        for p in self.parts:
            for path in (p.path, p.final):
                if path:
                    remove(path)
        if self.folder:
            shutil.rmtree(longpath(self.folder), ignore_errors=True)

    def put_in_place(self) -> list[_Part]:
        """Give the finished files their names: several go into a folder of their own."""
        folder = self.out_dir
        if len(self.parts) > 1:
            folder = self.out_dir / self.base
            os.mkdir(longpath(folder))
            self.folder = folder
        in_month = Counter(p.month for p in self.parts)
        nth: Counter = Counter()
        digits = len(str(len(self.parts)))
        for p in self.parts:
            nth[p.month] += 1
            name = self.base
            if p.month and (len(self.parts) > 1 or self.s.by_month):
                name += f", {p.month}" + (f" part {nth[p.month]}" if in_month[p.month] > 1 else "")
            elif len(self.parts) > 1:
                name += f", part {p.number:0{digits}} of {len(self.parts)}"
            final = folder / f"{name}.pdf"
            self.ctx.place(p.path, final)
            p.final = final
        return self.parts

    def bookmark(self, key: str, title: str, level: int, top: bool = False) -> None:
        level = min(level, self.outline[-1] + 1 if self.outline else 0)
        if top:
            self.canvas.bookmarkPage(key)
        self.canvas.addOutlineEntry(title, key, level, closed=level == 0 and self.combined)
        self.outline.append(level)

    # -- the first page --------------------------------------------------------------------------

    def text(self, text: str, size: float, leading: float, color=None, bold: bool = False, indent: float = 0.0, before: float = 0.0,
             align: str = "left", base: Optional[int] = 0, **more) -> Text:
        lines = self.fonts.wrap(text, size, self.pager.width - indent, base, bold)
        return Text(lines, size, leading, color or self.look.quiet, align, bold, indent, before, **more)

    def small_text(self, text: str, mine: bool = False, indent: float = 0.0, before: float = 0.0, **more) -> Text:
        return self.text(text, self.small, self.small_leading, indent=indent, before=before, align="right" if mine else "left", **more)

    def rows(self, rows: list[tuple[str, list[str] | str]], cover: bool) -> list:
        """A label and what there is to say about it."""
        size, leading, gap = (10.0, 14.0, 7.0) if cover else (8.5, 11.8, 2.5)
        indent = 1.35 * INCH if cover else 1.0 * INCH
        out = []
        for label, values in rows:
            for n, value in enumerate([values] if isinstance(values, str) else values):
                out.append(self.text(value, size, leading, self.look.text if cover else None, indent=indent, before=gap if n == 0 else 1.0,
                                     left=self.fonts.fit(label, size, indent - 8) if n == 0 else None, side_size=size,
                                     side_color=self.look.quiet))
        return out

    def this_file(self, cover: bool) -> list:
        """What is in this file, which is only known at its end."""
        if not self.s.splits and not self.s.bates:
            return []
        part, s = self.part, self.s
        size, leading, gap = (10.0, 14.0, 7.0) if cover else (8.5, 11.8, 2.5)
        indent = 1.35 * INCH if cover else 1.0 * INCH

        def fill(canvas, fonts, x, top, width) -> None:
            facts = []
            if self.cut:
                facts = ["…"]
            elif s.splits:
                which = "" if not part.is_last else ", the last one" if part.number > 1 else ", the only one"
                facts.append(f"File {part.number}{which}")
            spans = list(part.spans.values())
            if not self.cut:
                facts.append(f"{describe.counted(part.closed_pages, 'page')}, {describe.counted(sum(x.messages for x in spans), 'message')}")
            if s.splits and spans and not self.cut:
                first, last = spans[0].first, spans[-1].last
                if part.goes_on:
                    facts.append("starts with the rest of " + (f"No. {first['id']}" if s.numbered else "a message"))
                if len(spans) == 1:
                    facts.append(self.period(first["ts"], last["ts"]))
                    if s.numbered:
                        facts.append(f"from No. {first['id']} to No. {last['id']}")
                else:
                    facts.append(f"{len(spans)} conversations")
            if s.bates:
                facts.append(f"Bates {part.bates[0]} to {'…' if self.cut else part.bates[1]}")
            lines = self.listed(facts, size, width - indent)[:4]
            canvas.setFillColor(self.look.quiet)
            y = -gap - leading + (leading - size) / 2 + size * 0.2
            fonts.draw(canvas, 0, y, [fonts.fit("This file", size, indent)], size, leading)
            canvas.setFillColor(self.look.text if cover else self.look.quiet)
            fonts.draw(canvas, indent, y, lines, size, leading)

        # Room for the longest it can be.
        longest = ["File 999, the last one", "99,999 pages, 999,999 messages"]
        if s.splits:
            longest += ["starts with the rest of No. 999999999", "September 30, 2024 to September 30, 2024"]
            longest += [f"from No. {'9' * 9} to No. {'9' * 9}"] if s.numbered else []
        if s.bates:
            longest.append(f"Bates {part.bates[0]} to {part.bates[0]}")
        rows = min(4, len(self.listed(longest, size, self.pager.width - indent)))
        return [Later(gap + rows * leading, fill)]

    def listed(self, facts: list[str], size: float, width: float) -> list[Line]:
        """Facts with dots between them, each on one line when it fits on one."""
        lines: list[Line] = []
        text = ""
        for fact in facts:
            longer = f"{text}  ·  {fact}" if text else fact
            if text and len(self.fonts.wrap(longer, size, width, 0)) > 1:
                lines += self.fonts.wrap(text, size, width, 0)
                longer = fact
            text = longer
        return lines + self.fonts.wrap(text, size, width, 0)

    def day_of(self, ts: Optional[int]) -> str:
        return self.ctx.clock.day(ts).partition(", ")[2] if ts is not None else "no date stored"

    def period(self, first: Optional[int], last: Optional[int]) -> str:
        return " to ".join(dict.fromkeys((self.day_of(first), self.day_of(last))))

    def about_source(self) -> list[tuple[str, list[str] | str]]:
        ctx, source = self.ctx, self.ctx.archive.manifest
        device = [x for x in (isolated(self.source), source.get("model"), f"iOS {source['ios']}" if source.get("ios") else None) if x]
        how = _HOW.get(source.get("source"), "")
        read = f"on {self.day_of(source['created'])}" if source.get("created") else ""
        said = " ".join(x for x in (how, read) if x)
        return [("Source", ["  ·  ".join(dict.fromkeys(device))] + ([said[0].upper() + said[1:]] if said else [])),
                *([("Recording", about)] if (about := ctx.source_lines()) else []),
                ("Time zone", f"{describe.time_zone(ctx.clock.zone_name)}."),
                ("Made", f"By Unbubble {__version__} on {self.exported}")]

    def about_filter(self, excerpt: str) -> list[tuple[str, list[str] | str]]:
        lines = self.ctx.filter_lines()
        if not lines:
            return []
        first = excerpt or "Every message of this conversation is included."
        return [("Filter", ([first] if self.thread else []) + ["Filter used for this export:", *(x.strip() for x in lines)])]

    def choices(self) -> list[str]:
        """What is left out of the page or drawn differently by choice, when there is any of it."""
        s, scan, out = self.s, self.scan, []
        if s.receipts and scan.receipts:
            out.append("Delivered and read times are shown where Messages stored them.")
        elif scan.receipts:
            out.append(f"Delivered and read times are stored for {describe.counted(scan.receipts, 'message')} and left out here by choice.")
        if scan.earlier and not s.edits:
            out.append(f"The earlier wordings of {describe.counted(scan.earlier, 'edited message')} are left out here by choice.")
        if scan.photos:
            if s.photos == "none":
                out.append("Photos are left out of this PDF by choice. Their names are shown.")
            elif s.photos == "appendix":
                out.append("Photos are at the end, with the number of their message.")
            if s.colors == "black_and_white" and s.photos != "none":
                out.append("Photos are shown in grey by choice.")
        return out

    def notes(self) -> list[str]:
        out = [f"Please note: {limit}" for limit in _limits(self.fonts)]
        return out + ([LEGEND] if self.fonts.substituted else [])

    def front(self) -> None:
        """The cover page or the heading of a file."""
        self.pager.set_columns(1)
        cover = self.s.front == "page"
        if self.combined:
            if self.thread is None:
                self.front_of_all(cover)
                return
            if self.part.pages == 1:
                self.pager.place([self.text(f"Messages from {isolated(self.source)}", 15, 20, self.look.text, bold=True),
                                  *self.this_file(cover=False), Gap(8)])
        self.front_of(self.thread, cover and not self.combined, again=self.resuming)

    def front_of(self, t: dict, cover: bool, again: bool = False) -> None:
        """Facts about one conversation. `again` when it goes on from an earlier file."""
        ctx, scan = self.ctx, self.scan
        excerpt = ctx.excerpt(t)
        people = [f"{isolated(p['name'])} — {', '.join(p['addresses'])}" if p["addresses"] and p["addresses"] != [p["name"]] else isolated(p["name"])
                  for p in t["participants"]]
        if scan.lines or cover:
            people.append("You (the phone's owner)" + (f" — {', '.join(scan.lines)}" if scan.lines else ""))
        counts = [f"{describe.counted(t['message_count'], 'message')} ({t['from_me_count']:,} sent by you), "
                  f"{describe.counted(t['attachment_count'], 'attachment')}"]
        special = [f"{n:,} {what}" for n, what in ((scan.edited, "edited"), (scan.unsent, "unsent in whole or in part"),
                                                   (scan.not_delivered, "not delivered"), (scan.scheduled, "scheduled and not sent")) if n]
        if special:
            counts.append("Of these: " + ", ".join(special))
        rows: list[tuple[str, list[str] | str]] = [
            ("Participants" if len(people) > 1 else "Participant", people or "None stored"), ("Messages", counts),
            ("Period", self.period(t["first_ts"], t["last_ts"]))]
        if not self.combined:
            rows += self.about_source()
            rows += self.about_filter(excerpt)
        elif excerpt:
            rows.append(("Filter", excerpt))
        if self.s.numbered and not self.combined:
            rows.append(("Numbers", describe.MESSAGE_NUMBERS))
        if shown := self.choices():
            rows.append(("In this PDF", shown))

        pieces: list = []
        title = 26.0 if cover else 20.0
        if cover:
            pieces += [Gap(18 if self.s.exhibit or self.s.header else 0),
                       self.text("GROUP CONVERSATION" if t["is_group"] else "CONVERSATION", 8.5, 12, bold=True, before=self.pager.height * 0.06)]
        name = isolated(t["title"]) + (", continued" if again else "")
        pieces.append(self.text(name, title, title * 1.2, self.look.text, bold=True, before=4 if cover else 0))
        if cover:
            pieces.append(Rule(self.look.text, before=12, after=8, thickness=1.2))
        else:
            pieces.append(Gap(3))
        pieces += self.rows(rows, cover)
        if not self.combined:
            pieces += self.this_file(cover)
        for note in self.notes():
            pieces.append(self.text(note, 8.5, 11.8, before=9 if cover else 6))
        self.pager.place(pieces)
        if cover:
            self.bookmark("front", "About these messages", 0, top=True)
            self.pager.turn()
        else:
            self.pager.place([Rule(self.look.rule, before=9, after=4)])
        self.pager.set_columns(self.s.columns)

    def front_of_all(self, cover: bool) -> None:
        ctx, s = self.ctx, self.s
        total = ctx.archive.totals["messages"]
        in_all = sum(t["message_count"] for t in self.conversations)
        counts = describe.counted(total, "message") + f" in {describe.counted(len(self.conversations), 'conversation')}"
        if in_all != total:
            counts += f" ({in_all - total:,} of them in more than one, and shown in each)"
        rows: list[tuple[str, list[str] | str]] = [("Messages", counts), *self.about_source(), *self.about_filter("")]
        if s.numbered:
            rows.append(("Numbers", describe.MESSAGE_NUMBERS))
        size = 26.0 if cover else 20.0
        self.pager.place([self.text(f"Messages from {isolated(self.source)}", size, size * 1.2, self.look.text, bold=True,
                                    before=self.pager.height * 0.06 if cover else 0),
                          Rule(self.look.text, before=12, after=8, thickness=1.2) if cover else Gap(3),
                          *self.rows(rows, cover), *self.this_file(cover), Gap(16)])
        self.pager.place([self.text("Conversations", 13, 18, self.look.text, bold=True), Rule(self.look.rule, before=3, after=3)])
        wide, part = self.pager.width, self.part
        for t in self.conversations:
            count = self.fonts.fit(describe.counted(t["message_count"], "message") + (" (excerpt)" if ctx.excerpt(t) else ""), 9, 170)

            def page(canvas, fonts, x, top, width, t=t) -> None:
                at = self.starts.get(t["id"])
                text = "…" if self.cut and at is None else "not in this file" if at is None or at[0] != part.number else f"{at[1]:,}"
                line = fonts.fit(text, 9, 80)
                canvas.setFillColor(self.look.text)
                fonts.draw(canvas, width - line.width, -9.85, [line], 9, 14)

            name = self.fonts.fit(t["title"], 9.5, wide - 80 - count.width - 14)
            self.pager.place([Later(0.0, page), Text([name], 9.5, 14, self.look.text, link=f"c{t['id']}")])
            self.pager.canvas.setFillColor(self.look.quiet)
            self.fonts.draw(self.pager.canvas, self.left + wide - 80 - count.width, self.pager.y + 14 - 9.85, [count], 9, 14)

    # -- messages --------------------------------------------------------------------------------

    def conversation(self, t: dict, step: Callable[[int], None]) -> None:
        ctx, s, pager = self.ctx, self.s, self.pager
        if self.combined and self.canvas is None:
            self.fonts.start_document()
            self.begin()
        self.started = False
        self.fonts.start_document()
        scan = _scan(ctx, t, self.fonts)
        limits = _limits(self.fonts)
        if limits:
            html = " The HTML copy in this export shows them." if "html" in ctx.formats else ""
            ctx.limits.append(Problem("conversation", t["title"], " ".join(limits) + html, "pdf"))
        self.address = ctx.address_shower(t)
        self.people = ctx.archive.people() if s.names == "address" else {}
        self.month = next(iter(scan.months), None)
        self.gutter = self.fonts.fit(str(scan.highest), self.small, 200).width + 12 if s.layout == "transcript" else 0.0
        self.resuming = False
        if self.combined:
            # On a new page, in a new file if this one is full. The page before is still the last conversation's.
            if s.max_pages and self.part.spans and self.part.pages + self.appendix_pages() >= s.max_pages:
                self.close_part()
                self.thread, self.scan = t, scan
                self.begin()
            else:
                self.end_page()
                self.thread, self.scan = t, scan
                self.new_page()
                self.front()
                self.front_pages = 0
            self.starts[t["id"]] = (self.part.number, self.page_number)
            self.bookmark(f"c{t['id']}", t["title"], 0, top=True)
        else:
            self.thread, self.scan = t, scan
            self.begin()
        self.resuming = self.started = True
        self.not_drawn = 0

        last_day = last_speaker = None
        marked: object = ()
        for n, (m, pictures) in enumerate(self._with_pictures(ctx.archive.iter_thread(t["id"]))):
            if n % 250 == 0 and n:
                step(n)
            month = _month(ctx.clock, m["ts"])
            if s.by_month and month != self.month and self.part.spans:
                self.month = month
                self.roll()
            self.month = month
            day = ctx.clock.day(m["ts"])
            for attempt in (0, 1):
                new_day = day != last_day
                pieces = self.message(t, m, pictures, None if new_day else last_speaker)
                lead: list = []
                if new_day:
                    lead.append(self.text(day, max(8.5, self.small), 12, bold=True, before=9, align="center" if s.layout == "bubbles" else "left"))
                    lead.append(Gap(5))
                if attempt or not self.is_full(lead + pieces, pictures):
                    break
                self.roll()
                last_day = last_speaker = marked = None
            if month != marked or not self.part.spans:
                lead.insert(0, Mark(f"m{t['id']}-{month}", lambda month=month: self.mark_month(t, month)))
                marked = month
            before, self.writing = self.part, {"id": m["id"], "ts": m["ts"]}
            again = self.small_text(f"No. {m['id']}, continued" if s.numbered else "Continued", m["from_me"] and not self.gutter, self.gutter)
            if lead + pieces and not pager.fits(lead + pieces):
                pager.next_column()  # may start a file, before the message is counted in it
            self.touch(self.writing).messages += 1
            pager.place(lead + pieces, lambda again=again: [again, Gap(2)])
            self.writing = None
            self.not_drawn += sum(not p.path for p in pictures)
            if self.part is not before:
                marked = None  # it went on in a new file, whose bookmarks start with the next message
            last_day = day
            last_speaker = None if m["kind"] == "system" else self.speaker(m)
        if n := self.not_drawn:
            ctx.limits.append(Problem("conversation", t["title"], f"{describe.counted(n, 'photo')} couldn't be drawn in the PDF, because "
                                      f"{'it' if n == 1 else 'they'} couldn't be read as {'a picture' if n == 1 else 'pictures'}. "
                                      f"{'Its name is' if n == 1 else 'Their names are'} at the message, with the place of each file that was saved.", "pdf"))

    def mark_month(self, t: dict, month: Optional[tuple[int, int]]) -> None:
        level = int(self.combined)
        name = self.month_title(month)
        if self.scan.years > 1 and month:
            year = f"y{t['id']}-{month[0]}"
            if year not in self.canvas._destinations:
                self.canvas.bookmarkPage(year, fit="XYZ", left=0, top=self.pager.y + 4, zoom=0)
                self.bookmark(year, str(month[0]), level)
            level += 1
        self.bookmark(f"m{t['id']}-{month}", name, level)

    def month_title(self, month: Optional[tuple[int, int]]) -> str:
        if not month:
            return "No date stored"
        # A file that is split by pages or size may have only some of the month.
        count = "" if self.s.max_pages or self.s.max_mb else f" ({self.scan.months[month]:,})"
        return f"{MONTHS[month[1] - 1]} {month[0]}{count}"

    def say_incomplete(self) -> None:
        """A conversation failed in the middle of a document that has others too."""
        if not self.started:
            return
        self.pager.place([self.text("The rest of this conversation couldn't be written. Export report.txt says why.", self.size, self.leading,
                                    self.look.text, bold=True, before=10)])

    @staticmethod
    def speaker(m: dict) -> object:
        return "me" if m["from_me"] else (m["sender_id"] or m["handle"], m["sender_label"])

    def name(self, m: dict) -> str:
        """Who a message is from, with the address when that was asked for and is known."""
        label = m["sender_label"]
        if self.s.names != "address":
            return isolated(label)
        address = m["line"] if m["from_me"] else m["handle"]
        if not address and not m["from_me"]:
            known = self.people.get(m["sender_id"], {}).get("addresses", [])
            address = known[0] if len(known) == 1 else None
        return isolated(label) + (f"  {address}" if address and address not in label else "")

    def when(self, ts: Optional[int]) -> str:
        clock, d = self.ctx.clock, self.ctx.clock.at(ts)
        if d is None or self.s.message_time == "time":
            return clock.short(ts) or "no date stored"
        return clock.stamp(ts) if self.s.message_time == "exact" else f"{d:%Y-%m-%d} {clock.short(ts)}"

    def moment(self, ts: int, m: dict) -> str:
        """Another time of the same message: with its day only when that is a different one."""
        clock = self.ctx.clock
        if self.s.message_time == "time" and clock.day(ts) != clock.day(m["ts"]):
            return f"{clock.day(ts)} at {clock.short(ts)}"
        return self.when(ts)

    def edit_lines(self, m: dict) -> list[str]:
        several = len({v.get("part") for v in m["edits"] or []}) > 1
        edited = "edited"
        if m["edited_ts"] and m["edited"]:
            edited += f" {self.moment(m['edited_ts'], m)}"
        lines = []
        for part, versions in describe.earlier_versions(m) if self.s.edits else ():
            what = f"{edited}; earlier versions" + (f" of part {part + 1}" if several and part is not None else "")
            shown = []
            for v in versions:
                when = f" ({self.moment(v['ts'], m)})" if v.get("ts") and self.s.message_time != "time" else ""
                shown.append(isolated(describe.version_text(v)) + when)
            lines.append(f"{what}: " + " / ".join(shown))
        return lines or ([edited] if m["edited"] and (m["edited_ts"] or not self.s.edits) else [])

    def facts(self, m: dict) -> list[str]:
        """The small print of a message, after its time."""
        out = []
        if m["service"] and m["kind"] != "system" and (m["service"] != "iMessage" or self.s.names == "address"):
            out.append(m["service"])
        address = self.address(m)
        if address and not (self.s.names == "address" and not m["from_me"]):
            out.append(address)
        if m["effect"]:
            out.append(f"sent with {m['effect']}")
        if self.s.receipts:
            if m["delivered_ts"] is not None:
                out.append(f"delivered {self.moment(m['delivered_ts'], m)}")
            if m["read_ts"] is not None:
                out.append(f"read {'' if m['from_me'] else 'by you '}{self.moment(m['read_ts'], m)}")
        if m["reactions"]:
            exact = self.s.message_time == "exact"
            out.append("reactions: " + ", ".join(f"{r['emoji'] or r['kind']} {isolated(r['sender_label'])}" + (
                f" ({self.moment(r['ts'], m)})" if exact and r["ts"] is not None else "") for r in m["reactions"]))
        return out

    def message(self, t: dict, m: dict, pictures: list, last_speaker: object) -> list:
        return self.transcript(m, pictures) if self.s.layout == "transcript" else self.bubbles(t, m, pictures, last_speaker)

    def reply_line(self, m: dict) -> Optional[str]:
        if not m["reply_to"]:
            return None
        whole = " ".join((m["reply_to"]["text"] or "").split("\n"))
        quoted = isolated(whole if len(whole) <= 120 else whole[:120].rstrip() + "…")
        number = f"No. {m['reply_to']['id']}, " if self.s.numbered else ""
        return f"Replying to {number}{isolated(m['reply_to']['sender_label'])}: {quoted}"

    def extras(self, m: dict) -> list[str]:
        def show(ts: int) -> str:
            return self.moment(ts, m)

        out = [f"[{describe.unsent_line(m, show)}]"] if m["kind"] == "unsent" else []
        if m["app"] and m["app"] != "link":
            out.append(f"[{m['app']}]")
        return out + [f"[{note}]" for note in describe.timed_notes(m, show)]

    def bubbles(self, t: dict, m: dict, pictures: list, last_speaker: object) -> list:
        s = self.s
        number = [f"No. {m['id']}"] if s.numbered else []
        if m["kind"] == "system":
            text = "  ·  ".join([isolated(m["system_text"] or ""), *number, self.when(m["ts"])])
            out = [self.text(text, self.small, self.small_leading, align="center", before=2)]
            for a in m["attachments"]:
                out += self.attachment(m, a, False, pictures, center=True)
            out += [self.text(x, self.small, self.small_leading, align="center", before=1) for x in [*self.extras(m), *self.facts(m), *self.edit_lines(m)]]
            return [*out, Gap(6)]
        mine = m["from_me"]
        out: list = []
        if s.names != "short" or (t["is_group"] and not mine and last_speaker != self.speaker(m)):
            out.append(self.text(self.name(m), max(self.small, 8.0), self.small_leading, bold=True, align="right" if mine else "left", before=1))
            out.append(Gap(1.5))
        if reply := self.reply_line(m):
            out.append(self.small_text(reply, mine))
        for a in m["attachments"]:
            out += self.attachment(m, a, mine, pictures)
        if m["subject"] or m["text"]:
            out.append(self.bubble(m, mine))
        out += [self.small_text(x, mine, before=1) for x in self.extras(m)]
        details = [*number, self.when(m["ts"]), *self.facts(m)]
        edits = self.edit_lines(m)
        if len(edits) == 1 and len(edits[0]) < 60:
            details += edits
            edits = []
        out.append(self.small_text("  ·  ".join(details), mine, before=1.5))
        out += [self.small_text(x, mine) for x in edits]
        out.append(Gap(6))
        return out

    def bubble(self, m: dict, mine: bool) -> Bubble:
        look, widest = self.look, self.pager.width * (0.72 if self.s.columns == 1 else 0.84)
        inner = widest - 2 * Bubble.PAD_X
        lines = [(line, True) for line in self.fonts.wrap(m["subject"], self.size, inner, bold=True)] if m["subject"] else []
        lines += [(line, False) for line in self.fonts.wrap(m["text"], self.size, inner)] if m["text"] else []
        # A hair more than the widest line, so that rounding never makes it touch the edge.
        width = min(widest, max(24.0, max(line.width for line, _ in lines) + 2 * Bubble.PAD_X + 0.5))
        sms = (m["service"] or "iMessage") != "iMessage"
        fill = (look.mine_sms if sms else look.mine) if mine else look.theirs
        return Bubble(lines, self.size, self.leading, mine, width, look.mine_text if mine else look.text, fill,
                      look.mine_edge if mine else look.theirs_edge, before=1.0)

    def transcript(self, m: dict, pictures: list) -> list:
        look, indent, wide = self.look, self.gutter, self.pager.width
        number = self.fonts.fit(str(m["id"]), self.small, indent)
        when = self.fonts.fit(self.when(m["ts"]), self.small, wide)
        head = max(self.small + 1, self.size - 1)
        system = m["kind"] == "system"
        who = isolated(m["system_text"] or "") if system else self.name(m)
        room = wide - indent - when.width - 12
        beside = room >= 150  # else the time gets a line of its own
        lines = self.fonts.wrap(who, head, room if beside else wide - indent, 0, bold=not system)
        out: list = [Text(lines, head, round(head * 1.36, 2), look.text, bold=not system, indent=indent, right=when if beside else None, left=number,
                          side_size=self.small, side_color=look.quiet)]
        if not beside:
            out.append(Text([when], self.small, self.small_leading, look.quiet, indent=indent))
        if reply := self.reply_line(m):
            out.append(self.small_text(reply, indent=indent))
        for a in m["attachments"]:
            out += self.attachment(m, a, False, pictures, indent)
        for part, bold in ((m["subject"], True), (m["text"], False)) if not system else ():
            if part:
                lines = self.fonts.wrap(part, self.size, wide - indent, None, bold)
                out.append(Text(lines, self.size, self.leading, look.text, bold=bold, indent=indent, before=1))
        details = self.facts(m)
        for x in [*self.extras(m), *(["  ·  ".join(details)] if details else []), *(x[:1].upper() + x[1:] for x in self.edit_lines(m))]:
            out.append(self.small_text(x, indent=indent, before=1))
        out.append(Rule(look.rule, before=5, after=4, thickness=0.25))
        return out

    # -- photos ----------------------------------------------------------------------------------

    def _with_pictures(self, messages: Iterator[dict]) -> Iterator[tuple[dict, list["_Picture"]]]:
        """Every message with its photos ready to draw. They are converted a little ahead, several at once."""
        ahead: deque = deque()

        def ready() -> tuple[dict, list[_Picture]]:
            m, waiting = ahead.popleft()
            return m, [w.result() for w in waiting]

        for m in messages:
            waiting = []
            for a in m["attachments"] if self.pool else ():
                if self.ctx.attachment_state(a) in ("copied", "copy_failed"):
                    found = self.ctx.archive.attachment_path(a["id"])
                    if found and is_image(found[0], found[1]):
                        waiting.append(self.pool.submit(_picture, a, found, self.ctx.archive.dir / "cache" / "pdf", _PHOTO_EDGE[self.s.photos],
                                                        self.s.colors == "black_and_white"))
            ahead.append((m, waiting))
            if len(ahead) > 48:
                yield ready()
        while ahead:
            yield ready()

    def attachment(self, m: dict, a: dict, mine: bool, pictures: list["_Picture"], indent: float = 0.0, center: bool = False) -> list:
        """The photo, or a line about the file. What was left out of the export stays out of the PDF too."""
        ctx, s = self.ctx, self.s

        def line(text: str, **more) -> Text:
            return self.text(text, self.small, self.small_leading, indent=indent, align="center" if center else "right" if mine else "left", **more)

        state = ctx.attachment_state(a)
        if state not in ("copied", "copy_failed"):
            return [line(f"[{ctx.attachment_label(a)}]")]
        name = a["name"] or "Attachment"
        label = f"{name} — saved as {ctx.copied[a['id']]}" if state == "copied" else ctx.attachment_label(a)
        picture = next((p for p in pictures if p.attachment is a), None)
        if not picture:
            left_out = s.photos == "none" and is_image(Path(a["name"] or ""), a["mime"])
            text = f"[Photo: {label}, not shown here by choice]" if left_out else f"[Attachment: {label}]"
            return [line(text)]
        if not picture.path:
            return [line(f"[Photo: {label}. It couldn't be drawn here, because it couldn't be read as a picture]")]
        key = f"{self.thread['id']}-{a['id']}"
        if s.photos == "appendix":
            at, who = (m["id"], m["ts"]), self.name(m)
            drawn = [p for p in pictures if p.path]
            nth = 1 + next(i for i, p in enumerate(drawn) if p is picture)

            def add() -> None:  # to the end of the file that this line comes into
                self.photos.append((*at, who, picture, nth, len(drawn), key))
                self.photo_bytes += picture.bytes

            return [Mark(f"a{key}", add), line(f"[Photo at the end of this file: {label}]", link=f"p{key}")]
        wide = self.pager.width - indent
        most = (wide, self.pager.full * 0.7) if s.photos == "large" else (min(200.0, wide), 240.0)
        scale = min(most[0] / picture.width, most[1] / picture.height, 1)
        border = self.look.rule if s.layout == "transcript" else None
        out: list = [Photo(picture.path, picture.width * scale, picture.height * scale, mine, indent, center=center, border=border)]
        if state != "copied" or s.layout == "transcript" or s.photos == "large":
            out.append(line(f"[{label}]"))
        return out

    def appendix(self) -> None:
        """The photos of this file's messages, each with the number of its message."""
        if not self.photos:
            return
        fonts, look, pager = self.fonts, self.look, self.pager
        pager.columns = 1
        across, down = _GRIDS[self.s.photos_per_page]
        gap, caption, title = 16.0, 4 * 11.0 + 6, 24.0
        wide, high = (pager.frame - (across - 1) * gap) / across, (pager.full - title - (down - 1) * gap) / down
        for n, (mid, ts, who, picture, nth, of, key) in enumerate(self.photos):
            place = n % (across * down)
            if place == 0:
                self.end_page()
                self.new_page()
                if n == 0:
                    self.bookmark("photos", f"Photos ({len(self.photos):,})", 0, top=True)
                self.canvas.setFillColor(look.text)
                heading = fonts.fit("Photos, continued" if n else "Photos", 13, 300, bold=True)
                fonts.draw(self.canvas, self.left, pager.y - 13, [heading], 13, 16, bold=True)
            x = self.left + (place % across) * (wide + gap)
            top = pager.y - title - (place // across) * (high + gap)
            scale = min(wide / picture.width, (high - caption) / picture.height, 1.0)
            w, h = picture.width * scale, picture.height * scale
            Photo(picture.path, w, h, before=0, after=0, key=f"p{key}", link=f"a{key}", border=look.rule).draw(self.canvas, fonts, x, top, wide)
            state = self.ctx.attachment_state(picture.attachment)
            saved = f"Saved as {self.ctx.copied[picture.attachment['id']]}" if state == "copied" else self.ctx.attachment_label(picture.attachment)
            first = f"No. {mid}" + (f", photo {nth} of {of}" if of > 1 else "") + f"  ·  {isolated(picture.attachment['name'] or 'Photo')}"
            stamp = self.ctx.clock.stamp(ts) or "no date stored"
            y = top - h - 11
            self.canvas.setFillColor(look.text)
            fonts.draw(self.canvas, x, y, [fonts.fit(first, 8.5, wide, bold=True)], 8.5, 11, bold=True)
            self.canvas.setFillColor(look.quiet)
            fonts.draw(self.canvas, x, y - 11, [fonts.fit(x, 8, wide) for x in (who, stamp, saved)], 8, 11)
        self.photos = []


@dataclass
class _Picture:
    attachment: dict
    path: Optional[Path] = None  # None when the file can't be read as a picture
    width: int = 0
    height: int = 0
    bytes: int = 0


def _picture(a: dict, found: tuple, cache: Path, edge: int, gray: bool) -> _Picture:
    from reportlab.lib.utils import ImageReader

    made = browser_image(found[0], found[1], cache, max_edge=edge, gray=gray)  # raises when the disk is full
    if not made:
        return _Picture(a)
    try:
        width, height = ImageReader(str(made[0])).getSize()
    except Exception:
        return _Picture(a)
    return _Picture(a, made[0], width, height, made[0].stat().st_size) if width and height else _Picture(a)


register(Exporter("pdf", "PDF", write_pdfs, Settings, order=50, per_conversation=("PDF", ".pdf"),
                  detail="For printing, records and court. Bubbles or a numbered transcript, with page and Bates numbers if you like."))
