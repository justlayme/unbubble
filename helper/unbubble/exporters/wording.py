"""One message as lines of text, for the formats that have no layout of their own (plain text and the
text of an RSMF file), and the small phrases the document formats share.

A message can hold anything, also text made to look like another message. So what somebody wrote is
always set in by four spaces, and only this module writes at the start of a line or after "  * ".
"""

from __future__ import annotations

import re
from typing import Callable, Optional

from .. import describe

FIELDS = ("time", "sender", "address", "line", "service", "id", "subject", "text", "attachments", "reply", "reactions",
          "edits", "effect", "status", "notes")
KEY = ('Lines that start with four spaces are what was written. Lines that start with "  * " are details and lines '
       "about the conversation, in the words of Unbubble.")


# A path as Python writes it in the text of an error: 'C:\\Users\\jo\\a.db'. The apostrophe of "couldn't" begins none.
_QUOTED = re.compile(r"""(?<!\w)(?:'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*")""")


def without_folders(said: str) -> str:
    """What the system said about a file, with only the file's name: its folder tells whose computer it was on."""
    return _QUOTED.sub(lambda m: m[0][0] + re.split(r"[\\/]+", m[0][1:-1])[-1] + m[0][-1], said)


def one_line(text: Optional[str]) -> str:
    """Names and quotations on a line of ours: no line breaks, whatever kind."""
    return " ".join((text or "").split())


def own_text(m: dict) -> str:
    """The text a message shows: what was written, or the line about a conversation update."""
    return (m["system_text"] if m["kind"] == "system" else m["text"]) or ""


def app_of(m: dict) -> str:
    return m["app"] if m["app"] and m["app"] != "link" else ""


def reactions(m: dict, clock=None) -> list[str]:
    """ "❤️ Maya Okafor", with the time if a clock is given."""
    out = []
    for r in m["reactions"]:
        when = clock.stamp(r["ts"]) if clock else ""
        out.append(f"{r['emoji'] or r['kind']} {one_line(r['sender_label'])}" + (f", {when}" if when else ""))
    return out


def edit_lines(m: dict, clock) -> list[tuple[str, str]]:
    """[(what and when, wording)] for each wording before the present one, else one with no wording."""
    several = len({v.get("part") for v in m["edits"] or []}) > 1
    out = []
    for part, versions in describe.earlier_versions(m):
        of = f" of part {part + 1}" if several and part is not None else ""
        for v in versions:
            when = clock.stamp(v["ts"])
            out.append((f"Earlier wording{of}" + (f", {when}" if when else ""), describe.version_text(v)))
    if m["edited"] and m["edited_ts"]:
        out.append((f"Last edited {clock.stamp(m['edited_ts'])}", ""))
    elif m["edited"] and not out:
        out.append(("Edited", ""))
    return out


def status_lines(m: dict, clock) -> list[str]:
    out = []
    if m["delivered_ts"]:
        out.append(f"Delivered {clock.stamp(m['delivered_ts'])}")
    if m["read_ts"]:
        out.append(f"{'Read' if m['from_me'] else 'Read by you'} {clock.stamp(m['read_ts'])}")
    return out


def unsent_line(m: dict, clock) -> str:
    return describe.unsent_line(m, clock.stamp)


def reply_line(m: dict, number: bool = True) -> str:
    if not m["reply_to"]:
        return ""  # when it answers something that isn't here, a note says so
    which = f"No. {m['reply_to']['id']}, " if number else ""
    return f"Replying to {which}{one_line(m['reply_to']['sender_label'])}: {one_line(m['reply_to']['text'])}"


def set_in(text: str, by: str = "    ") -> list[str]:
    return [by + line for line in text.splitlines() or [""]]  # splitlines knows every kind of line break


def message_lines(m: dict, clock, fields: tuple[str, ...], attachment: Callable[[dict], str]) -> list[str]:
    head = []
    if "time" in fields:
        head.append(clock.stamp(m["ts"]) or "No date stored")
    if "sender" in fields:
        head.append("Conversation update" if m["kind"] == "system" else one_line(m["sender_label"]))
    if "address" in fields and (m["sent_to"] if m["from_me"] else m["handle"]):
        head.append(f"to {one_line(m['sent_to'])}" if m["from_me"] else f"from {one_line(m['handle'])}")
    if "line" in fields and m["line"]:
        head.append(f"your number or address: {one_line(m['line'])}")
    if "service" in fields and m["service"]:
        head.append(m["service"])
    if "id" in fields:
        head.append(f"No. {m['id']}")
    out = ["  |  ".join(head) or "Message"]

    def detail(text: str) -> None:
        out.append(f"  * {one_line(text)}")

    if "reply" in fields and (reply := reply_line(m, "id" in fields)):
        detail(reply)
    if "subject" in fields and m["subject"]:
        detail("Subject:")
        out.extend(set_in(m["subject"]))
        if "text" in fields and own_text(m):
            detail("Text:")
    if "text" in fields:
        if own_text(m) and m["kind"] == "system":
            detail(own_text(m))  # nobody wrote it: Unbubble made it from the codes that Messages stores
        elif own_text(m):
            out.extend(set_in(own_text(m)))
        if m["kind"] == "unsent":
            detail(unsent_line(m, clock))
        if app_of(m):
            detail(f"App: {app_of(m)}")
    if "attachments" in fields:
        for a in m["attachments"]:
            detail(f"Attachment: {attachment(a)}")
    if "reactions" in fields:
        for r in reactions(m, clock):
            detail(f"Reaction: {r}")
    if "edits" in fields:
        for what, wording in edit_lines(m, clock):
            detail(what + (":" if wording else ""))
            if wording:
                out.extend(set_in(wording, "        "))
    if "effect" in fields and m["effect"]:
        detail(f"Sent with the effect {m['effect']}")
    if "status" in fields:
        for line in status_lines(m, clock):
            detail(line)
    if "notes" in fields:
        for note in describe.timed_notes(m, clock.stamp):
            detail(f"Note: {note}")
    return out
