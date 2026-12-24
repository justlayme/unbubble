"""The words used for anything unusual about a message or attachment.

One place, so the app, the offline page, the PDF and the spreadsheet all say the same thing, and
none of them claims more than the data shows.
"""

from __future__ import annotations

from typing import Optional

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


MESSAGE_NUMBERS = ("The number of a message is the same in every format of this export: No. in documents, message_id in tables, id in the "
                   "JSON. Numbers are given for the whole archive: some are missing here because they belong to other conversations, "
                   "to reactions, or to messages the filter left out, and they needn't follow the order of time.")


def time_zone(name: str) -> str:
    """Said by every format, in the same words."""
    return f"Times are in the time zone {name}"


def excerpt(shown: int, left_out: int) -> str:
    """Said wherever a conversation is shown that isn't whole."""
    total = shown + left_out
    return (f"This is an excerpt: {shown:,} of the {total:,} messages in this conversation. "
            f"The filter left out {left_out:,}.") if left_out else ""


def left_out_lines(totals: dict, in_these: int) -> list[str]:
    """How much the filter left out, for the export report. `in_these`: from conversations that are in the export."""
    n = totals["left_out"]
    lines = [f"{totals['messages']:,} message{'s are' if totals['messages'] != 1 else ' is'} in this export. The filter left out {n:,} of the "
             f"{totals['messages'] + n:,} in the archive, {in_these:,} of them from conversations that are in this export."]
    if totals["undated"]:
        lines.append(f"{totals['undated']:,} of those left out have no date stored, so it isn't known whether they belong to these dates.")
    if totals["without_line"]:
        lines.append(f"{totals['without_line']:,} of those left out have no number or address of yours stored, so it isn't known which it was.")
    lines.append("Reactions, edits, and delivered and read times are shown with their message, also when they came later than the dates chosen.")
    return lines


def message_notes(m: dict) -> list[str]:
    """Plain sentences a reader needs to understand this message, usually none."""
    notes = []
    if m["reply_to_guid"] and not m["reply_to"]:
        notes.append(REPLY_LEFT_OUT if m.get("reply_to_left_out") else REPLY_UNAVAILABLE)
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
        notes.append("Part of this message was unsent")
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


def counted(n: int, one: str) -> str:
    """"1 message", "2,000 messages"."""
    return f"{n:,} {one}" if n == 1 else f"{n:,} {one}s"
