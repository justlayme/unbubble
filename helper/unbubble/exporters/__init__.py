"""Exports: a browsable offline HTML archive, PDF, Excel, text, JSON, CSV, RSMF and the attachments.

`export` writes what an `ExportOptions` asks for. To add a format, see `registry.py`.

Layout of an export folder (always a new one, so two runs never mix):

    <Device> — 2026-10-15 14.02/
      Open Messages.html        ← the browsable archive (works offline, any browser)
      viewer/                   ← its data files
      PDF/<Conversation>.pdf, or PDF/<Conversation>/<Conversation>, part 1 of 3.pdf, or one PDF for all
      Data/threads.json, Data/messages.csv, Data/threads.csv, Data/json/<Conversation>.json
      Messages.xlsx, or Excel/<Conversation>.xlsx
      Text/<Conversation>.txt, or Messages.txt
      RSMF/<Conversation>/<Conversation> <day>.rsmf
      Attachments/<Conversation>/<file>
      Attachments index.csv
      Export report.txt         ← what is in the export, and anything that isn't and why
      Evidence/, SHA256SUMS.txt ← with the evidence record: see evidence.py
"""

from __future__ import annotations

import errno
import os
import re
import shutil
import tempfile
import time
import unicodedata
from contextlib import closing, contextmanager, suppress
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Iterator, Optional

from .. import __version__, describe
from ..archive import Archive, SelectedArchive
from ..clock import Clock
from ..selection import NothingSelected, SelectionError, describe_filter
from ..settings import OptionsError
from ..util import DiskNames, iso_from_ms, safe_filename
from ..windows_support import longpath, remove, remove_folder, stored_file
from .registry import Exporter, exporters, register
from .wording import without_folders

if TYPE_CHECKING:
    from ..options import ExportOptions

__all__ = ["ExportContext", "ExportResult", "Exporter", "ExportFailed", "NotRemoved", "NothingSelected", "Problem", "SelectionError",
           "Stopped", "check", "export", "exporters", "plan", "preview_pdf", "register"]

PDF_INDEX = "Index of PDF files.csv"
NOTHING = "No message matches, so there is nothing to export"
Progress = Callable[[float, str], None]


# Nothing else can be written after these, so they stop the export instead of being reported.
_FATAL = {getattr(errno, name) for name in ("ENOSPC", "EDQUOT", "EROFS") if hasattr(errno, name)}


class Stopped(BaseException):
    """The person stopped the export. Not an Exception, so that no step mistakes it for a failure of its own."""


class ExportFailed(OSError):
    """The export ended before it was complete. `left` is the folder with what was written until then."""

    def __init__(self, cause: Exception, left: Path) -> None:
        reason = (cause.strerror if isinstance(cause, OSError) else None) or " ".join(str(cause).split()) or type(cause).__name__
        super().__init__(getattr(cause, "errno", None), f"{reason.rstrip('.')}. What was written before that is in {left} and isn't complete")
        self.left = left

    def __str__(self) -> str:
        return str(self.strerror)


class NotRemoved(ExportFailed):
    """The person stopped the export, but some of what was written is still there."""

    def __init__(self, cause: Exception, left: list[Path]) -> None:
        super().__init__(cause, left[0])
        self.strerror = ("The export was stopped, but some of its files couldn't be deleted. Another program may have one open. "
                         f"Delete this yourself: {', '.join(map(str, left))}")


@dataclass(frozen=True)
class Problem:
    # "conversation" (not written in one format), "attachment" (not copied), "signature" (not made), "package" (no ZIP)
    # or "leftover" (something unfinished that couldn't be deleted)
    kind: str
    what: str
    reason: str
    format: Optional[str] = None


@dataclass
class ExportResult:
    root: Path
    threads: int
    problems: list[Problem]
    limits: list[Problem] = field(default_factory=list)  # written, but not as the phone shows it
    messages: int = 0  # each counted once, however many conversations it is in
    left_out: int = 0  # by the filter
    record: dict = field(default_factory=dict)  # of the evidence record: its hash, and the ZIP (see evidence.py)
    # Sentences on formats that have fewer messages than were chosen: "Plain text: 2 of 7 messages, 1 of 2 conversations"
    incomplete: list[str] = field(default_factory=list)

    def problem_dicts(self) -> list[dict]:
        return [asdict(p) for p in self.problems]


