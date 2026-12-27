"""The words used for anything unusual about a message or attachment.

One place, so the app, the offline page, the PDF and the spreadsheet all say the same thing, and
none of them claims more than the data shows.
"""

from __future__ import annotations

import re
from typing import Callable, Iterable, Optional

NOTICES = {
    "undecodable": "This message has content that couldn't be decoded",
    "damaged_text": "Some characters in this message were damaged and couldn't be decoded",
    "empty": "Messages stored no text or attachment for this message",
    "spaces": "Contains only spaces",
}
SEND_STATES = {
    "failed": "Not delivered: Messages recorded an error when sending this",
    "failed_but_delivered": "Messages recorded an error when sending this, and also that it was delivered",
    "scheduled": "Scheduled with Send Later, not sent when the messages were read",
    # "unconfirmed" gets no sentence: older messages can lack the mark although they went out. The
    # JSON and CSV have it, and the report counts it.
}
REPLY_PARTS = {
    "unsent": ("[a part that was unsent]", "Replying to a part of a message that was unsent"),
    "message_unsent": ("[a message that was unsent]", "Replying to a message that was unsent"),
    "unavailable": ("[a part that isn't available]", "Replying to a part of a message that isn't available"),
}
REPLY_UNAVAILABLE = "Replying to a message that isn't in this archive"
REPLY_LEFT_OUT = "Replying to a message that the filter left out of this export"
REPLY_UNCLEAR = "Which message this replies to is not known, because several messages have this GUID"

PART_UNSENT = "Part of this message was unsent"

# What became of an attachment in an export.
ATTACHMENT_STATES = {
    "copied": "",
    "not_on_device": "not on this device",
    "left_out": "left out of this export by choice",
    "copy_failed": "couldn't be copied",
}
MISSING_REASONS = {
    "no_path": "Messages has no file for it",
    "not_received": "the file wasn't in the data read from it",
}

# The accounting written at import, as lines of the export report ("<text>: <count>").
SKIPPED = {
    "recently_deleted": "Skipped, recently deleted and no longer in a conversation",
    "no_conversation": "Skipped, not linked to any conversation",
}
UNREADABLE = {
    "undecodable": "Messages with content that couldn't be decoded",
    "damaged_text": "Messages with damaged characters",
    "empty": "Messages with no text or attachment stored",
    "spaces": "Messages with nothing but spaces",
    "edit_history": "Messages whose edit or unsend record couldn't be read",
    "edit_versions": "Wordings of edited messages that couldn't be decoded",
    "edit_versions_damaged": "Wordings of edited messages with damaged characters",
}
OTHER_COUNTS = {
    "reactions_taken_back": "Reactions that were taken back again, and aren't shown",
    "reactions_replaced": "Reactions that the same person replaced with another, and aren't shown",
    "replies_without_parent": "Replies to a message that isn't in the archive",
    "reactions_without_target": "Reactions to a message that isn't in the archive",
    "attachment_records_missing": "Attachments whose record is missing from Messages",
    "attachments_hidden_by_messages": "Attachments that Messages itself hides, such as the data of link previews",
    "send_failed": "Messages of yours that weren't delivered",
    "send_failed_but_delivered": "Messages of yours with a sending error that were delivered",
    "send_scheduled": "Messages scheduled with Send Later and not sent yet",
    "send_unconfirmed": "Messages of yours that Messages hasn't marked as sent (often older ones that did go out)",
    "unknown_events": "Conversation updates of a kind this app doesn't know",
    "poll_votes": "Poll votes, listed without the choice made",
    "messages_in_several_conversations": "Messages that are in more than one conversation, and counted in each",
}


MESSAGE_NUMBERS = ("The number of a message is the same in every format of this export: No. in documents and the browsable "
                   "archive, message_id or Message id in tables, id in the JSON, Message number in RSMF. Numbers are given for the whole archive: some are missing here because they belong to other conversations, "
                   "to reactions, or to messages the filter left out, and they needn't follow the order of time.")


# ---- somebody else's words on a line of ours ----------------------------------------------------

# What can end a line, or turn the direction of what follows. A title or a file name can hold any of
# these, and could then look like a line, or a statement, of Unbubble's.
_UNSEEN = re.compile("[\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028\u2029\u202a-\u202e\u2066-\u2069]")


def visible(text: object) -> str:
    """Control characters by their number, so that a name can't break a line or turn it around."""
    return _UNSEEN.sub(lambda c: f"⟨U+{ord(c[0]):04X}⟩", str(text))


def quoted(text: object) -> str:
    """What somebody else wrote (a title, a file name, a remark), told apart from our own words."""
    return f"“{visible(text)}”"


def page(lines: Iterable[str]) -> str:
    """A text file of ours. Whatever is in a line, it stays one line."""
    return "\n".join(map(visible, lines))


def time_zone(name: str) -> str:
    """Said by every format, in the same words."""
    return f"Times are in the time zone {name}"


