"""Excel workbooks: messages with real dates, conversations, attachments with links, and numbers.

Every text is written as text, never as a formula. What doesn't fit goes on: a text longer than a
cell can hold continues in the next row, and a sheet that is full continues in another. Messages are
written row by row (XlsxWriter's constant_memory), so the size of a conversation doesn't matter.
"""

from __future__ import annotations

import pickle
import tempfile
import unicodedata
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterator, Optional, Sequence

from .. import __version__, describe
from ..clock import Clock
from ..describe import ATTACHMENT_STATES, MISSING_REASONS
from ..media import browser_image
from ..selection import attachment_type
from ..settings import Block, option
from ..windows_support import longpath, remove
from . import Problem
from .registry import Exporter, register
from .wording import app_of, edit_lines, own_text, reactions, reply_line, status_lines, unsent_line

# Excel's limits. A line break counts as one of the 253 that a cell can show.
MAX_ROWS = 1_048_576
MAX_TEXT = 32_767  # UTF-16 units
MAX_BREAKS = 253
MAX_LINKS = 65_000  # for each sheet; Excel stops at 65,530

THUMB = 160  # pixels made, shown at half of it so that it is sharp


@dataclass(frozen=True)
class Settings(Block):
    files: str = option("one", "One workbook for everything, or one for each conversation", choices=("one", "per_conversation"))
    sheets: str = option("one", "In one workbook: all messages on one sheet, or a sheet for each conversation", choices=("one", "per_conversation"))
    pictures: bool = option(False, "Show small pictures of the photos on the sheet of attachments")


@dataclass(frozen=True)
class When:
    """A date cell; the text is for a date Excel can't hold."""

    moment: datetime
    text: str


@dataclass(frozen=True)
class Link:
    target: str
    text: str


@dataclass(frozen=True)
class Column:
    name: str
    width: float
    key: bool = False  # repeated on the rows that continue a long text, so that sorting and filtering keep them together


def _utf16(text: str) -> int:
    return len(text) + sum(c > "\uffff" for c in text)


def pieces(text: str) -> list[str]:
    """`text` cut into what a cell can hold. Joined again they are the same text."""
    if (len(text) * 2 <= MAX_TEXT or _utf16(text) <= MAX_TEXT) and text.count("\n") <= MAX_BREAKS:
        return [text]
    out, start = [], 0
    while start < len(text):
        end, units, breaks = start, 0, 0
        while end < len(text):
            units += 2 if text[end] > "\uffff" else 1
            breaks += text[end] == "\n"
            if units > MAX_TEXT or breaks > MAX_BREAKS:
                break
            end += 1
        if end < len(text):
            # Between two words if there is a place near the end, and never inside a combined character.
            cut = next((i for i in range(end, max(start, end - 200), -1) if text[i - 1].isspace()), end)
            if cut == end and not text[end - 1].isspace():
                while cut > max(start + 1, end - 50) and (unicodedata.combining(text[cut]) or text[cut] in "\u200d\ufe0f"
                                                          or text[cut - 1] == "\u200d" or "\U0001f3fb" <= text[cut] <= "\U0001f3ff"):
                    cut -= 1
            end = cut
        out.append(text[start:end])
        start = end
    return out


def sheet_name(title: str, used: set[str]) -> str:
    """A name Excel accepts: 31 UTF-16 units, without []:*?/\\ or an apostrophe at an end, and not taken."""
    clean = " ".join("".join(" " if c in "[]:*?/\\" or not c.isprintable() and c not in "\u200d" else c for c in title).split()).strip("'") or "Conversation"
    n = 1
    while True:
        end = "" if n == 1 else f" ({n})"
        name = clean
        while _utf16(name) + len(end) > 31:
            name = name[:-1]
        name = name.rstrip(" '\u200d") + end
        if name.casefold() not in used and name.casefold() != "history":
            used.add(name.casefold())
            return name
        n += 1


def _reference(sheet: str, row: int) -> str:
    return "internal:'" + sheet.replace("'", "''") + f"'!A{row + 1}"


