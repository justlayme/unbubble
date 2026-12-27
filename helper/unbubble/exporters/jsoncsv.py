"""Machine-readable exports. JSON keeps everything exactly (raw text, edits per part, reactions,
replies, addresses); CSV is one row per message for spreadsheets and analysis tools."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Sequence

from .. import describe
from ..describe import ATTACHMENT_STATES, timed_notes, unsent_ts, version_text
from ..settings import Block, OptionsError, option
from ..windows_support import longpath, remove
from .registry import Exporter, register

# A cell starting with one of these is run as a formula by Excel, Numbers, Sheets or LibreOffice
# (the last four are the full-width forms). Outer spaces don't protect against it.
_FORMULA_STARTS = ("=", "+", "-", "@", "＝", "＋", "－", "＠")


_STARTS = "".join(_FORMULA_STARTS)
# Where a formula could start: at the beginning, and after anything that a program set to another
# separator takes for the end of a cell. Quotation marks don't stop such a program: it splits
# "Hi;=1+1" in the middle, and the second half is a cell of its own.
# Such a run of separators, spaces and quotation marks is looked at once, from its beginning: starting
# again at each of its characters takes quadratic time.
_FORMULA = re.compile(rf'(?<![;,\s"])[;,\s"]*(?=[{re.escape(_STARTS)}])')
_SEPARATOR = re.compile(r"[;,\t\r\n]")
_FIRST = re.compile(r"[\t\r]|\s*sep=", re.I)  # Excel takes "sep=;" at the start of a file as an order


def _guard(m: re.Match) -> str:
    run = m[0]
    if _SEPARATOR.search(run):
        return run + "'"  # at the start too: before the run, it would only be in the cell before the formula's
    return "'" + run if m.start() == 0 and (not run or run.isspace()) else run


def _cell(value: object) -> object:
    """Text from a message must never run as a formula, whatever a spreadsheet takes for the separator, so
    an apostrophe goes before each place where one could start. That is the only change; the JSON export
    has the untouched text."""
    if not isinstance(value, str):
        return value
    safe = _FORMULA.sub(_guard, value)
    return "'" + safe if _FIRST.match(safe) else safe


DELIMITERS = {"comma": ",", "semicolon": ";", "tab": "\t"}


MESSAGE_COLUMNS = [
    "thread_id", "thread", "time_utc", "sender", "from_me", "service", "kind", "text",
    "reply_to", "reactions", "edited", "unsent", "effect", "attachments",
    "guid", "sender_address", "your_account", "your_line", "app", "note", "edit_history", "unsend_state",
    "reply_to_guid", "reply_to_part", "delivered_utc", "read_utc",
    "subject", "sent_to", "send_state", "edited_utc", "event",
    "time_local", "time_zone", "message_id", "unsent_utc", "reactions_utc",
]
THREAD_COLUMNS = ["thread_id", "title", "is_group", "participants", "messages", "sent_by_you", "attachments", "first", "last",
                  "left_out_by_filter", "messages_file"]
NUMBER_COLUMNS = ["address", "name", "in_contacts", "services", "messages_from", "messages_to", "first_utc", "last_utc", "stored_as"]


@dataclass(frozen=True)
class CsvSettings(Block):
    files: str = option("one", "All messages in one file, or a file for each conversation", choices=("one", "per_conversation"))
    columns: tuple[str, ...] = option(tuple(MESSAGE_COLUMNS), "The columns of the messages, in this order", choices=tuple(MESSAGE_COLUMNS))
    delimiter: str = option("comma", "Between the columns. Excel expects a semicolon where the comma is the decimal sign",
                            choices=tuple(DELIMITERS))
    header: bool = option(True, "Start each file with the names of the columns")
    quote_all: bool = option(False, "Put quotation marks around every cell, not only where they are needed")
    guard_formulas: bool = option(True, "Put an apostrophe before text that a spreadsheet would run as a formula. "
                                        "Turned off, cells hold the exact text, and opening the file in a spreadsheet can run it")

    def check(self) -> None:
        if not self.columns:
            raise OptionsError("Choose at least one column", "columns")


# Every character that some program takes for the end of a cell. A cell with any of them is quoted,
# whichever one this file uses.
_NEEDS_QUOTES = re.compile('[",;\t\r\n]')


class Table:
    """One CSV file, written with the chosen settings."""

    def __init__(self, fh, settings: CsvSettings, columns: Sequence[str]) -> None:
        self._fh, self._settings, self._delimiter = fh, settings, DELIMITERS[settings.delimiter]
        self.guarded = 0  # cells that got an apostrophe
        if settings.header:
            self.row(columns)

    def _field(self, value: object) -> str:
        if self._settings.guard_formulas:
            safe = _cell(value)
            self.guarded += safe != value
            value = safe
        text = "" if value is None else str(value)
        if self._settings.quote_all or _NEEDS_QUOTES.search(text) or text != text.strip():
            return '"' + text.replace('"', '""') + '"'
        return text

    def row(self, values: Sequence[object]) -> None:
        line = self._delimiter.join(map(self._field, values))
        self._fh.write((line or '""') + "\r\n")  # a row with one empty cell must not become an empty line


def open_csv(path: Path):
    return open(longpath(path), "w", newline="", encoding="utf-8-sig")  # Excel reads UTF-8 only with this mark


def _att_entry(ctx, a: dict) -> dict:
    return {**a, "state": ctx.attachment_state(a), "file": ctx.copied.get(a["id"]),
            "saved_as_text": a["id"] in ctx.made_inert}


def write_json(ctx, settings, progress) -> None:
    out = ctx.root / "Data" / "json"
    out.mkdir(parents=True, exist_ok=True)
    index = []
    about = ctx.about()
    for i, t in enumerate(ctx.threads):
        progress(i / max(len(ctx.threads), 1), f"Writing JSON · {t['title']}")
        filename = f"{ctx.thread_dirs[t['id']]}.json"
        partial = out / f"{filename}.part"
        with ctx.conversation(t, "json", lambda partial=partial: remove(partial)):
            with open(longpath(partial), "w", encoding="utf-8") as fh:
                fh.write('{"thread": ')
                json.dump({**t, "first": ctx.utc(t["first_ts"]), "last": ctx.utc(t["last_ts"]),
                           "excerpt": ctx.excerpt(t) or None}, fh, ensure_ascii=False)
                fh.write(', "export": ')
                json.dump({k: about[k] for k in ("made_by", "exported", "time_zone", "about_the_source", "filter")}, fh, ensure_ascii=False)
                fh.write(', "messages": [\n')
                for n, m in enumerate(ctx.archive.iter_thread(t["id"])):
                    m = {**m, "time": ctx.utc(m["ts"]), "time_local": ctx.clock.iso(m["ts"]),
                         "edited_time": ctx.utc(m["edited_ts"]) if m["edited"] else None, "unsent_time": ctx.utc(unsent_ts(m)),
                         "attachments": [_att_entry(ctx, a) for a in m["attachments"]]}
                    if n:
                        fh.write(",\n")
                    json.dump(m, fh, ensure_ascii=False)
                fh.write("\n]}\n")
            ctx.place(partial, out / filename)
            index.append({"id": t["id"], "title": t["title"], "file": f"json/{filename}", "messages": t["message_count"],
                          "left_out": t["left_out"]})
    summary = ctx.archive.summary()
    failed = [{"id": t["id"], "title": t["title"]} for t in ctx.threads if t["id"] not in {x["id"] for x in index}]
    (ctx.root / "Data" / "threads.json").write_text(
        json.dumps({"source": about["source"], "export": {k: v for k, v in about.items() if k != "source"}, "accounting": summary["stats"].get("accounting"), "threads": index, "failed": failed},
                   ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _edit_history(ctx, m: dict) -> str:
    """Every wording with its time, parts kept apart: "part 1: first (2024-…Z) -> second (2024-…Z)"."""
    parts: dict = {}
    for v in m["edits"] or []:
        when = ctx.utc(v["ts"])
        parts.setdefault(v.get("part"), []).append(version_text(v) + (f" ({when})" if when else ""))
    return " | ".join((f"part {n + 1}: " if n is not None else "") + " -> ".join(v) for n, v in parts.items())


def _attachment_cell(ctx, a: dict) -> str:
    state = ctx.attachment_state(a)
    return ctx.copied[a["id"]] if state == "copied" else f"{a['name'] or 'Attachment'} ({ATTACHMENT_STATES[state]})"


def _message_values(ctx, t: dict, m: dict) -> dict[str, object]:
    return dict(zip(MESSAGE_COLUMNS, (
        t["id"], t["title"], ctx.utc(m["ts"]), m["sender_label"], int(m["from_me"]), m["service"],
        m["kind"], m["text"] or m["system_text"] or "",
        m["reply_to"]["text"] if m["reply_to"] else "",
        " ".join(f"{r['emoji'] or r['kind']}:{r['sender_label']}" for r in m["reactions"]),
        int(m["edited"]), int(m["is_unsent"]), m["effect"] or "",
        " | ".join(_attachment_cell(ctx, a) for a in m["attachments"]),
        m["guid"], m["handle"] or "", m["account"] or "", m["line"] or "", m["app"] or "",
        "; ".join(timed_notes(m, lambda ts: ctx.utc(ts) or "")), _edit_history(ctx, m), (m["unsend"] or {}).get("state", ""),
        m["reply_to_guid"] or "", "" if m["reply_to_part"] is None else m["reply_to_part"] + 1,
        ctx.utc(m["delivered_ts"]), ctx.utc(m["read_ts"]),
        m["subject"] or "", m["sent_to"] or "", m["send_state"] or "", ctx.utc(m["edited_ts"]) if m["edited"] else "",
        m["event"] or "", ctx.clock.iso(m["ts"]), ctx.clock.zone_name, m["id"],
        ctx.utc(unsent_ts(m)) or "", " ".join(ctx.utc(r["ts"]) or "unknown" for r in m["reactions"]),
    ), strict=True))


def write_csv(ctx, settings: CsvSettings, progress) -> None:
    out = ctx.root / "Data"
    out.mkdir(parents=True, exist_ok=True)

    guarded = 0
    with open_csv(out / "numbers.csv") as fh:
        table = Table(fh, settings, NUMBER_COLUMNS)
        for n in ctx.archive.numbers():
            address = n["address"] or "one of: " + ", ".join(n["possible_addresses"] or ["unknown"])
            table.row([address, n["name"], int(n["is_contact"]), ", ".join(n["services"]), n["received"], n["sent"],
                       ctx.utc(n["first_ts"]), ctx.utc(n["last_ts"]), "; ".join(n["stored_as"])])
        guarded += table.guarded

    def fill(table: Table, t: dict) -> None:
        for m in ctx.archive.iter_thread(t["id"]):
            values = _message_values(ctx, t, m)
            table.row([values[c] for c in settings.columns])

    written: dict[int, str] = {}
    if settings.files == "one":
        with open_csv(out / "messages.csv") as fh:
            table = Table(fh, settings, settings.columns)
            for i, t in enumerate(ctx.threads):
                progress(i / max(len(ctx.threads), 1), f"Writing CSV · {t['title']}")
                fh.flush()
                start = fh.tell()

                def undo(start: int = start, guarded: int = table.guarded) -> None:
                    fh.seek(start)
                    fh.truncate()
                    table.guarded = guarded

                with ctx.conversation(t, "csv", undo):
                    fill(table, t)
                    written[t["id"]] = "messages.csv"
            guarded += table.guarded
    else:
        folder = out / "csv"
        folder.mkdir(exist_ok=True)
        for i, t in enumerate(ctx.threads):
            progress(i / max(len(ctx.threads), 1), f"Writing CSV · {t['title']}")
            name = f"{ctx.thread_dirs[t['id']]}.csv"
            partial = folder / f"{name}.part"
            with ctx.conversation(t, "csv", lambda partial=partial: remove(partial)):
                with open_csv(partial) as fh:
                    table = Table(fh, settings, settings.columns)
                    fill(table, t)
                ctx.place(partial, folder / name)
                guarded += table.guarded
                written[t["id"]] = f"csv/{name}"
    with open_csv(out / "threads.csv") as fh:
        table = Table(fh, settings, THREAD_COLUMNS)
        for t in ctx.threads:
            table.row([t["id"], t["title"], t["is_group"],
                       "; ".join(f"{p['name']} <{', '.join(p['addresses'])}>" for p in t["participants"]),
                       t["message_count"], t["from_me_count"], t["attachment_count"],
                       ctx.utc(t["first_ts"]), ctx.utc(t["last_ts"]), t["left_out"], written.get(t["id"], "")])
        guarded += table.guarded

    about = ctx.about()
    with open_csv(out / "about.csv") as fh:  # a spreadsheet has no room for remarks, so they have a file of their own
        table = Table(fh, settings, ["about", "value"])
        for name in ("made_by", "exported", "time_zone", "conversations", "messages", "messages_left_out"):
            table.row([name, about[name]])
        if len(written) != len(ctx.threads):
            table.row(["not_complete", describe.incomplete_line("Written here", ctx.written_counts()["csv"], about["messages"], about["conversations"])
                       + ". Export report.txt has the reasons."])
        for line in about["filter"] or ["None: every message in the archive is included."]:
            table.row(["filter", line.strip()])
        for line in about["about_the_source"]:
            table.row(["about_the_source", line])
        if absent := [c for c in MESSAGE_COLUMNS if c not in settings.columns]:
            table.row(["columns_left_out", ", ".join(absent)])
        table.row(["cells_changed_by_the_apostrophe", guarded if settings.guard_formulas else "None: cells hold the exact text"])


def _csv_files(settings: CsvSettings) -> Optional[tuple[str, str]]:
    return ("Data/csv", ".csv") if settings.files == "per_conversation" else None


register(Exporter("json", "Data (JSON)", write_json, detail="Everything, structured, for developers and other tools.",
                  order=10, per_conversation=("Data/json", ".json")))
register(Exporter("csv", "Spreadsheet (CSV)", write_csv, CsvSettings, detail="One row per message, for Excel, Numbers or Sheets.", order=20,
                  per_conversation=_csv_files))