@dataclass
class ExportContext:
    archive: SelectedArchive  # holds only the selected messages
    root: Path
    threads: list[dict]  # the conversations with any of them; `left_out` is how many are missing
    options: "ExportOptions"
    clock: Clock  # for every time that is shown
    exported_at: int  # UTC milliseconds
    progress: Progress
    thread_dirs: dict[int, str] = field(default_factory=dict)
    # attachment id -> path relative to export root (only for copied files)
    copied: dict[int, str] = field(default_factory=dict)
    copy_failed: set[int] = field(default_factory=set)
    # ids of copied files whose name got .txt added, because a browser would have run them
    made_inert: set[int] = field(default_factory=set)
    problems: list[Problem] = field(default_factory=list)
    # conversations that were written, but not with every character as the phone shows it
    limits: list[Problem] = field(default_factory=list)
    remarks: list[str] = field(default_factory=list)  # sentences for the report on how something was written
    # exporter -> how many files it wrote, when that isn't one for each conversation
    file_counts: dict[str, int] = field(default_factory=dict)
    record: dict = field(default_factory=dict)  # what the evidence record tells the person who made the export
    # exporter -> the conversations it has written
    written: dict[str, list[int]] = field(default_factory=dict)
    # Raises `Stopped` when the person stopped the export. For steps too long to wait for the next `progress`.
    check_stop: Callable[[], None] = lambda: None
    beside: list[Path] = field(default_factory=list)  # unfinished files next to the folder that couldn't be deleted yet

    @property
    def formats(self) -> set[str]:
        return set(self.options.formats)

    @property
    def include_attachments(self) -> bool:
        return self.options.include_attachments

    def filter_lines(self) -> list[str]:
        """The filter in sentences; empty when every message is included."""
        return describe_filter(self.archive.resolved, self.clock)

    def excerpt(self, thread: dict) -> str:
        """A sentence saying that this conversation isn't whole, or nothing."""
        return describe.excerpt(thread["message_count"], thread["left_out"])

    def source_lines(self) -> list[str]:
        """What a reader has to know about where these messages are from; usually nothing."""
        return describe.recording_lines(self.archive.manifest, self.archive.changed_by_hand())

    def written_counts(self) -> dict[str, dict]:
        """{format: {"messages", "conversations"}}: what each format really has. Without the ones that
        write no messages."""
        return {name: {"messages": self.archive.messages_in(self.written.get(name, ())), "conversations": len(self.written.get(name, ()))}
                for name, x in exporters().items() if name in self.formats and x.has_messages and not x.needs_others}

    def incomplete(self) -> list[str]:
        """A sentence for each format that has fewer messages than were chosen."""
        everything = {"messages": self.archive.totals["messages"], "conversations": len(self.threads)}
        return [describe.incomplete_line(exporters()[name].label, n, **everything) for name, n in self.written_counts().items() if n != everything]

    def about(self) -> dict:
        """What this export is, for the machine-readable formats."""
        source = self.archive.manifest
        options = self.options.to_dict(secrets=False)
        # Who prepared the evidence record, for which case and with whose certificate stays in the record.
        options["settings"] = {name: x for name, x in options["settings"].items() if not exporters()[name].needs_others}
        return {
            "made_by": f"Unbubble {__version__}", "exported": iso_from_ms(self.exported_at), "time_zone": self.clock.zone_name,
            "source": {**{k: source.get(k) for k in ("label", "device_name", "model", "ios", "source", "created")},
                       "format_version": self.archive.format_version},
            "about_the_source": self.source_lines(), "filter": self.filter_lines(), "conversations": len(self.threads), "messages": self.archive.totals["messages"],
            "messages_left_out": self.archive.totals["left_out"], "options": options,
        }

    def utc(self, ts: Optional[int]) -> Optional[str]:
        """A time for machines, in UTC: "2024-03-01T21:04:22Z". Without seconds when the source has none."""
        text = iso_from_ms(ts)
        return text if text is None or self.clock.seconds else re.sub(r"(T\d\d:\d\d):00(\.0+)?", r"\1", text)

    def attachment_state(self, a: dict) -> str:
        """One of describe.ATTACHMENT_STATES: absent from the phone, left out and failed are different facts."""
        if a["id"] in self.copied:
            return "copied"
        if a["missing"]:
            return "not_on_device"
        return "left_out" if not self.include_attachments else "copy_failed"

    def attachment_label(self, a: dict) -> str:
        return describe.attachment_label(a["name"], self.attachment_state(a), a["missing_reason"])

    def address_shower(self, thread: dict) -> Callable[[dict], Optional[str]]:
        """A function giving "from +1555…" or "to +1555…" for the messages whose address the reader
        can't tell from the page: all of them when the conversation joins chats with several
        addresses of one person, else those of people who wrote from more than one."""
        several = {p for p, used in self.archive.sender_addresses(thread["id"]).items() if len(used) > 1}
        merged = self.archive.merges_addresses(thread["id"])

        def show(m: dict) -> Optional[str]:
            if m["from_me"]:
                return f"to {m['sent_to']}" if merged and m["sent_to"] else None
            return f"from {m['handle']}" if m["handle"] and (merged or m["sender_id"] in several) else None

        return show

    @contextmanager
    def unfinished(self, fmt: str) -> Iterator[Path]:
        """A folder for what one format hasn't finished yet. It is beside the folders of the formats and
        not in one, because there any name can be that of a conversation: "A.part" too."""
        folder = self.root / f"{fmt}.part"
        os.mkdir(longpath(folder))
        try:
            yield folder
        except BaseException:
            shutil.rmtree(longpath(folder), ignore_errors=True)
            raise
        try:
            remove_folder(folder)
        except OSError as e:
            self.problems.append(Problem("leftover", folder.name, f"this folder has parts of conversations that aren't finished, and couldn't be deleted: {e.strerror or e}", fmt))

    def place(self, partial: Path, final: Path) -> None:
        """Move a finished file into place. Never over another one: that would be a conversation
        disappearing from the export."""
        if os.path.lexists(longpath(final)):
            raise FileExistsError(errno.EEXIST, f"{final.name} was already written for another conversation")
        os.replace(longpath(partial), longpath(final))

    @contextmanager
    def conversation(self, thread: dict, fmt: str, undo: Callable[[], None] = lambda: None) -> Iterator[None]:
        """Write one conversation in one format. If that fails, `undo` removes what was half
        written, the failure is reported, and the other conversations carry on."""
        try:
            yield
        except Exception as e:
            undo()
            if isinstance(e, OSError) and e.errno in _FATAL:
                raise
            reason = " ".join(without_folders(str(e)).split())[:300]
            self.problems.append(Problem("conversation", thread["title"], f"{type(e).__name__}: {reason}", fmt))
        else:
            self.written.setdefault(fmt, []).append(thread["id"])


