"""Exports: JSON + CSV, a browsable offline HTML archive, and one PDF per conversation.

Layout of an export folder (always a new one, so two runs never mix):

    <Device> — 2026-10-15 14.02/
      Open Messages.html        ← the browsable archive (works offline, any browser)
      viewer/                   ← its data files
      PDF/<Conversation>.pdf
      Data/threads.json, Data/messages.csv, Data/threads.csv, Data/json/<Conversation>.json
      Attachments/<Conversation>/<file>
      Export report.txt         ← what is in the export, and anything that isn't and why
"""

from __future__ import annotations

import errno
import os
import re
import shutil
import time
import unicodedata
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Iterator, Optional

from .. import describe
from ..archive import Archive
from ..util import safe_filename
from ..windows_support import longpath, stored_file

Progress = Callable[[float, str], None]
FORMATS = ("html", "pdf", "json", "csv")


# Nothing else can be written after these, so they stop the export instead of being reported.
_FATAL = {getattr(errno, name) for name in ("ENOSPC", "EDQUOT", "EROFS") if hasattr(errno, name)}


class SelectionError(ValueError):
    """The conversations asked for are none, or not in this archive."""


@dataclass(frozen=True)
class Problem:
    kind: str  # "conversation" (not written in one format) or "attachment" (not copied)
    what: str
    reason: str
    format: Optional[str] = None


@dataclass
class ExportResult:
    root: Path
    threads: int
    problems: list[Problem]
    limits: list[Problem] = field(default_factory=list)  # written, but not as the phone shows it

    def problem_dicts(self) -> list[dict]:
        return [asdict(p) for p in self.problems]


@dataclass
class ExportContext:
    archive: Archive
    root: Path
    threads: list[dict]
    formats: set[str]
    include_attachments: bool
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

    def place(self, partial: Path, final: Path) -> None:
        """Move a finished file into place. Never over another one: that would be a conversation
        disappearing from the export."""
        if os.path.lexists(longpath(final)):
            raise FileExistsError(errno.EEXIST, f"{final.name} was already written for another conversation")
        os.replace(partial, final)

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
            reason = " ".join(str(e).split())[:300]
            self.problems.append(Problem("conversation", thread["title"], f"{type(e).__name__}: {reason}", fmt))


def _same_file(name: str) -> str:
    """Names with the same key can be one file: macOS and Windows ignore case, and macOS also how an
    accent is encoded."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFD", name).casefold())


def _unique_names(threads: list[dict]) -> dict[int, str]:
    """A file name for each conversation. The first with a title gets it as it is; a numbered name
    never takes one that is another conversation's own title."""
    bases = {t["id"]: unicodedata.normalize("NFC", safe_filename(t["title"], 60)) for t in threads}
    titles = {_same_file(b) for b in bases.values()}
    used: set[str] = set()
    names: dict[int, str] = {}
    for tid, base in bases.items():
        name, n = base, 1
        while _same_file(name) in used or (n > 1 and _same_file(name) in titles):
            n += 1
            name = f"{base} ({n})"
        used.add(_same_file(name))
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


def copy_attachments(ctx: ExportContext) -> None:
    total = sum(t["attachment_count"] for t in ctx.threads) or 1
    done = 0
    for t in ctx.threads:
        if not t["attachment_count"]:
            continue
        folder = ctx.root / "Attachments" / ctx.thread_dirs[t["id"]]
        for row in ctx.archive.thread_attachments(t["id"]):
            done += 1
            if row["missing"] or row["id"] in ctx.copied or row["id"] in ctx.copy_failed:
                continue  # not on the device, or handled with another conversation it is also in
            src = stored_file(row["src_path"])
            name = _attachment_name(row["name"] or Path(row["src_path"]).name)
            dest = folder / f"{row['id']}-{name}"
            try:
                if src is None:
                    raise FileNotFoundError(errno.ENOENT, "it was there when the messages were read, but isn't any more")
                if _runs_in_a_browser(src, name, row["mime"]):
                    dest = dest.with_name(dest.name + ".txt")
                    ctx.made_inert.add(row["id"])
                os.makedirs(longpath(folder), exist_ok=True)
                shutil.copy2(src, longpath(dest))
            except OSError as e:
                if e.errno in _FATAL:
                    raise
                ctx.copy_failed.add(row["id"])
                ctx.made_inert.discard(row["id"])
                ctx.problems.append(Problem("attachment", f"{row['name'] or name} in {t['title']}", e.strerror or str(e)))
                try:
                    os.unlink(longpath(dest))  # never leave half a file
                except OSError:
                    pass
                continue
            ctx.copied[row["id"]] = dest.relative_to(ctx.root).as_posix()
            if done % 50 == 0:
                ctx.progress(0.05 + 0.25 * done / total, f"Copying attachments ({done:,} of {total:,})")


