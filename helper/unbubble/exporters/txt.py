"""Plain text: one file for each conversation, or one for all, with the chosen facts of each message."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .. import __version__, describe
from ..settings import Block, OptionsError, option
from ..windows_support import longpath, remove
from .registry import Exporter, register
from .wording import FIELDS, KEY, message_lines, one_line

_NAMES = {
    "time": "times", "sender": "senders", "address": "the other person's number or address", "line": "your number or address",
    "service": "the service (iMessage, SMS or RCS)", "id": "message numbers", "subject": "subject lines", "text": "the text",
    "attachments": "attachments", "reply": "what a reply answers", "reactions": "reactions", "edits": "earlier wordings and edit times",
    "effect": "effects", "status": "delivered and read times", "notes": "notes on anything unusual",
}


@dataclass(frozen=True)
class Settings(Block):
    files: str = option("per_conversation", "One file for each conversation, or one for all", choices=("per_conversation", "one"))
    fields: tuple[str, ...] = option(tuple(f for f in FIELDS if f != "line"), "What to write about each message", choices=FIELDS)

    def check(self) -> None:
        if not self.fields:
            raise OptionsError("Choose at least one field", "fields")


def _attachment(ctx, a: dict) -> str:
    file = ctx.copied.get(a["id"])
    return f"{a['name'] or 'Attachment'}, saved as {file}" if file else ctx.attachment_label(a)


def _about(ctx, settings: Settings) -> list[str]:
    source = ctx.archive.manifest
    out = [f"Exported from {describe.visible(source.get('device_name') or source.get('label') or 'Messages')} by Unbubble {__version__} "
           f"on {ctx.clock.of_the_computer().stamp(ctx.exported_at)}", f"{describe.time_zone(ctx.clock.zone_name)}, with the difference from UTC after each."]
    out += ctx.source_lines()
    if filtered := ctx.filter_lines():
        out += ["Filter used for this export:", *(f"  {one_line(x)}" for x in filtered)]
    absent = [_NAMES[f] for f in FIELDS if f not in settings.fields]
    if absent:
        out.append(f"Left out of this file by choice: {', '.join(absent)}.")
    return [*out, KEY]


def _conversation(ctx, t: dict, settings: Settings, fh) -> None:
    title = one_line(t["title"])
    lines = [title, "=" * max(8, min(len(title), 78))]
    lines += ["People: " + "; ".join(one_line(describe.person(p)) for p in t["participants"])
              if t["participants"] else "People: none stored"]
    lines += [f"{describe.counted(t['message_count'], 'message')}, {t['from_me_count']:,} sent by you, {describe.counted(t['attachment_count'], 'attachment')}",
              f"From {ctx.clock.day(t['first_ts'])} to {ctx.clock.day(t['last_ts'])}"]
    if excerpt := ctx.excerpt(t):
        lines.append(excerpt)
    if settings.files == "per_conversation":
        lines += _about(ctx, settings)
    fh.write("\n".join(lines) + "\n\n")
    n = 0
    for m in ctx.archive.iter_thread(t["id"]):
        fh.write("\n".join(message_lines(m, ctx.clock, settings.fields, lambda a: _attachment(ctx, a))) + "\n\n")
        n += 1
    fh.write(f"End of the conversation {title}: {describe.counted(n, 'message')} written.\n")


def write_txt(ctx, settings: Settings, progress) -> None:
    def new(path):
        # The mark at the start (utf-8-sig) is how older editors on Windows and the Mac recognise UTF-8.
        return open(longpath(path), "w", encoding="utf-8-sig")

    def say(i: int, t: dict) -> None:
        progress(i / max(len(ctx.threads), 1), f"Writing text · {t['title']}")

    if settings.files == "per_conversation":
        out = ctx.root / "Text"
        out.mkdir(parents=True, exist_ok=True)
        for i, t in enumerate(ctx.threads):
            say(i, t)
            name = f"{ctx.thread_dirs[t['id']]}.txt"
            partial = out / f"{name}.part"
            with ctx.conversation(t, "txt", lambda partial=partial: remove(partial)):
                with new(partial) as fh:
                    _conversation(ctx, t, settings, fh)
                ctx.place(partial, out / name)
        return
    with new(ctx.root / "Messages.txt") as fh:
        n = len(ctx.threads)
        fh.write("\n".join([f"Messages from {describe.counted(n, 'conversation')}", *_about(ctx, settings)]) + "\n\n\n")
        for i, t in enumerate(ctx.threads):
            say(i, t)
            fh.flush()
            start = fh.tell()

            def undo(start: int = start, t: dict = t) -> None:
                fh.seek(start)
                fh.truncate()
                fh.write(f"The conversation {one_line(t['title'])} couldn't be written. See Export report.txt.\n\n\n")

            with ctx.conversation(t, "txt", undo):
                _conversation(ctx, t, settings, fh)
                fh.write("\n\n")


def _files(settings: Settings) -> Optional[tuple[str, str]]:
    return ("Text", ".txt") if settings.files == "per_conversation" else None


register(Exporter("txt", "Plain text", write_txt, Settings, order=35, per_conversation=_files,
                  detail="Readable in any program, now and later."))