def _same_file(name: str) -> str:
    """Names with the same key can be one file: macOS and Windows ignore case, and macOS also how an
    accent is encoded."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFD", name).casefold())


def _unique_names(threads: list[dict], on_disk: DiskNames) -> dict[int, str]:
    """A name for the file or folder of each conversation, which the disk accepts. The first
    with a title gets it as it is; a numbered name never takes one that is another conversation's own title.
    A PDF folder has the files of some conversations and folders of others, so "A.pdf" can't be the folder
    of one and the file of "A"."""
    def taken_by(name: str) -> set[str]:
        return {_same_file(name), _same_file(f"{name}.pdf")}

    bases = {t["id"]: on_disk(unicodedata.normalize("NFC", safe_filename(t["title"], 60))) for t in threads}
    titles = set().union(*map(taken_by, bases.values()))
    used = {_same_file(PDF_INDEX)}
    names: dict[int, str] = {}
    for tid, base in bases.items():
        name, n = base, 1
        while taken_by(name) & used or (n > 1 and taken_by(name) & titles):
            n += 1
            name = f"{base} ({n})"
        used |= taken_by(name)
        names[tid] = name
    return names


# ---- attachments a browser would run ------------------------------------------------------------
#
# The offline page is a local file, and a script in another local file next to it can load the page's
# data. So a web page or SVG that somebody sent must not be stored under a name a browser runs.

_ACTIVE_SUFFIX = re.compile(r"\.(x?html?|xht|[sp]html?|hta|svgz?|mht|mhtml|webarchive|xml|xslt?|rss|atom|rdf|wsf)$", re.I)
_ACTIVE_MIME = re.compile(r"html|svg|[/+]xml\b|multipart/related|mimearchive|webarchive", re.I)
_MARKUP = re.compile(rb"\s*<[a-z!?]", re.I)


def _runs_in_a_browser(src: Path, name: str, mime: Optional[str]) -> bool:
    if name.lower().endswith(".txt"):
        return False
    if _ACTIVE_SUFFIX.search(name) or _ACTIVE_MIME.search(mime or ""):
        return True
    # A browser looks inside a file whose name says nothing, in any of these encodings.
    with open(longpath(src), "rb") as fh:
        head = fh.read(4096)
    return bool(_MARKUP.match(head.replace(b"\0", b"").removeprefix(b"\xef\xbb\xbf").lstrip(b"\xff\xfe")))


def _attachment_name(name: str, limit: int = 100) -> str:
    """A safe name that keeps its extension however long it is."""
    stem, dot, suffix = safe_filename(name, 10_000).rpartition(".")
    if dot and stem and len(suffix) <= 12:
        return f"{safe_filename(stem, limit - len(suffix) - 1)}.{suffix}"
    return safe_filename(name, limit)


def copy_attachments(ctx: ExportContext, pretend: bool = False) -> None:
    """Copy the files of the selected messages. `pretend` only finds out where they would go, for a preview."""
    total = sum(t["attachment_count"] for t in ctx.threads) or 1
    done = 0
    on_disk = DiskNames(ctx.root)
    prefixes = [(x.attachment_prefix, ctx.options.settings[name]) for name, x in exporters().items() if name in ctx.formats and x.attachment_prefix]
    for t in ctx.threads:
        if not t["attachment_count"]:
            continue
        folder = ctx.root / "Attachments" / ctx.thread_dirs[t["id"]]
        for row in ctx.archive.thread_attachments(t["id"]):
            done += 1
            ctx.check_stop()
            if row["missing"] or row["id"] in ctx.copied or row["id"] in ctx.copy_failed:
                continue  # not on the device, or handled with another conversation it is also in
            src = stored_file(row["src_path"])
            name = on_disk(_attachment_name(row["name"] or Path(row["src_path"]).name))
            prefix = on_disk(safe_filename(" ".join(words), 60)) + " " if (words := [w for f, x in prefixes if (w := f(ctx, x, t, row))]) else ""
            dest = folder / f"{prefix}{row['id']}-{name}"
            try:
                if src is None:
                    raise FileNotFoundError(errno.ENOENT, "it was there when the messages were read, but isn't any more")
                if _runs_in_a_browser(src, name, row["mime"]):
                    dest = dest.with_name(dest.name + ".txt")
                    ctx.made_inert.add(row["id"])
                if not pretend:
                    os.makedirs(longpath(folder), exist_ok=True)
                    shutil.copy2(src, longpath(dest))
            except OSError as e:
                if e.errno in _FATAL:
                    raise
                ctx.copy_failed.add(row["id"])
                ctx.made_inert.discard(row["id"])
                ctx.problems.append(Problem("attachment", f"{row['name'] or name} in {t['title']}", e.strerror or without_folders(str(e))))
                try:
                    if not pretend:
                        os.unlink(longpath(dest))  # never leave half a file
                except OSError:
                    pass
                continue
            ctx.copied[row["id"]] = dest.relative_to(ctx.root).as_posix()
            if done % 50 == 0:
                ctx.progress(0.05 + 0.25 * done / total, f"Copying attachments ({done:,} of {total:,})")


def new_folder(parent: Path, name: str) -> Path:
    """Create a folder that did not exist before, numbering it if the name is taken."""
    parent.mkdir(parents=True, exist_ok=True)
    name = DiskNames(parent)(name)
    n = 1
    while True:
        root = parent / (name if n == 1 else f"{name} ({n})")
        try:
            root.mkdir()
            return root
        except FileExistsError:
            n += 1


def _open(archive: Archive, options: "ExportOptions") -> tuple[SelectedArchive, list[dict]]:
    chosen = archive.select(options.selection, options.make_clock())
    threads = chosen.threads()
    if not threads:
        chosen.close()
        raise NothingSelected(NOTHING)
    return chosen, threads


def plan(archive: Archive, options: "ExportOptions") -> dict:
    """What `export` would save with these options, without writing anything."""
    clock = options.make_clock()
    with closing(archive.select(options.selection, clock)) as chosen:
        threads = chosen.threads()
        files: dict[int, tuple] = {}
        for t in threads:
            for a in chosen.thread_attachments(t["id"]) if t["attachment_count"] else ():
                files[a["id"]] = (bool(a["missing"]), a["bytes"] or 0)
        return {
            "conversations": len(threads), "messages": chosen.totals["messages"], "left_out": chosen.totals["left_out"],
            # Left out only because Messages didn't store what the filter goes by, and what to say about it.
            "undated_left_out": chosen.totals["unjudged"].get("dates", 0), "unjudged": chosen.totals["unjudged"],
            "unjudged_lines": describe.unjudged_lines(chosen.totals["unjudged"]),
            "attachments": {"on_device": sum(not m for m, _ in files.values()), "missing": sum(m for m, _ in files.values()),
                            # As Messages recorded it, for the files that would be copied.
                            "bytes": sum(b for m, b in files.values() if not m), "included": options.include_attachments},
            "filter": describe_filter(chosen.resolved, clock), "time_zone": clock.zone_name, "formats": list(options.formats),
            "threads": [{k: t[k] for k in ("id", "title", "is_group", "message_count", "left_out", "attachment_count", "first_ts", "last_ts")}
                        for t in threads],
        }


def check(options: "ExportOptions") -> None:
    """Find out now what would otherwise fail at the end, such as a certificate that can't be opened."""
    for name in options.formats:
        if prepare := exporters()[name].prepare:
            try:
                prepare(options.settings[name])
            except OptionsError as e:
                raise e.inside(f"settings.{name}") from None