def _external(path: str) -> str:
    """A file next to the workbook. Excel wants these characters written as codes; the library does so
    itself, but not when a name happens to look as if that were done already."""
    return "external:" + "".join(f"%{ord(c):02X}" if c in ' %#"<>[]^`{}' else c for c in path)


class Book:
    """A workbook being written, with its formats."""

    def __init__(self, path: Path, title: str, exported: datetime, clock: Clock, tmp: str) -> None:
        import xlsxwriter

        self.book = xlsxwriter.Workbook(longpath(path), {"constant_memory": True, "tmpdir": tmp, "strings_to_formulas": False,
                                                    "strings_to_numbers": False, "strings_to_urls": False})
        self.book.set_properties({"title": title, "author": f"Unbubble {__version__}", "created": exported})
        self.used: set[str] = set()
        self.unlinked = 0  # links that were written as plain text
        self.closed = False
        top = {"valign": "top"}
        self.text = self.book.add_format({**top, "text_wrap": True})
        # Shown with an apostrophe in Excel, so that it stays text even when somebody edits the cell.
        self.quoted = self.book.add_format({**top, "text_wrap": True, "quote_prefix": True})
        self.number = self.book.add_format({**top, "num_format": "#,##0"})
        self.date = self.book.add_format({**top, "num_format": f"yyyy-mm-dd {'h' if clock.hours == 12 else 'hh'}:mm{':ss' if clock.seconds else ''}{' AM/PM' if clock.hours == 12 else ''}"})
        self.left = self.book.add_format({**top, "align": "left", "num_format": "#,##0"})
        self.left_date = self.book.add_format({**top, "align": "left", "num_format": self.date.num_format})
        self.link = self.book.add_format({**top, "text_wrap": True, "font_color": "#0563C1", "underline": 1})
        self.head = self.book.add_format({**top, "bold": True, "bg_color": "#E8E8EA", "bottom": 1, "text_wrap": True})
        self.title = self.book.add_format({**top, "bold": True, "font_size": 14})
        self.bold = self.book.add_format({**top, "bold": True, "text_wrap": True})

    def sheet(self, name: str):
        return self.book.add_worksheet(sheet_name(name, self.used))

    def abandon(self) -> None:
        """Let go of the temporary files. Windows can't delete them, and the messages in them, while they are open."""
        for sheet in self.book.worksheets():
            sheet._opt_close()

    def close(self) -> None:
        self.book.close()
        self.closed = True

    def put(self, sheet, row: int, col: int, value: Any, style: Any = None) -> None:
        if value is None or value == "":
            return
        if isinstance(value, When):
            sheet.write_datetime(row, col, value.moment, style or self.date)
        elif isinstance(value, Link):
            # The library writes nothing at all for a link that it refuses, such as a very long one.
            if sheet.hlink_count >= MAX_LINKS or sheet.write_url(row, col, value.target, self.link, value.text) != 0:
                self.unlinked += 1
                self.put(sheet, row, col, value.text)
        elif isinstance(value, (bool, int, float)):
            sheet.write_number(row, col, value, style or self.number)
        else:
            formula = value.lstrip()[:1] in ("=", "+", "-", "@", "＝", "＋", "－", "＠") or value[:1] == "\t"
            if sheet.write_string(row, col, value, style or (self.quoted if formula else self.text)) != 0:
                raise ValueError("a cell can't hold this text")  # `pieces` makes sure that it can