def select_threads(archive: Archive, thread_ids: Optional[list[int]]) -> list[dict]:
    """Only None means every conversation. An empty or unknown selection is an error, so a mistake
    can never quietly save more, or less, than was asked for."""
    threads = archive.threads()
    if thread_ids is None:
        return threads
    if not isinstance(thread_ids, (list, tuple, set)) or not all(type(t) is int for t in thread_ids):
        raise SelectionError("The list of conversations isn't valid")
    wanted = set(thread_ids)
    if not wanted:
        raise SelectionError("Choose at least one conversation")
    unknown = wanted - {t["id"] for t in threads}
    if unknown:
        raise SelectionError(f"{len(unknown)} of the chosen conversations isn't in this archive"
                             if len(unknown) == 1 else f"{len(unknown)} of the chosen conversations aren't in this archive")
    return [t for t in threads if t["id"] in wanted]


def new_folder(parent: Path, name: str) -> Path:
    """Create a folder that did not exist before, numbering it if the name is taken."""
    parent.mkdir(parents=True, exist_ok=True)
    n = 1
    while True:
        root = parent / (name if n == 1 else f"{name} ({n})")
        try:
            root.mkdir()
            return root
        except FileExistsError:
            n += 1


def export(
    archive: Archive,
    dest_root: Path,
    formats: list[str],
    thread_ids: Optional[list[int]] = None,
    include_attachments: bool = True,
    progress: Progress = lambda f, s: None,
) -> ExportResult:
    from . import html_archive, jsoncsv, pdf

    fmt = {f for f in formats if f in FORMATS} or {"html"}
    threads = select_threads(archive, thread_ids)
    label = archive.manifest.get("device_name") or archive.manifest.get("label") or "Messages"
    root = new_folder(dest_root, safe_filename(f"{label} — {time.strftime('%Y-%m-%d %H.%M')}", 100))
    ctx = ExportContext(archive, root, threads, fmt, include_attachments, progress, _unique_names(threads))

    progress(0.02, "Preparing export")
    if include_attachments:
        copy_attachments(ctx)
    steps = [s for s in ("json", "csv", "html", "pdf") if s in fmt]
    span = 0.68 / max(len(steps), 1)
    for i, step in enumerate(steps):
        base = 0.3 + span * i

        def sub(f: float, msg: str, base: float = base) -> None:
            progress(base + span * f, msg)

        if step == "json":
            jsoncsv.write_json(ctx, sub)
        elif step == "csv":
            jsoncsv.write_csv(ctx, sub)
        elif step == "html":
            html_archive.write_html(ctx, sub)
        elif step == "pdf":
            pdf.write_pdfs(ctx, sub)
    check_files(ctx)
    write_report(ctx)
    progress(1.0, "Export complete")
    return ExportResult(root, len(threads), ctx.problems, ctx.limits)


def check_files(ctx: ExportContext) -> None:
    """Count what is on the disk: one file for each conversation that wasn't reported as failed."""
    for fmt, folder in (("json", ctx.root / "Data" / "json"), ("pdf", ctx.root / "PDF")):
        if fmt in ctx.formats:
            expected = len(ctx.threads) - sum(p.kind == "conversation" and p.format == fmt for p in ctx.problems)
            found = sum(p.suffix == f".{fmt}" for p in folder.iterdir())
            if found != expected:
                ctx.problems.append(Problem("conversation", "Some conversations",
                                            f"{expected:,} files were written but {found:,} are in the folder", fmt))


def run_export(*args, **kwargs) -> Path:
    """`export`, for callers that only need the folder."""
    return export(*args, **kwargs).root


def write_report(ctx: ExportContext) -> None:
    summary = ctx.archive.summary()
    lines = [f"Export of {summary.get('device_name') or summary.get('label') or 'Messages'}",
             f"Made by Unbubble on {time.strftime('%Y-%m-%d %H:%M')}", "",
             f"Conversations: {len(ctx.threads):,}",
             f"Messages: {sum(t['message_count'] for t in ctx.threads):,}",
             f"Formats: {', '.join(f for f in FORMATS if f in ctx.formats)}"]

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
            lines.append(f"  {p.what}{where}: {p.reason}")
        if len(ctx.problems) > 500:
            lines.append(f"  and {len(ctx.problems) - 500:,} more")
    else:
        lines.append("  Nothing failed.")
    if ctx.limits:
        lines += ["", "Written, but not as the phone shows it"]
        lines += [f"  {p.what} ({(p.format or '').upper()}): {p.reason}" for p in ctx.limits]

    accounting = summary["stats"].get("accounting")
    lines += ["", "When the messages were read from the source (all conversations)"]
    if accounting is None:
        lines.append("  This archive was made by an older Unbubble, which didn't count skipped or unreadable rows.")
    else:
        lines.append(f"  {accounting['source_rows']:,} rows: {accounting['messages']:,} messages, "
                     f"{accounting['reaction_rows']:,} reactions added or removed, "
                     f"{sum(accounting['skipped'].values()):,} skipped")
        for counts, words in ((accounting["skipped"], describe.SKIPPED), (accounting["unreadable"], describe.UNREADABLE),
                              ({k: accounting.get(k) for k in describe.OTHER_COUNTS}, describe.OTHER_COUNTS)):
            lines += [f"  {words.get(k, k)}: {n:,}" for k, n in counts.items() if n]
    (ctx.root / "Export report.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