def excerpt(shown: int, left_out: int) -> str:
    """Said wherever a conversation is shown that isn't whole."""
    total = shown + left_out
    return (f"This is an excerpt: {shown:,} of the {total:,} messages in this conversation. "
            f"The filter left out {left_out:,}.") if left_out else ""


# Why a filter can't tell whether a message belongs to it, by the part of the filter (see selection.py):
# "<n> of those left out <has|have> <this>, so it isn't known whether <it|they> <this>."
UNJUDGED = {
    "dates": ("no date stored", "{belongs} to these dates"),
    "people": ("no sender stored", "{was} from one of these people"),
    "attachments": ("an attachment whose record is missing from Messages", "{had} one of these types"),
    "services": ("no service stored", "{belongs} to one of these"),
    "lines": ("no number or address of yours stored", "{was} sent from or received on one of these"),
    "search": ("text or an attachment name that couldn't be read", "the search would find {it}"),
}


def unjudged_lines(unjudged: dict[str, int]) -> list[str]:
    """A sentence for each part of the filter that some of the messages left out can't be judged by."""
    out = []
    for kind, (what, belongs) in UNJUDGED.items():
        if n := unjudged.get(kind):
            one = n == 1
            says = belongs.format(belongs="belongs" if one else "belong", was="was" if one else "were", had="had", it="it" if one else "them")
            who = "" if kind == "search" else "it " if one else "they "
            out.append(f"{n:,} of those left out {'has' if one else 'have'} {what}, so it isn't known whether {who}{says}.")
    return out


def left_out_lines(totals: dict, in_these: int) -> list[str]:
    """How much the filter left out, for the export report. `in_these`: from conversations that are in the export."""
    n = totals["left_out"]
    lines = [f"{totals['messages']:,} message{'s match' if totals['messages'] != 1 else ' matches'} the filter. The filter left out {n:,} of the "
             f"{totals['messages'] + n:,} in the archive, {in_these:,} of them from conversations that are in this export."]
    lines += unjudged_lines(totals["unjudged"])
    lines.append("Reactions, edits, and delivered and read times are shown with their message, also when they came later than the dates chosen.")
    return lines


def recording_lines(manifest: dict, by_hand: Optional[dict]) -> list[str]:
    """What a reader has to know about messages read from a screen recording. Nothing for other archives."""
    if manifest.get("source") != "screen_recording":
        return []
    out = ["These messages were read from a video by text recognition, which can make mistakes. Compare them with the video."]
    day = (manifest.get("recorded_at") or manifest.get("recorded_at_assumed") or "").replace("T", " ")
    known = (f"the date of the recording, {day}" if manifest.get("recorded_at") else
             f"the day it was read, {day}, because the date of the recording isn't known" if day else "the date of the recording")
    out.append("A recording shows a time only in some headings, such as “Today 9:41 AM”. A message here has the time of the heading above it, not one of "
               f"its own. The dates were worked out from the headings and {known}, on the clock of the computer that read it.")
    return out + by_hand_lines(by_hand)


def by_hand_lines(by_hand: Optional[dict]) -> list[str]:
    """What a person changed in messages read from a screen recording."""
    counts = [f"{words}: {by_hand[k]:,}" for k, words in (
        ("corrected", "messages corrected"), ("reviewed", "messages corrected or confirmed without a record of what was read first"),
        ("removed", "messages removed"), ("names", "names or titles changed"),
        ("dates", "changes to the date of the recording")) if by_hand.get(k)] if by_hand else []
    if not counts:
        return []
    says = " Each corrected message says what was read first." if by_hand.get("corrected") else ""
    says += " A number missing from the row of message numbers can be one that was removed." if by_hand.get("removed") else ""
    return [f"Changed by hand after the reading. {'; '.join(counts).capitalize()}.{says}"]


def incomplete_line(label: str, written: dict, messages: int, conversations: int) -> str:
    """ "Plain text: 2 of 7 messages, 1 of 2 conversations" """
    return (f"{label}: {written['messages']:,} of {counted(messages, 'message')}, "
            f"{written['conversations']:,} of {counted(conversations, 'conversation')}")