class Table:
    """Rows under a frozen header with filters, going on in another sheet when one is full."""

    def __init__(self, book: Book, name: str, columns: Sequence[Column]) -> None:
        self.book, self.name, self.columns, self.sheets = book, name, columns, []
        self._open()

    def _open(self) -> None:
        n = len(self.sheets) + 1
        self.sheet = self.book.sheet(self.name if n == 1 else f"{self.name[:24]} {n}")
        self.sheets.append(self.sheet)
        self.sheet.freeze_panes(1, 0)
        for i, column in enumerate(self.columns):
            self.sheet.set_column(i, i, column.width)
            self.sheet.write_string(0, i, column.name, self.book.head)
        self.next = 1

    def add(self, values: Sequence[Any], height: Optional[float] = None) -> tuple[str, int]:
        """Write a row, or as many as its longest text needs. Returns the sheet and the first row."""
        cells = [pieces(v.replace("\r\n", "\n").replace("\r", "\n")) if isinstance(v, str) else [v] for v in values]
        n = max(map(len, cells))
        if self.next + n > MAX_ROWS:
            self._close()
            self._open()
        first = self.next
        for i in range(n):
            if height:
                self.sheet.set_row(first + i, height)
            for col, (column, cell) in enumerate(zip(self.columns, cells, strict=True)):
                value = cell[i] if i < len(cell) else cell[0] if column.key and len(cell) == 1 else None
                if column.name == PART and n > 1:
                    value = f"{i + 1} of {n}"
                self.book.put(self.sheet, first + i, col, value)
        self.next += n
        return self.sheet.name, first

    def _close(self) -> None:
        self.sheet.autofilter(0, 0, max(self.next - 1, 1), len(self.columns) - 1)

    close = _close


PART = "Part of a long text"


def _message_columns(zone: str) -> list[Column]:
    return [
        Column("Conversation", 22, True), Column(f"Time ({zone})", 22, True), Column("UTC offset", 11, True), Column("Sender", 20, True),
        Column("Direction", 16, True), Column("Text", 70), Column(PART, 9), Column("Attachments", 34), Column("Subject", 20), Column("Reply to", 34),
        Column("Reactions", 26), Column("Edits", 40), Column("Status", 34), Column("Notes", 36), Column("Effect", 12), Column("App", 12),
        Column("Service", 10, True), Column("From address", 20, True), Column("Sent to", 20, True), Column("Your number or address", 20, True),
        Column("Time (UTC)", 22, True), Column("Conversation id", 10, True), Column("Message id", 10, True), Column("Message GUID", 38, True),
    ]


def _attachment_columns(zone: str) -> list[Column]:
    return [
        Column("Conversation", 22, True), Column(f"Time ({zone})", 22, True), Column("UTC offset", 11, True), Column("Sender", 20, True), Column("Name", 34),
        Column("Saved file", 50), Column("State", 30), Column("Type", 12), Column("Media type", 18), Column("Bytes recorded by Messages", 14),
        Column("Conversation id", 10, True), Column("Message id", 10, True), Column("Attachment id", 10, True), Column("Picture", 20),
    ]


def _direction(m: dict) -> str:
    """Where a message went. "Sent" only when Messages has nothing against it."""
    if m["kind"] == "system":
        return "Update"
    if not m["from_me"]:
        return "Received"
    return describe.not_sent(m) or ("From you, not marked as sent" if m["send_state"] == "unconfirmed" else "Sent")


def _when(clock: Clock, ts: Optional[int]) -> Any:
    moment = clock.at(ts)
    if ts is None:
        return None
    if moment is None or not 1900 < moment.year < 9999:
        return clock.stamp(ts)  # Excel has no dates before 1900
    return When(moment.replace(tzinfo=None), clock.stamp(ts))


