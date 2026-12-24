"""Machine-readable exports. JSON keeps everything exactly (raw text, edits per part, reactions,
replies, addresses); CSV is one row per message for spreadsheets and analysis tools."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Sequence

from ..describe import ATTACHMENT_STATES, version_text
from ..settings import Block, OptionsError, option
from ..util import iso_from_ms
from .registry import Exporter, register

# A cell starting with one of these is run as a formula by Excel, Numbers, Sheets or LibreOffice
# (the last four are the full-width forms). Outer spaces don't protect against it.
_FORMULA_STARTS = ("=", "+", "-", "@", "＝", "＋", "－", "＠")


def _cell(value: object) -> object:
    """Text from a message must never run as a formula, so such cells get a leading apostrophe.
    That is the only change; the JSON export has the untouched text."""
    if isinstance(value, str) and (value.lstrip().startswith(_FORMULA_STARTS) or value[:1] in ("\t", "\r")):
        return "'" + value
    return value


DELIMITERS = {"comma": ",", "semicolon": ";", "tab": "\t"}


MESSAGE_COLUMNS = [
    "thread_id", "thread", "time_utc", "sender", "from_me", "service", "kind", "text",
    "reply_to", "reactions", "edited", "unsent", "effect", "attachments",
    "guid", "sender_address", "your_account", "your_line", "app", "note", "edit_history", "unsend_state",
    "reply_to_guid", "reply_to_part", "delivered_utc", "read_utc",
    "subject", "sent_to", "send_state", "edited_utc", "event",
    "time_local", "time_zone", "message_id",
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
        if settings.header:
            self.row(columns)

    def _field(self, value: object) -> str:
        if self._settings.guard_formulas:
            value = _cell(value)
        text = "" if value is None else str(value)
        if self._settings.quote_all or _NEEDS_QUOTES.search(text) or text != text.strip():
            return '"' + text.replace('"', '""') + '"'
        return text

    def row(self, values: Sequence[object]) -> None:
        line = self._delimiter.join(map(self._field, values))
        self._fh.write((line or '""') + "\r\n")  # a row with one empty cell must not become an empty line


def open_csv(path: Path):
    return open(path, "w", newline="", encoding="utf-8-sig")  # Excel reads UTF-8 only with this mark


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
        with ctx.conversation(t, "json", lambda partial=partial: partial.unlink(missing_ok=True)):
            with open(partial, "w", encoding="utf-8") as fh:
                fh.write('{"thread": ')
                json.dump({**t, "first": iso_from_ms(t["first_ts"]), "last": iso_from_ms(t["last_ts"]),
                           "excerpt": ctx.excerpt(t) or None}, fh, ensure_ascii=False)
                fh.write(', "export": ')
                json.dump({k: about[k] for k in ("made_by", "exported", "time_zone", "filter")}, fh, ensure_ascii=False)
                fh.write(', "messages": [\n')
                for n, m in enumerate(ctx.archive.iter_thread(t["id"])):
                    m = {**m, "time": iso_from_ms(m["ts"]), "time_local": ctx.clock.iso(m["ts"]), "edited_time": iso_from_ms(m["edited_ts"]),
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


def _edit_history(m: dict) -> str:
    """Every wording with its time, parts kept apart: "part 0: first (2024-…Z) -> second (2024-…Z)"."""
    parts: dict = {}
    for v in m["edits"] or []:
        when = iso_from_ms(v["ts"])
        parts.setdefault(v.get("part"), []).append(version_text(v) + (f" ({when})" if when else ""))
    return " | ".join((f"part {n}: " if n is not None else "") + " -> ".join(v) for n, v in parts.items())


def _attachment_cell(ctx, a: dict) -> str:
    state = ctx.attachment_state(a)
    return ctx.copied[a["id"]] if state == "copied" else f"{a['name'] or 'Attachment'} ({ATTACHMENT_STATES[state]})"


def _message_values(ctx, t: dict, m: dict) -> dict[str, object]:
    return dict(zip(MESSAGE_COLUMNS, (
        t["id"], t["title"], iso_from_ms(m["ts"]), m["sender_label"], int(m["from_me"]), m["service"],
        m["kind"], m["text"] or m["system_text"] or "",
        m["reply_to"]["text"] if m["reply_to"] else "",
        " ".join(f"{r['emoji'] or r['kind']}:{r['sender_label']}" for r in m["reactions"]),
        int(m["edited"]), int(m["is_unsent"]), m["effect"] or "",
        " | ".join(_attachment_cell(ctx, a) for a in m["attachments"]),
        m["guid"], m["handle"] or "", m["account"] or "", m["line"] or "", m["app"] or "",
        "; ".join(m["notes"]), _edit_history(m), (m["unsend"] or {}).get("state", ""),
        m["reply_to_guid"] or "", "" if m["reply_to_part"] is None else m["reply_to_part"],
        iso_from_ms(m["delivered_ts"]), iso_from_ms(m["read_ts"]),
        m["subject"] or "", m["sent_to"] or "", m["send_state"] or "", iso_from_ms(m["edited_ts"]),
        m["event"] or "", ctx.clock.iso(m["ts"]), ctx.clock.zone_name, m["id"],
    ), strict=True))


def write_csv(ctx, settings: CsvSettings, progress) -> None:
    out = ctx.root / "Data"
    out.mkdir(parents=True, exist_ok=True)

    about = ctx.about()
    with open_csv(out / "about.csv") as fh:  # a spreadsheet has no room for remarks, so they have a file of their own
        table = Table(fh, settings, ["about", "value"])
        for name in ("made_by", "exported", "time_zone", "conversations", "messages", "messages_left_out"):
            table.row([name, about[name]])
        for line in about["filter"] or ["None: every message in the archive is included."]:
            table.row(["filter", line.strip()])
        if absent := [c for c in MESSAGE_COLUMNS if c not in settings.columns]:
            table.row(["columns_left_out", ", ".join(absent)])
    with open_csv(out / "numbers.csv") as fh:
        table = Table(fh, settings, NUMBER_COLUMNS)
        for n in ctx.archive.numbers():
            address = n["address"] or "one of: " + ", ".join(n["possible_addresses"] or ["unknown"])
            table.row([address, n["name"], int(n["is_contact"]), ", ".join(n["services"]), n["received"], n["sent"],
                       iso_from_ms(n["first_ts"]), iso_from_ms(n["last_ts"]), "; ".join(n["stored_as"])])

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

                def undo(start: int = start) -> None:
                    fh.seek(start)
                    fh.truncate()

                with ctx.conversation(t, "csv", undo):
                    fill(table, t)
                    written[t["id"]] = "messages.csv"
    else:
        folder = out / "csv"
        folder.mkdir(exist_ok=True)
        for i, t in enumerate(ctx.threads):
            progress(i / max(len(ctx.threads), 1), f"Writing CSV · {t['title']}")
            name = f"{ctx.thread_dirs[t['id']]}.csv"
            partial = folder / f"{name}.part"
            with ctx.conversation(t, "csv", lambda partial=partial: partial.unlink(missing_ok=True)):
                with open_csv(partial) as fh:
                    fill(Table(fh, settings, settings.columns), t)
                ctx.place(partial, folder / name)
                written[t["id"]] = f"csv/{name}"
    with open_csv(out / "threads.csv") as fh:
        table = Table(fh, settings, THREAD_COLUMNS)
        for t in ctx.threads:
            table.row([t["id"], t["title"], t["is_group"],
                       "; ".join(f"{p['name']} <{', '.join(p['addresses'])}>" for p in t["participants"]),
                       t["message_count"], t["from_me_count"], t["attachment_count"],
                       iso_from_ms(t["first_ts"]), iso_from_ms(t["last_ts"]), t["left_out"], written.get(t["id"], "")])


def _csv_files(settings: CsvSettings) -> Optional[tuple[str, str]]:
    return ("Data/csv", ".csv") if settings.files == "per_conversation" else None


register(Exporter("json", "Data (JSON)", write_json, detail="Everything, structured, for developers and other tools.",
                  order=10, per_conversation=("Data/json", ".json")))
register(Exporter("csv", "Spreadsheet (CSV)", write_csv, CsvSettings, detail="One row per message, for Excel, Numbers or Sheets.", order=20,
                  per_conversation=_csv_files))
