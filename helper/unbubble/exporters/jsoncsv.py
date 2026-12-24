"""Machine-readable exports. JSON keeps everything exactly (raw text, edits per part, reactions,
replies, addresses); CSV is one row per message for spreadsheets and analysis tools."""

from __future__ import annotations

import csv
import json

from ..describe import ATTACHMENT_STATES, version_text
from ..util import iso_from_ms

# A cell starting with one of these is run as a formula by Excel, Numbers, Sheets or LibreOffice
# (the last four are the full-width forms). Outer spaces don't protect against it.
_FORMULA_STARTS = ("=", "+", "-", "@", "＝", "＋", "－", "＠")


def _cell(value: object) -> object:
    """Text from a message must never run as a formula, so such cells get a leading apostrophe.
    That is the only change; the JSON export has the untouched text."""
    if isinstance(value, str) and (value.lstrip().startswith(_FORMULA_STARTS) or value[:1] in ("\t", "\r")):
        return "'" + value
    return value


def _write_row(writer, values: list) -> None:
    writer.writerow([_cell(v) for v in values])


def _att_entry(ctx, a: dict) -> dict:
    return {**a, "state": ctx.attachment_state(a), "file": ctx.copied.get(a["id"]),
            "saved_as_text": a["id"] in ctx.made_inert}


def write_json(ctx, progress) -> None:
    out = ctx.root / "Data" / "json"
    out.mkdir(parents=True, exist_ok=True)
    index = []
    for i, t in enumerate(ctx.threads):
        progress(i / max(len(ctx.threads), 1), f"Writing JSON · {t['title']}")
        filename = f"{ctx.thread_dirs[t['id']]}.json"
        partial = out / f"{filename}.part"
        with ctx.conversation(t, "json", lambda partial=partial: partial.unlink(missing_ok=True)):
            with open(partial, "w", encoding="utf-8") as fh:
                fh.write('{"thread": ')
                json.dump({**t, "first": iso_from_ms(t["first_ts"]), "last": iso_from_ms(t["last_ts"])}, fh, ensure_ascii=False)
                fh.write(', "messages": [\n')
                for n, m in enumerate(ctx.archive.iter_thread(t["id"])):
                    m = {**m, "time": iso_from_ms(m["ts"]), "edited_time": iso_from_ms(m["edited_ts"]),
                         "attachments": [_att_entry(ctx, a) for a in m["attachments"]]}
                    if n:
                        fh.write(",\n")
                    json.dump(m, fh, ensure_ascii=False)
                fh.write("\n]}\n")
            ctx.place(partial, out / filename)
            index.append({"id": t["id"], "title": t["title"], "file": f"json/{filename}", "messages": t["message_count"]})
    summary = ctx.archive.summary()
    source = {k: summary.get(k) for k in ("label", "device_name", "model", "ios", "source", "created", "format_version")}
    failed = [{"id": t["id"], "title": t["title"]} for t in ctx.threads if t["id"] not in {x["id"] for x in index}]
    (ctx.root / "Data" / "threads.json").write_text(
        json.dumps({"source": source, "accounting": summary["stats"].get("accounting"), "threads": index, "failed": failed},
                   ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


MESSAGE_COLUMNS = [
    "thread_id", "thread", "time_utc", "sender", "from_me", "service", "kind", "text",
    "reply_to", "reactions", "edited", "unsent", "effect", "attachments",
    "guid", "sender_address", "your_account", "your_line", "app", "note", "edit_history", "unsend_state",
    "reply_to_guid", "reply_to_part", "delivered_utc", "read_utc",
    "subject", "sent_to", "send_state", "edited_utc", "event",
]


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


def write_csv(ctx, progress) -> None:
    out = ctx.root / "Data"
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "threads.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["thread_id", "title", "is_group", "participants", "messages", "sent_by_you", "attachments", "first", "last"])
        for t in ctx.threads:
            _write_row(w, [t["id"], t["title"], t["is_group"],
                           "; ".join(f"{p['name']} <{', '.join(p['addresses'])}>" for p in t["participants"]),
                           t["message_count"], t["from_me_count"], t["attachment_count"],
                           iso_from_ms(t["first_ts"]), iso_from_ms(t["last_ts"])])
    with open(out / "messages.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(MESSAGE_COLUMNS)
        for i, t in enumerate(ctx.threads):
            progress(i / max(len(ctx.threads), 1), f"Writing CSV · {t['title']}")
            fh.flush()
            start = fh.tell()

            def undo(start: int = start) -> None:
                fh.seek(start)
                fh.truncate()

            with ctx.conversation(t, "csv", undo):
                for m in ctx.archive.iter_thread(t["id"]):
                    _write_row(w, [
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
                        m["event"] or "",
                    ])
