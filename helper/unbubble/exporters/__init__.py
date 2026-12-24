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
import shutil
import time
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
    problems: list[Problem] = field(default_factory=list)

    def attachment_state(self, a: dict) -> str:
        """One of describe.ATTACHMENT_STATES: absent from the phone, left out and failed are different facts."""
        if a["id"] in self.copied:
            return "copied"
        if a["missing"]:
            return "not_on_device"
        return "left_out" if not self.include_attachments else "copy_failed"

    def attachment_label(self, a: dict) -> str:
        return describe.attachment_label(a["name"], self.attachment_state(a), a["missing_reason"])

    def several_addresses(self, thread: dict) -> set[int]:
        """People who wrote from more than one address here, so exports show which one."""
        return {p for p, used in self.archive.sender_addresses(thread["id"]).items() if len(used) > 1}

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


def _unique_names(threads: list[dict]) -> dict[int, str]:
    used: dict[str, int] = {}
    names: dict[int, str] = {}
    for t in threads:
        base = safe_filename(t["title"], 60)
        n = used.get(base.lower(), 0)
        used[base.lower()] = n + 1
        names[t["id"]] = base if n == 0 else f"{base} ({n + 1})"
    return names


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
            name = safe_filename(row["name"] or Path(row["src_path"]).name, 100)
            dest = folder / f"{row['id']}-{name}"
            try:
                if src is None:
                    raise FileNotFoundError(errno.ENOENT, "it was there when the messages were read, but isn't any more")
                os.makedirs(longpath(folder), exist_ok=True)
                shutil.copy2(src, longpath(dest))
            except OSError as e:
                if e.errno in _FATAL:
                    raise
                ctx.copy_failed.add(row["id"])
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
    write_report(ctx)
    progress(1.0, "Export complete")
    return ExportResult(root, len(threads), ctx.problems)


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

    lines += ["", "Not written"]
    if ctx.problems:
        for p in ctx.problems[:500]:
            where = f" ({p.format.upper()})" if p.format else ""
            lines.append(f"  {p.what}{where}: {p.reason}")
        if len(ctx.problems) > 500:
            lines.append(f"  and {len(ctx.problems) - 500:,} more")
    else:
        lines.append("  Nothing failed.")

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