def _source_name(archive: Archive) -> str:
    return archive.manifest.get("device_name") or archive.manifest.get("label") or "Messages"


def _give_up(root: Path) -> Path:
    """Name the folder of a failed export so that nobody takes it for a whole one."""
    n = 1
    while True:
        left = root.with_name(f"{root.name} (not complete{f' {n}' if n > 1 else ''})")
        if not os.path.lexists(longpath(left)):
            break
        n += 1
    try:
        os.rename(longpath(root), longpath(left))
        return left
    except OSError:
        return root  # a program has one of the files open


def _take_away(root: Path, beside: list[Path]) -> None:
    """Delete what a stopped export wrote. Whoever stopped it is told that it is gone, so it has to be."""
    left: list[Path] = []
    why: Optional[OSError] = None
    try:
        remove_folder(root)
    except OSError as e:
        left, why = [_give_up(root)], e
    for path in beside:
        try:
            remove(path)
        except OSError as e:
            left, why = [*left, path], why or e
    if why:
        raise NotRemoved(why, left) from why


def export(archive: Archive, dest_root: Path, options: "ExportOptions", progress: Progress = lambda f, s: None,
           stop: Callable[[], bool] = lambda: False) -> ExportResult:
    """Save the selected messages in a new folder inside `dest_root`. When `stop` says so, the folder
    is removed again and `Stopped` is raised, or `NotRemoved` when some of it can't be. When the export
    fails as a whole, the folder stays with "(not complete)" in its name and `ExportFailed` is raised."""
    check(options)
    chosen, threads = _open(archive, options)
    with closing(chosen):
        def check_stop() -> None:
            if stop():
                raise Stopped

        def say(fraction: float, message: str) -> None:
            check_stop()
            progress(fraction, message)

        root = new_folder(dest_root, safe_filename(f"{_source_name(archive)} — {time.strftime('%Y-%m-%d %H.%M')}", 100))
        ctx = ExportContext(chosen, root, threads, options, _clock(chosen, options), int(time.time() * 1000), say, check_stop=check_stop)
        try:
            ctx.thread_dirs = _unique_names(threads, DiskNames(root))
            result = _write(ctx)
        except Exception as e:
            for path in ctx.beside:
                with suppress(OSError):
                    remove(path)
            raise ExportFailed(e, _give_up(root)) from e
        except BaseException:  # stopped: this folder was made just now, and only for this
            _take_away(root, ctx.beside)
            raise
        progress(1.0, "Export complete")  # too late to stop: everything is in place, also what is next to the folder
        return result


