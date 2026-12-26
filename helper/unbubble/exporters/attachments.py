"""The photos and files on their own: a folder for each conversation, names with date and sender, and
an index that ties each file to its message.

The files are the ones every other format links to (`copy_attachments`); this only names them and
writes the index, so nothing is saved twice.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass

from ..describe import ATTACHMENT_STATES, MISSING_REASONS, counted
from ..selection import attachment_type
from ..settings import Block, option
from ..windows_support import longpath
from .jsoncsv import Table, open_csv
from .registry import Exporter, register

COLUMNS = ["file", "conversation", "time_local", "time_zone", "time_utc", "sender", "from_me", "original_name", "type", "mime",
           "bytes", "bytes_recorded", "sha256", "state", "reason", "conversation_id", "message_id", "message_guid", "attachment_guid"]


@dataclass(frozen=True)
class Settings(Block):
    names: str = option("date_sender", "Start the names of the files with the date and sender, the date, or neither",
                        choices=("date_sender", "date", "original"))
    sha256: bool = option(True, "Write the SHA-256 of each saved file in the index")


def _sender(ctx, t: dict, row) -> str:
    return "You" if row["message_from_me"] else ctx.archive.speaker_labels(t["id"]).get(row["message_sender_id"]) or "Unknown"


def prefix(ctx, settings: Settings, t: dict, row) -> str:
    if settings.names == "original":
        return ""
    when = ctx.clock.at(row["message_ts"])
    # On a 24 hour clock whatever the export shows, so that the names sort by time.
    day = f"{when:%Y-%m-%d %H.%M.%S}" if when else "Undated"
    return day if settings.names == "date" else f"{day} {_sender(ctx, t, row)}"


def _sha256(path) -> str:
    with open(longpath(path), "rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def write_index(ctx, settings: Settings, progress) -> None:
    hashes: dict[int, str] = {}
    with open_csv(ctx.root / "Attachments index.csv") as fh:
        table = Table(fh, ctx.options.settings["csv"], COLUMNS)
        for i, t in enumerate(ctx.threads):
            progress(i / max(len(ctx.threads), 1), f"Listing attachments · {t['title']}")
            if not t["attachment_count"]:
                continue
            rows: list[list] = []
            with ctx.conversation(t, "attachments"):
                for a in ctx.archive.thread_attachments(t["id"]):
                    file = ctx.copied.get(a["id"])
                    if file and settings.sha256 and a["id"] not in hashes:
                        hashes[a["id"]] = _sha256(ctx.root / file)
                    state = ctx.attachment_state({"id": a["id"], "missing": a["missing"]})
                    reason = a["missing_reason"] if ctx.archive.format_version >= 2 else None
                    rows.append([
                        file, t["title"], ctx.clock.iso(a["message_ts"]), ctx.clock.zone_name, ctx.utc(a["message_ts"]),
                        _sender(ctx, t, a), int(bool(a["message_from_me"])), a["name"],
                        attachment_type(a["mime"], a["uti"], a["name"], a["is_sticker"]), a["mime"],
                        os.path.getsize(longpath(ctx.root / file)) if file else None, a["bytes"], hashes.get(a["id"]),
                        ATTACHMENT_STATES[state] or ("copied, with .txt added to its name" if a["id"] in ctx.made_inert else "copied"),
                        MISSING_REASONS.get(reason, reason) if state == "not_on_device" else None,
                        t["id"], a["message_id"], a["message_guid"], a["guid"]])
                for row in rows:
                    table.row(row)
    if n := table.guarded:
        ctx.remarks.append(f"In Attachments index.csv, {counted(n, 'cell')} got an apostrophe, so that a spreadsheet doesn't run the text as "
                           "a formula. The setting for this of the CSV format turns that off.")


register(Exporter("attachments", "Attachments with an index", write_index, Settings, order=5, attachment_prefix=prefix, has_messages=False,
                  detail="The photos and files in a folder for each conversation, with a list of who sent them and when."
                         " The list follows the CSV settings."))