class _Writer:
    """What one workbook holds: the rows of its conversations and the sheets about them."""

    def __init__(self, ctx, settings: Settings, path: Path, title: str, up: str, tmp: str) -> None:
        self.ctx, self.settings, self.up, self.tmp = ctx, settings, up, tmp
        exported = Clock("UTC").at(ctx.exported_at).replace(tzinfo=None)
        self.book = Book(path, title, exported, ctx.clock, tmp)
        self.utc = Clock("UTC")
        self.summary = self.book.sheet("Summary")
        self.separate = settings.files == "one" and settings.sheets == "per_conversation"
        self.messages = None if self.separate else Table(self.book, "Messages", _message_columns(ctx.clock.zone_name))
        self.conversations = Table(self.book, "Conversations", [
            Column("Conversation", 34), Column("Kind", 14), Column("People", 60), Column("Messages in this workbook", 14), Column("Sent by you", 12),
            Column("Attachments", 12), Column("First", 22), Column("Last", 22), Column("Left out by the filter", 14), Column("Conversation id", 12)])
        self.attachments = Table(self.book, "Attachments", _attachment_columns(ctx.clock.zone_name))
        self.numbers: Optional[Table] = None
        self.failed: list[str] = []
        self.rows = 0  # messages written, those in two conversations counted twice
        self.spoiled = False  # it has some rows of a conversation, and not all
        self.without_link = 0
        self.no_picture: Counter = Counter()  # conversation -> photos that couldn't be read for a small picture

    # ---- rows, without writing anything ---------------------------------------------------

    def _message(self, t: dict, m: dict) -> tuple[list, list[list]]:
        ctx, clock = self.ctx, self.ctx.clock
        files = []
        for a in m["attachments"]:
            state = ctx.attachment_state(a)
            says = ATTACHMENT_STATES[state] or "copied"
            if state == "not_on_device" and a["missing_reason"] in MISSING_REASONS:
                says += f": {MISSING_REASONS[a['missing_reason']]}"
            if a["id"] in ctx.made_inert:
                says += ", with .txt added to its name"
            file = ctx.copied.get(a["id"])
            files.append([
                t["title"], _when(clock, m["ts"]), clock.offset(m["ts"]), m["sender_label"], a["name"] or "Attachment",
                Link(_external(self.up + file), file) if file else None, says, attachment_type(a["mime"], a["uti"], a["name"], a["is_sticker"]),
                a["mime"], a["bytes"], t["id"], m["id"], a["id"], None])
        text = own_text(m)
        if m["kind"] == "unsent":
            text = f"[{unsent_line(m, clock)}]"
        edits = "\n".join(f"{what}{': ' + wording if wording else ''}" for what, wording in edit_lines(m, clock))
        return [
            t["title"], _when(clock, m["ts"]), clock.offset(m["ts"]), m["sender_label"],
            _direction(m), text, None,
            "\n".join(ctx.attachment_label(a) for a in m["attachments"]), m["subject"], reply_line(m), "\n".join(reactions(m, clock)), edits,
            "\n".join(status_lines(m, clock)), "\n".join(describe.timed_notes(m, clock.stamp)), m["effect"], app_of(m), m["service"], m["handle"], m["sent_to"], m["line"],
            _when(self.utc, m["ts"]), t["id"], m["id"], m["guid"]], files

    # ---- writing --------------------------------------------------------------------------

    def add(self, t: dict) -> None:
        """Everything is read and made ready first, small pictures too: a row can't be taken back once it is in
        the workbook. If writing the rows fails all the same, the workbook is `spoiled`."""
        with tempfile.TemporaryFile(dir=self.tmp) as spool:
            n = 0
            for m in self.ctx.archive.iter_thread(t["id"]):
                row, files = self._message(t, m)
                pickle.dump((row, [(f, self._picture(f)) for f in files]), spool)
                n += 1
            spool.seek(0)
            self.spoiled = True
            table = self.messages or Table(self.book, t["title"], _message_columns(self.ctx.clock.zone_name))
            where = (table.sheet.name, table.next)
            for i in range(n):
                row, files = pickle.load(spool)
                rows = [self._file(f, picture) for f, picture in files]
                if rows and row[7]:
                    label = pieces(row[7])
                    if len(label) == 1:
                        only = files[0][0][5] if len(files) == 1 else None
                        row[7] = only and Link(only.target, row[7]) or Link(_reference(*rows[0]), row[7])
                before = self.book.unlinked
                at = table.add(row)
                self.without_link += self.book.unlinked - before
                if i == 0:
                    where = at
            if self.separate:
                table.close()
        self.conversations.add([
            Link(_reference(*where), t["title"]), "Group" if t["is_group"] else "One person",
            "\n".join(describe.person(p) for p in t["participants"]), n, t["from_me_count"], t["attachment_count"],
            _when(self.ctx.clock, t["first_ts"]), _when(self.ctx.clock, t["last_ts"]), t["left_out"], t["id"]])
        self.rows += n
        self.spoiled = False

    def _file(self, values: list, picture: Optional[str]) -> tuple[str, int]:
        at = self.attachments.add(values, height=66 if picture else None)
        if not picture and self._wants_picture(values):
            self.no_picture[values[0]] += 1
        if picture:
            self.attachments.sheet.insert_image(at[1], 13, picture, {
                "x_offset": 3, "y_offset": 3, "x_scale": 0.5, "y_scale": 0.5, "object_position": 1, "description": f"Small picture of {values[4]}"[:250]})
        return at

    def _wants_picture(self, values: list) -> bool:
        return bool(self.settings.pictures and values[7] in ("photo", "sticker") and values[5])

    def _picture(self, values: list) -> Optional[str]:
        """The small picture for a row of the attachments, made now; None when it has none or it can't be made."""
        found = self.ctx.archive.attachment_path(values[12]) if self._wants_picture(values) else None
        made = found and browser_image(found[0], found[1], self.ctx.archive.dir / "cache" / "xlsx", max_edge=THUMB)
        return str(made[0]) if made else None

    def add_numbers(self) -> None:
        self.numbers = Table(self.book, "Numbers", [
            Column("Number or address", 28), Column("Name", 26), Column("In contacts", 11), Column("Services", 16), Column("Messages from", 12),
            Column("Messages to", 12), Column("First", 22), Column("Last", 22), Column("As stored", 34)])
        clock = self.ctx.clock
        for n in self.ctx.archive.numbers():
            self.numbers.add([
                n["address"] or "one of: " + ", ".join(n["possible_addresses"] or ["unknown"]), n["name"], "Yes" if n["is_contact"] else "No",
                ", ".join(n["services"]), n["received"], n["sent"], _when(clock, n["first_ts"]), _when(clock, n["last_ts"]), "; ".join(n["stored_as"])])

    def finish(self, title: str, thread: Optional[dict] = None) -> None:
        ctx, about = self.ctx, self.ctx.about()
        for name, n in self.no_picture.items():
            ctx.limits.append(Problem("conversation", name, f"{describe.counted(n, 'photo')} couldn't be shown as a small picture, because "
                                      f"{'it' if n == 1 else 'they'} couldn't be read as {'a picture' if n == 1 else 'pictures'}. The link to "
                                      f"{'the' if n == 1 else 'each'} saved file is there.", "xlsx"))
        source = about["source"]
        # What is in this workbook, not what was chosen: a conversation can have failed.
        written = {"messages": ctx.archive.messages_in(ctx.written.get("xlsx", ())), "conversations": len(ctx.written.get("xlsx", ()))}
        # A message in two conversations has a row in each, so the rows are more than the messages.
        again = 0 if thread else self.rows - written["messages"]
        left_out = thread["left_out"] if thread else about["messages_left_out"]
        rows: list[tuple[str, Any]] = [
            ("Made by", about["made_by"]), (f"Exported ({ctx.clock.zone_name})", _when(ctx.clock, ctx.exported_at)),
            ("Source", source.get("device_name") or source.get("label") or "Messages"), ("Time zone", ctx.clock.zone_name),
            *([] if thread else [("Conversations", written["conversations"])]), ("Messages", self.rows),
            *([("Counted again", f"{again:,} of these messages, because they are in more than one conversation")] if again else []),
            ("Messages left out by the filter", left_out)]
        if self.failed:
            rows.append(("Not complete", describe.incomplete_line("Written here", written, about["messages"], about["conversations"])))
        if thread and ctx.excerpt(thread):
            rows.append(("Excerpt", ctx.excerpt(thread)))
        rows += [("About the source", line) for line in about["about_the_source"]]
        rows += [("Filter", line.strip()) for line in about["filter"] or ["None: every message in the archive is included."]]
        rows += [("Not written", f"{name}. See Export report.txt.") for name in self.failed]
        tables = [x for x in (self.messages, self.conversations, self.attachments, self.numbers) if x]
        rows += [("Sheet", Link(_reference(s.name, 0), s.name)) for table in tables for s in table.sheets]
        rows += [
            ("How to read this", "Times are on the clock of the time zone above. The column UTC offset tells apart the two same hours of an autumn night."),
            ("", f"A text longer than a cell can hold goes on in the next rows, which have the same message id and a number in the column {PART}."),
            ("", "Texts are stored as text, never as formulas. Export report.txt lists anything that couldn't be saved."),
            ("", "Links to files work while this workbook stays in the folder of the export.")]
        if self.without_link:
            rows.append(("", f"{self.without_link:,} attachment cells on the sheets of messages have no link, because Excel allows 65,530 on a sheet, and none that is very long."
                             " The sheet Attachments has every saved file."))
        self.summary.set_column(0, 0, 32)
        self.summary.set_column(1, 1, 90)
        self.summary.write_string(0, 0, title[:MAX_TEXT // 2], self.book.title)
        at = 2
        for name, value in rows:
            for i, part in enumerate(pieces(value) if isinstance(value, str) else [value]):
                self.book.put(self.summary, at, 0, "" if i else name, self.book.bold)
                self.book.put(self.summary, at, 1, part, self.book.left if isinstance(part, int) else self.book.left_date if isinstance(part, When) else None)
                at += 1
        for table in tables:
            table.close()
        self.summary.activate()
        self.book.close()


@contextmanager
def _workbook(ctx, settings: Settings, path: Path, title: str, up: str) -> Iterator[_Writer]:
    """A workbook that is saved at the end, unless something goes wrong or it is left unfinished. `up` leads
    from it to the export's folder."""
    with tempfile.TemporaryDirectory(prefix="unbubble-xlsx-", ignore_cleanup_errors=True) as tmp:
        writer = _Writer(ctx, settings, path, title, up, tmp)
        try:
            yield writer
        finally:
            if not writer.book.closed:
                writer.book.abandon()


def _write_all(ctx, settings: Settings, path: Path, failed: set[int], say: Callable[[int, dict], None]) -> bool:
    """One workbook with all conversations but the `failed` ones. False when another failed with some of its rows
    already in the workbook. It is in `failed` then, and the workbook, which isn't saved, has to be made again."""
    source = ctx.archive.manifest
    title = f"Messages from {source.get('device_name') or source.get('label') or 'this archive'}"
    ctx.written.pop("xlsx", None)
    with _workbook(ctx, settings, path, title, "") as writer:
        for i, t in enumerate(ctx.threads):
            say(i, t)
            if t["id"] not in failed:
                with ctx.conversation(t, "xlsx", lambda t=t: failed.add(t["id"])):
                    writer.add(t)
                if writer.spoiled:
                    return False
            if t["id"] in failed:
                writer.failed.append(t["title"])
        writer.add_numbers()
        writer.finish(title)
    return True


def write_xlsx(ctx, settings: Settings, progress: Callable[[float, str], None]) -> None:
    def say(i: int, t: dict) -> None:
        progress(i / max(len(ctx.threads), 1), f"Writing Excel · {t['title']}")

    if settings.files == "one":
        final = ctx.root / "Messages.xlsx"
        partial = ctx.root / "Messages.xlsx.part"
        failed: set[int] = set()
        while not _write_all(ctx, settings, partial, failed, say):
            pass
        ctx.place(partial, final)
        return
    out = ctx.root / "Excel"
    out.mkdir(parents=True, exist_ok=True)
    for i, t in enumerate(ctx.threads):
        say(i, t)
        name = ctx.thread_dirs[t["id"]]
        partial = out / f"{name}.part"
        with ctx.conversation(t, "xlsx", lambda partial=partial: remove(partial)):
            with _workbook(ctx, settings, partial, t["title"], "../") as writer:
                writer.add(t)
                writer.finish(t["title"], t)
            ctx.place(partial, out / f"{name}.xlsx")


def _files(settings: Settings) -> Optional[tuple[str, str]]:
    return ("Excel", ".xlsx") if settings.files == "per_conversation" else None


register(Exporter("xlsx", "Excel workbook", write_xlsx, Settings, order=45, per_conversation=_files,
                  detail="Sheets for messages, conversations, attachments and numbers, with real dates and filters."))