def _clock(archive: Archive, options: "ExportOptions") -> Clock:
    """A recording shows no seconds, so none are shown of it either."""
    clock = options.make_clock()
    # A copy of the setting, not of the zone: `of_the_computer` has them again.
    clock.seconds = archive.manifest.get("source") != "screen_recording"
    return clock


def _write(ctx: ExportContext) -> ExportResult:
    options, progress = ctx.options, ctx.progress
    progress(0.02, "Preparing export")
    if options.include_attachments:
        copy_attachments(ctx)
    steps = [x for name, x in exporters().items() if name in options.formats]
    first = [x for x in steps if not x.needs_others]
    for i, exporter in enumerate(steps):
        if i == len(first):
            _finish(ctx, first)
        start, span = 0.3 + 0.68 * i / len(steps), 0.68 / len(steps)
        exporter.write(ctx, options.settings[exporter.name], lambda f, msg, start=start, span=span: progress(start + span * f, msg))
    if len(first) == len(steps):
        _finish(ctx, first)
    totals = ctx.archive.totals
    return ExportResult(ctx.root, len(ctx.threads), ctx.problems, ctx.limits, totals["messages"], totals["left_out"], ctx.record, ctx.incomplete())


def preview_pdf(archive: Archive, options: "ExportOptions", pages: int = 4, thread: Optional[int] = None) -> dict:
    """The first pages of a PDF that an export with these options would write, made by the same code: of
    the conversation `thread`, else of the first, or of all when they go into one PDF.
    `more` says that there is more than these. What is only known at the end of a file, such as its
    number of pages, is shown as "…" then. Nothing is copied or kept."""
    from .pdf import preview

    chosen, threads = _open(archive, options)
    with closing(chosen), tempfile.TemporaryDirectory(prefix="unbubble-preview-", ignore_cleanup_errors=True) as folder:
        names = _unique_names(threads, DiskNames(Path(folder)))  # of the whole export, so that a file is called what it will be called
        if options.settings["pdf"].files != "combined":
            threads = [next((t for t in threads if t["id"] == thread), threads[0])]
        ctx = ExportContext(chosen, Path(folder), threads, options, _clock(chosen, options), int(time.time() * 1000), lambda f, s: None, names)
        if options.include_attachments:
            # Every conversation starts on a new page, so no more of them than pages can come into view.
            copy_attachments(replace(ctx, threads=threads[:pages]), pretend=True)
        return preview(ctx, options.settings["pdf"], pages)