def message_notes(m: dict) -> list[str]:
    """Plain sentences a reader needs to understand this message, usually none."""
    notes = []
    if m.get("corrected"):
        first = m["corrected"]["read_as"]
        notes.append(f"Corrected by hand; read as: “{first}”" if first is not None else "Corrected or confirmed by hand; what was read first wasn't kept")
    if m.get("time_heading"):
        notes.append(f"Under the heading “{visible(m['time_heading'])}”")
    if m["reply_to_guid"] and not m["reply_to"]:
        notes.append(REPLY_UNCLEAR if m.get("reply_to_unclear") else REPLY_LEFT_OUT if m.get("reply_to_left_out") else REPLY_UNAVAILABLE)
    elif m["reply_to"] and m["reply_to"].get("part_state") in REPLY_PARTS:
        notes.append(REPLY_PARTS[m["reply_to"]["part_state"]][1])
    if m["send_state"] in SEND_STATES:
        error = (m["send"] or {}).get("error")
        notes.append(SEND_STATES[m["send_state"]] + (f" (error {error})" if error else ""))
    if m["notice"]:
        notes.append(NOTICES.get(m["notice"], m["notice"]))
    if m["lost_attachments"]:
        n = m["lost_attachments"]
        notes.append("An attachment's record is missing from Messages" if n == 1
                     else f"The records of {n} attachments are missing from Messages")
    if m["hidden_attachments"]:
        n = len(m["hidden_attachments"])
        notes.append(f"Has {'an attachment' if n == 1 else f'{n} attachments'} that Messages hides"
                     f" ({', '.join(m['hidden_attachments'])})")
    unsend = m["unsend"] or {}
    if unsend.get("state") == "part":
        notes.append(PART_UNSENT)
    if unsend.get("state") == "failed" or unsend.get("failed_parts"):
        notes.append("Unsending this message, or part of it, didn't go through for everyone")
    if m["edit_record"]:
        notes.append("Edited, but the edit record couldn't be read" if m["edited"]
                     else "The record of edits to this message couldn't be read")
    elif m["edited"] and not earlier_versions(m):
        notes.append("Edited, but the earlier wording isn't stored")
    if any(v.get("damaged") for v in m["edits"] or []):
        notes.append("Some characters in the edit history were damaged and couldn't be decoded")
    return notes


# Your messages that didn't go out, in the place where another would say "Sent".
NOT_SENT = {"failed": "Not delivered", "scheduled": "Scheduled, not sent"}


def not_sent(m: dict) -> str:
    return NOT_SENT.get(m["send_state"] or "", "")


def unsent_ts(m: dict) -> Optional[int]:
    """When the message, or a part of it, was unsent. Messages often stores that only as the date of an
    edit; when nothing of the message was edited, that date can be of nothing else."""
    unsend = m["unsend"] or {}
    if unsend.get("state") not in ("all", "part"):
        return None
    return unsend["ts"] if unsend.get("ts") is not None else None if m["edited"] else m["edited_ts"]


def unsent_line(m: dict, show: Callable[[int], str]) -> str:
    """ "Part of this message was unsent 2024-03-01 3:04:22 PM UTC-06:00", the time only where one is stored.
    Nothing for a message that wasn't unsent. `show` is how the format writes a time."""
    state = (m["unsend"] or {}).get("state")
    if state not in ("all", "part") and m["kind"] != "unsent":
        return ""
    ts = unsent_ts(m)
    return (PART_UNSENT if state == "part" else "This message was unsent") + ("" if ts is None else f" {show(ts)}")


def timed_notes(m: dict, show: Callable[[int], str]) -> list[str]:
    """The notes of a message, with the time in the one that says that a part was unsent."""
    return [unsent_line(m, show) if note == PART_UNSENT else note for note in m["notes"]]


def attachment_label(name: Optional[str], state: str, missing_reason: Optional[str] = None) -> str:
    """ "clip.MOV — not on this device: the file wasn't in the data read from it" """
    text = ATTACHMENT_STATES.get(state, state)
    if state == "not_on_device" and missing_reason in MISSING_REASONS:
        text += f": {MISSING_REASONS[missing_reason]}"
    return f"{name or 'Attachment'}{' — ' + text if text else ''}"


def earlier_versions(m: dict) -> list[tuple[Optional[int], list[dict]]]:
    """[(part, versions before the current one)], keeping parts apart. The last version is left out
    only when it is what the message shows now: the record can lack the newest wording, and a part
    that was unsent shows none."""
    parts = {p["part"]: p for p in m["parts"] or []}

    def is_current(part: Optional[int], version: dict) -> bool:
        if m["kind"] == "unsent" or version["text"] is None:
            return False
        now = parts[part]["text"] if part in parts else m["text"]
        return now is not None and version["text"].strip() == now.strip()

    by_part: dict[Optional[int], list[dict]] = {}
    for version in m["edits"] or []:
        by_part.setdefault(version.get("part"), []).append(version)
    out = []
    for part, versions in by_part.items():
        earlier = versions[:-1] if is_current(part, versions[-1]) else versions
        if earlier:
            out.append((part, earlier))
    return out


def version_text(version: dict) -> str:
    return version["text"] if version["text"] is not None else "[couldn't be decoded]"


def person(p: dict) -> str:
    """ "Maya Okafor (+13125550111)" """
    return f"{p['name']} ({', '.join(p['addresses'])})" if p["addresses"] else p["name"]


def counted(n: int, one: str) -> str:
    """"1 message", "2,000 messages"."""
    return f"{n:,} {one}" if n == 1 else f"{n:,} {one}s"
