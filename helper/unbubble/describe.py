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
}
REPLY_UNAVAILABLE = "Replying to a message that isn't in this archive"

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
    "edit_history": "Messages whose edit or unsend record couldn't be read",
    "edit_versions": "Wordings of edited messages that couldn't be decoded",
}
OTHER_COUNTS = {
    "replies_without_parent": "Replies to a message that isn't in the archive",
    "reactions_without_target": "Reactions to a message that isn't in the archive",
    "attachment_records_missing": "Attachments whose record is missing from Messages",
    "poll_votes": "Poll votes, listed without the choice made",
    "messages_in_several_conversations": "Messages that are in more than one conversation, and counted in each",
}


def message_notes(m: dict) -> list[str]:
    """Plain sentences a reader needs to understand this message, usually none."""
    notes = []
    if m["reply_to_guid"] and not m["reply_to"]:
        notes.append(REPLY_UNAVAILABLE)
    if m["notice"]:
        notes.append(NOTICES.get(m["notice"], m["notice"]))
    unsend = m["unsend"] or {}
    if unsend.get("state") == "part":
        notes.append("Part of this message was unsent")
    if unsend.get("state") == "failed" or unsend.get("failed_parts"):
        notes.append("Unsending this message, or part of it, didn't go through for everyone")
    return notes


def attachment_label(name: Optional[str], state: str, missing_reason: Optional[str] = None) -> str:
    """ "clip.MOV — not on this device: the file wasn't in the data read from it" """
    text = ATTACHMENT_STATES.get(state, state)
    if state == "not_on_device" and missing_reason in MISSING_REASONS:
        text += f": {MISSING_REASONS[missing_reason]}"
    return f"{name or 'Attachment'}{' — ' + text if text else ''}"


def earlier_versions(m: dict) -> list[tuple[Optional[int], list[dict]]]:
    """[(part, versions before the current one)], keeping parts apart. When the part itself was
    unsent, every version is an earlier one."""
    unsent = {p["part"] for p in m["parts"] or [] if p["state"] == "unsent"}
    by_part: dict[Optional[int], list[dict]] = {}
    for version in m["edits"] or []:
        by_part.setdefault(version.get("part"), []).append(version)
    out = []
    for part, versions in by_part.items():
        earlier = versions if part in unsent or m["kind"] == "unsent" else versions[:-1]
        if earlier:
            out.append((part, earlier))
    return out


def version_text(version: dict) -> str:
    return version["text"] if version["text"] is not None else "[couldn't be decoded]"