def _finish(ctx: ExportContext, written: list[Exporter]) -> None:
    ctx.check_stop()  # the last format may have written for long without asking
    check_files(ctx, written)
    write_report(ctx)


def check_files(ctx: ExportContext, written: list[Exporter]) -> None:
    """Count what is on the disk: one file for each conversation that wasn't reported as failed, or as
    many as the exporter says it wrote."""
    for exporter in written:
        if files := exporter.files_of(ctx.options.settings[exporter.name]):
            folder, suffix = files
            failed = sum(p.kind == "conversation" and p.format == exporter.name for p in ctx.problems)
            expected = ctx.file_counts.get(exporter.name, len(ctx.threads) - failed)
            found = sum(p.suffix == suffix for p in Path(longpath(ctx.root / folder)).rglob("*") if p.is_file())
            if found != expected:
                ctx.problems.append(Problem("conversation", "Some conversations",
                                            f"{expected:,} files were written but {found:,} are in the folder", exporter.name))


def write_report(ctx: ExportContext) -> None:
    summary = ctx.archive.summary()
    several = sum(t["message_count"] for t in ctx.threads) - ctx.archive.totals["messages"]
    lines = [f"Export of {describe.quoted(_source_name(ctx.archive))}",
             f"Made by Unbubble {__version__} on {ctx.clock.of_the_computer().stamp(ctx.exported_at)}",
             f"{describe.time_zone(ctx.clock.zone_name)}", describe.MESSAGE_NUMBERS, "",
             f"Conversations: {len(ctx.threads):,}",
             f"Messages: {sum(t['message_count'] for t in ctx.threads):,}"
             + (f" ({several:,} of them counted again, because they are in more than one conversation)" if several else ""),
             f"Formats: {', '.join(name for name in exporters() if name in ctx.formats)}"]
    if incomplete := ctx.incomplete():
        lines += ["Not every format has all of these messages. The part on what wasn't written has the reasons.", *(f"  {x}" for x in incomplete)]
    if source := ctx.source_lines():
        lines += ["", "About the source", *(f"  {x}" for x in source)]
    lines += ["", "Filter"]
    if filtered := ctx.filter_lines():
        lines += [f"  {x}" for x in filtered]
        lines += [f"  {x}" for x in describe.left_out_lines(ctx.archive.totals, ctx.archive.left_out_of([t["id"] for t in ctx.threads]))]
        if empty := len(ctx.options.selection.threads or ctx.threads) - len(ctx.threads):
            lines.append(f"  {empty:,} of the chosen conversations {'has' if empty == 1 else 'have'} no message that matches, and"
                         f" {'is' if empty == 1 else 'are'}n't in this export.")
    else:
        lines.append("  None: every message in the archive is included.")

    states: dict[str, int] = {}
    seen: set[int] = set()
    for t in ctx.threads:
        for row in ctx.archive.thread_attachments(t["id"]) if t["attachment_count"] else ():
            if row["id"] not in seen:
                seen.add(row["id"])
                state = ctx.attachment_state({"id": row["id"], "missing": row["missing"]})
                states[state] = states.get(state, 0) + 1
    if states:
        lines += ["", "Attachments"]
        lines += [f"  {states[s]:,} {text or 'copied'}" for s, text in describe.ATTACHMENT_STATES.items() if states.get(s)]
    if ctx.made_inert:
        lines.append(f"  {len(ctx.made_inert):,} of the copied files are web pages or similar, which could run and read this export"
                     " if opened in a browser. They have .txt added to their names; the content is unchanged.")

    lines += ["", "Not written"]
    if ctx.problems:
        for p in ctx.problems[:500]:
            where = f" ({p.format.upper()})" if p.format else ""
            lines.append(f"  {describe.quoted(p.what)}{where}: {p.reason}")
        if len(ctx.problems) > 500:
            lines.append(f"  and {len(ctx.problems) - 500:,} more")
    else:
        lines.append("  Nothing failed.")
    if ctx.remarks:
        lines += ["", "How it was written", *(f"  {x}" for x in ctx.remarks)]
    if ctx.limits:
        lines += ["", "Written, but not as the phone shows it"]
        lines += [f"  {describe.quoted(p.what)} ({(p.format or '').upper()}): {p.reason}" for p in ctx.limits]

    accounting = summary["stats"].get("accounting")
    lines += ["", "When the messages were read from the source (all conversations)"]
    if summary.get("source") == "screen_recording":
        lines.append("  There was no database to count rows in: the messages were read from a video.")
    elif accounting is None:
        lines.append("  This archive was made by an older Unbubble, which didn't count skipped or unreadable rows.")
    else:
        lines.append(f"  {accounting['source_rows']:,} rows: {accounting['messages']:,} messages, "
                     f"{accounting['reaction_rows']:,} reactions added or removed, "
                     f"{sum(accounting['skipped'].values()):,} skipped")
        for counts, words in ((accounting["skipped"], describe.SKIPPED), (accounting["unreadable"], describe.UNREADABLE),
                              ({k: accounting.get(k) for k in describe.OTHER_COUNTS}, describe.OTHER_COUNTS)):
            lines += [f"  {words.get(k, k)}: {n:,}" for k, n in counts.items() if n]
    (ctx.root / "Export report.txt").write_text(describe.page(lines) + "\n", encoding="utf-8")
