"""Turn an Apple Messages database (iPhone `sms.db` or Mac `chat.db`) into a Grey Mirror archive.

The archive is our own small SQLite file with a stable schema, so the web app and every
exporter are insulated from Apple's schema drift across iOS/macOS versions. Columns that do not
exist on an older database are read as NULL instead of failing.

Nothing is dropped silently: every row of the source `message` table ends up as a message, as a
reaction, or in `meta.accounting.skipped` with a reason.
"""

from __future__ import annotations

import json
import plistlib
import re
import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Optional

from . import provenance, search_index
from .contacts import ContactBook
from .provenance import SourceFile
from .typedstream_reader import TextRun
from .typedstream_text import decode_parts, decode_raw, read_message_text, without_placeholders
from .util import address_key, apple_to_unix_ms, pretty_address
from .windows_support import stored_file

ProgressFn = Callable[[float, str], None]
AttachmentResolver = Callable[[str], Optional[Path]]

# Version of the archive layout below, stored in the database (user_version) and the manifest.
#   1  Unbubble 1.0 to 1.2 (no version was written)
#   2  (development builds of 1.3 only) sender address, own line and account, raw text, message parts, unsend state, every chat of a
#      message, reasons for missing attachments, and the accounting of skipped and unreadable rows
#   3  whether a sent message went out and to which address, when it was edited, the source's own codes
#      of a system line, attachments that are hidden or whose record is lost, and the hashes of the files
#      it was made from (provenance.py; development builds of 1.3 may lack those, which reads as unknown)
ARCHIVE_FORMAT = 3

ARCHIVE_SCHEMA = f"""
PRAGMA journal_mode = WAL;
PRAGMA user_version = {ARCHIVE_FORMAT};
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS people (
    id INTEGER PRIMARY KEY, key TEXT UNIQUE, name TEXT, addresses TEXT, is_contact INTEGER
);
CREATE TABLE IF NOT EXISTS threads (
    id INTEGER PRIMARY KEY, key TEXT UNIQUE, title TEXT, is_group INTEGER, services TEXT,
    participant_ids TEXT, message_count INTEGER DEFAULT 0, attachment_count INTEGER DEFAULT 0,
    first_ts INTEGER, last_ts INTEGER, last_preview TEXT, from_me_count INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY, thread_id INTEGER, guid TEXT, ts INTEGER, from_me INTEGER,
    sender_id INTEGER, text TEXT, subject TEXT, service TEXT, kind TEXT, system_text TEXT,
    effect TEXT, app TEXT, reply_to_guid TEXT, edits TEXT, is_unsent INTEGER DEFAULT 0,
    is_audio INTEGER DEFAULT 0, read_ts INTEGER, delivered_ts INTEGER, attachment_count INTEGER DEFAULT 0,
    handle TEXT,           -- the address it came from, exactly as stored (NULL when you sent it)
    handle_service TEXT,
    account TEXT,          -- your account it was sent from or received on, e.g. "E:me@example.com"
    line TEXT,             -- your number or address it was sent from or received on
    raw_text TEXT,         -- exact text, when it differs from `text`
    reply_to_part INTEGER,
    parts TEXT,            -- JSON, only for messages with several parts, edits or unsends
    unsend TEXT,           -- JSON {{state: all|part|failed, ts, parts, failed_parts}}
    event TEXT,            -- machine-readable kind of a system line, e.g. poll_vote (see EVENTS)
    related_guid TEXT,     -- the message that event is about
    notice TEXT,           -- why there is nothing (or not everything) to read
    item TEXT,             -- JSON, only for system lines: the codes Messages stored for it
    sent_to TEXT,          -- the address you sent it to, in a conversation with one person
    send_state TEXT,       -- only when a message of yours may not have gone out (see _send_state)
    send TEXT,             -- JSON, what that is based on: the columns as Messages stored them
    edited_ts INTEGER,
    edit_record TEXT,      -- "unreadable" when the record of edits and unsends is damaged
    lost_attachments INTEGER DEFAULT 0,  -- attachments it refers to that Messages has no record of
    hidden_attachments TEXT              -- JSON, names of attachments Messages itself doesn't show
);
CREATE INDEX IF NOT EXISTS idx_messages_guid ON messages(guid);
CREATE TABLE IF NOT EXISTS chats (
    id INTEGER PRIMARY KEY, thread_id INTEGER, guid TEXT, identifier TEXT, service TEXT, account TEXT
);
CREATE TABLE IF NOT EXISTS message_chats (message_id INTEGER, chat_id INTEGER, PRIMARY KEY (message_id, chat_id)) WITHOUT ROWID;
-- Which conversations a message is in (usually one). `messages.thread_id` is the first of them.
CREATE TABLE IF NOT EXISTS thread_messages (
    thread_id INTEGER, ts INTEGER, message_id INTEGER, PRIMARY KEY (thread_id, ts, message_id)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS idx_thread_messages_message ON thread_messages(message_id);
CREATE TABLE IF NOT EXISTS reactions (
    id INTEGER PRIMARY KEY, message_guid TEXT, part INTEGER, kind TEXT, emoji TEXT,
    from_me INTEGER, sender_id INTEGER, ts INTEGER, handle TEXT
);
CREATE INDEX IF NOT EXISTS idx_reactions_guid ON reactions(message_guid);
CREATE TABLE IF NOT EXISTS attachments (
    id INTEGER PRIMARY KEY, message_id INTEGER, guid TEXT, name TEXT, mime TEXT, uti TEXT,
    bytes INTEGER, src_path TEXT, missing INTEGER, is_sticker INTEGER,
    missing_reason TEXT    -- no_path: Messages has no file name for it; not_received: named, but not in the data read
);
CREATE INDEX IF NOT EXISTS idx_attachments_message ON attachments(message_id);
{provenance.SCHEMA}"""

TAPBACKS = {0: "love", 1: "like", 2: "dislike", 3: "laugh", 4: "emphasize", 5: "question", 6: "emoji", 7: "sticker"}
TAPBACK_EMOJI = {"love": "❤️", "like": "👍", "dislike": "👎", "laugh": "😂", "emphasize": "‼️", "question": "❓"}

EFFECTS = {
    "com.apple.MobileSMS.expressivesend.impact": "Slam",
    "com.apple.MobileSMS.expressivesend.loud": "Loud",
    "com.apple.MobileSMS.expressivesend.gentle": "Gentle",
    "com.apple.MobileSMS.expressivesend.invisibleink": "Invisible Ink",
    "com.apple.messages.effect.CKConfettiEffect": "Confetti",
    "com.apple.messages.effect.CKFireworksEffect": "Fireworks",
    "com.apple.messages.effect.CKHeartEffect": "Love",
    "com.apple.messages.effect.CKHappyBirthdayEffect": "Balloons",
    "com.apple.messages.effect.CKShootingStarEffect": "Shooting Star",
    "com.apple.messages.effect.CKSparklesEffect": "Celebration",
    "com.apple.messages.effect.CKSpotlightEffect": "Spotlight",
    "com.apple.messages.effect.CKLasersEffect": "Lasers",
    "com.apple.messages.effect.CKEchoEffect": "Echo",
}

# What a system line says, by the codes Messages stores: (item_type, group_action_type), None meaning
# any. A pair that isn't listed gets a neutral line with its codes, because a guess would be a
# statement about a person. {actor} did it, {other} is who it was about.
EVENTS = {
    (1, 0): ("member_added", "{actor} added {other}"),
    (1, 1): ("member_removed", "{actor} removed {other}"),
    (3, 0): ("member_left", "{actor} left the conversation"),
    (3, 1): ("photo_changed", "{actor} changed the group photo"),
    (3, 2): ("photo_removed", "{actor} removed the group photo"),
    (3, 4): ("background_changed", "{actor} changed the conversation background"),
    (3, 6): ("background_removed", "{actor} removed the conversation background"),
    (5, None): ("audio_kept", "{actor} kept an audio message"),
    (6, None): ("shareplay", "FaceTime or SharePlay activity"),
}
UNKNOWN_EVENT = "unknown"

_ASSOC_GUID = re.compile(r"^(?:p:\d+/|bp:)?(.+)$")
_ASSOC_PART = re.compile(r"^p:(\d+)/")
_STICKER_PLACED, _STICKER_TAPBACK, _POLL_VOTE = 1000, 7, 4000


class _DamagedText(str):
    """A text column whose bytes were not valid UTF-8 (the bad ones read as U+FFFD)."""


def _text_factory(raw: bytes) -> str:
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return _DamagedText(raw.decode("utf-8", errors="replace"))


@dataclass
class NormalizeResult:
    threads: int = 0
    messages: int = 0
    attachments: int = 0
    missing_attachments: int = 0
    reactions: int = 0
    people: int = 0
    first_ts: Optional[int] = None
    last_ts: Optional[int] = None
    warnings: list[str] = field(default_factory=list)
    accounting: dict = field(default_factory=dict)


def _columns(con: sqlite3.Connection, table: str) -> set[str]:
    try:
        return {row[1] for row in con.execute(f"PRAGMA table_info({table})")}
    except sqlite3.DatabaseError:
        return set()


def _select(cols: set[str], wanted: list[str], alias: str = "") -> str:
    prefix = f"{alias}." if alias else ""
    return ", ".join(f"{prefix}{c}" if c in cols else f"NULL AS {c}" for c in wanted)


def _app_label(bundle_id: Optional[str]) -> Optional[str]:
    if not bundle_id:
        return None
    if "URLBalloonProvider" in bundle_id:
        return "link"
    if "PassbookUIService" in bundle_id or "ApplePay" in bundle_id:
        return "Apple Cash"
    if "Handwriting" in bundle_id or "DigitalTouch" in bundle_id:
        return "Handwriting"
    if "findmy" in bundle_id.lower() or "location" in bundle_id.lower():
        return "Location"
    tail = bundle_id.rsplit(":", 1)[-1].rsplit(".", 1)[-1]
    if tail == "Polls":
        return "Poll"
    return tail or "iMessage app"


def _association(guid: Optional[str]) -> tuple[Optional[str], int]:
    """Split "p:2/GUID" (part 2 of a message) or "bp:GUID" (its bubble) into guid and part."""
    if not guid:
        return None, 0
    target, part = _ASSOC_GUID.match(guid), _ASSOC_PART.match(guid)
    return (target.group(1) if target else guid), int(part.group(1)) if part else 0


@dataclass
class _SummaryInfo:
    """`message_summary_info`: edits and unsends, each belonging to a part of the message."""

    edits: dict[int, list[dict]] = field(default_factory=dict)  # part -> versions, oldest first
    retracted: list[int] = field(default_factory=list)
    failed_retractions: list[int] = field(default_factory=list)
    readable: bool = True


def _part_numbers(value: object) -> tuple[list[int], bool]:
    """(the parts it names, whether all of it could be read). None is a list that isn't there."""
    if value is None:
        return [], True
    if not isinstance(value, (list, tuple, dict)):
        return [], False
    numbers = [v for v in value if isinstance(v, int) or (isinstance(v, str) and v.isdecimal())]
    return sorted({int(v) for v in numbers}), len(numbers) == len(value)


def _read_summary_info(blob: Optional[bytes]) -> _SummaryInfo:
    out = _SummaryInfo()
    if not blob:
        return out
    try:
        info = plistlib.loads(bytes(blob))
    except Exception:
        info = None
    if not isinstance(info, dict):
        out.readable = False
        return out
    history = info.get("ec", {})
    if not isinstance(history, dict):
        out.readable, history = False, {}
    for key, versions in history.items():
        if not str(key).isdecimal() or not isinstance(versions, list):
            out.readable = False
            continue
        found = []
        for version in versions:
            if not isinstance(version, dict):
                out.readable, version = False, {}
            text, damaged = decode_raw(version.get("t") if isinstance(version.get("t"), bytes) else None)
            when = version.get("d")
            entry = {"part": int(key), "text": without_placeholders(text) if text is not None else None,
                     "ts": apple_to_unix_ms(when) if isinstance(when, (int, float)) else None}
            if entry["text"] != text:
                entry["raw_text"] = text
            if damaged:
                entry["damaged"] = True
            found.append(entry)
        if all(v["ts"] is not None for v in found):
            found.sort(key=lambda v: v["ts"])
        out.edits[int(key)] = found
    out.retracted, whole = _part_numbers(info.get("rp"))
    out.failed_retractions, also_whole = _part_numbers(info.get("rdfp"))
    out.readable = out.readable and whole and also_whole
    return out


def _message_parts(runs: list[TextRun], info: _SummaryInfo, raw: Optional[str], edited: bool) -> Optional[list[dict]]:
    """One entry per part, for messages where parts matter. A part's text is None when unknown."""
    changed = {*info.edits, *info.retracted, *info.failed_retractions}
    if all(r.part == 0 for r in runs) and not changed:
        return None
    by_part = {r.part: r for r in runs}
    if not runs and raw and changed == {0} and not info.retracted:
        by_part[0] = TextRun(0, raw)  # the only part there is
    out = []
    for n in sorted({*by_part, *info.edits, *info.retracted, *info.failed_retractions}):
        run, versions = by_part.get(n), info.edits.get(n, [])
        text = without_placeholders(run.text) if run else None
        newest = versions[-1]["text"] if versions else None
        if run is None and n in info.retracted:
            state = "unsent"
        else:
            state = "edited" if len(versions) > 1 or (edited and versions and newest != text) else "kept"
            if run is None and newest and newest.strip() and newest.strip() in (raw or ""):
                text = newest
        entry = {"part": n, "state": state, "text": text}
        if run and run.attachment_guid:
            entry["attachment_guid"] = run.attachment_guid
        if run and text != run.text and not run.attachment_guid:
            entry["raw_text"] = run.text
        if n in info.failed_retractions:
            entry["unsend_failed"] = True
        out.append(entry)
    return out


def _send_state(error: Optional[int], is_sent: Optional[int], arrived: bool, schedule_type: Optional[int]) -> Optional[str]:
    """What the stored columns say about a message of yours, or None when nothing suggests that it
    didn't go out: failed, failed_but_delivered, scheduled (Send Later, not sent yet) or unconfirmed
    (Messages hasn't marked it as sent, and doesn't say why)."""
    if error:
        return "failed_but_delivered" if arrived else "failed"
    if is_sent is None or is_sent or arrived:
        return None
    return "scheduled" if schedule_type else "unconfirmed"


def _location_line(status: Optional[int], direction: Optional[int], actor: str) -> tuple[str, str]:
    """share_status is 0 when sharing starts and 1 when it stops. share_direction other than 0 leaves
    open whose location it is, so the line then doesn't say."""
    if status not in (0, 1):
        return "location_sharing", f"Location sharing changed ({actor})"
    event = "location_stopped" if status else "location_started"
    if direction:
        return event, f"Location sharing {'stopped' if status else 'started'} ({actor})"
    return event, f"{actor} {'stopped' if status else 'started'} sharing a location"


def _reply_part(value: Optional[str]) -> Optional[int]:
    """`thread_originator_part` is "part:start:length"."""
    head = str(value).split(":", 1)[0] if value is not None else ""
    return int(head) if head.isdigit() else None


def normalize(
    source_db: Path,
    archive_db: Path,
    contacts: ContactBook,
    resolve_attachment: AttachmentResolver,
    *,
    source_label: str,
    region: str = "US",
    progress: ProgressFn = lambda f, s: None,
    acquisition: Optional[dict] = None,
    sources: Iterable[SourceFile] = (),
    remember_hashes: Optional[Path] = None,
) -> NormalizeResult:
    """`acquisition` (what is known about the phone and how it was read) and `sources` (files that were
    read before this) go into the archive's record of where it came from. `remember_hashes` is a file
    in which the hashes of a phone's photos are kept for its next reading."""
    sources = [*contacts.sources, *sources]
    started = min([provenance.now(), *(s.hashed for s in sources if s.hashed)])
    progress(0.0, "Copying the messages database")
    with provenance.database(source_db, "messages_database") as (copy, read):
        return _normalize(copy, archive_db, contacts, resolve_attachment, source_label=source_label, region=region, progress=progress,
                          started=started, acquisition=acquisition or {}, sources=[*read, *sources],
                          remember_hashes=remember_hashes)


def _normalize(
    source_db: Path, archive_db: Path, contacts: ContactBook, resolve_attachment: AttachmentResolver, *, source_label: str,
    region: str, progress: ProgressFn, started: int, acquisition: dict, sources: list[SourceFile], remember_hashes: Optional[Path],
) -> NormalizeResult:
    result = NormalizeResult()
    src = sqlite3.connect(source_db)
    src.text_factory = _text_factory
    if archive_db.exists():
        archive_db.unlink()
    out = sqlite3.connect(archive_db)
    out.executescript(ARCHIVE_SCHEMA)

    # ---- people ---------------------------------------------------------------------------
    progress(0.02, "Reading contacts")
    handle_cols = _columns(src, "handle")
    handles = {
        row[0]: (row[1], row[2])
        for row in src.execute(f"SELECT ROWID, {_select(handle_cols, ['id', 'service'])} FROM handle")
    }
    person_ids: dict[str, int] = {}
    person_rows: dict[int, dict] = {}
    handle_to_person: dict[int, int] = {}

    def person_for(address: Optional[str]) -> Optional[int]:
        if not address:
            return None
        contact = contacts.lookup(address)
        key = f"c:{contact.contact_id}" if contact else f"a:{address_key(address, region)}"
        pid = person_ids.get(key)
        if pid is None:
            pid = len(person_ids) + 1
            person_ids[key] = pid
            person_rows[pid] = {
                "key": key,
                "name": contact.name if contact else pretty_address(address, region),
                "addresses": [],
                "is_contact": 1 if contact else 0,
            }
        if address not in person_rows[pid]["addresses"]:
            person_rows[pid]["addresses"].append(address)
        return pid

    for hid, (addr, _service) in handles.items():
        pid = person_for(addr)
        if pid:
            handle_to_person[hid] = pid

    # ---- chats -> threads -----------------------------------------------------------------
    progress(0.05, "Mapping conversations")
    chat_cols = _columns(src, "chat")
    chats = list(
        src.execute(
            f"SELECT ROWID, {_select(chat_cols, ['guid', 'chat_identifier', 'display_name', 'service_name', 'style', 'account_login'])} FROM chat"
        )
    )
    one_to_one: dict[int, str] = {}  # chat -> the address of its only other person
    chat_members: dict[int, list[int]] = defaultdict(list)
    for chat_id, handle_id in src.execute("SELECT chat_id, handle_id FROM chat_handle_join"):
        pid = handle_to_person.get(handle_id)
        if pid and pid not in chat_members[chat_id]:
            chat_members[chat_id].append(pid)

    thread_key_for_chat: dict[int, str] = {}
    threads: dict[str, dict] = {}
    for chat_id, guid, identifier, display_name, service, style, _account in chats:
        members = chat_members.get(chat_id, [])
        is_group = style == 43 or len(members) > 1
        if not is_group and not members and identifier:
            pid = person_for(identifier)
            members = [pid] if pid else []
        if not is_group and identifier:
            one_to_one[chat_id] = identifier
        if is_group:
            key = f"g:{guid or chat_id}"
        elif members:
            key = f"p:{person_rows[members[0]]['key']}"
        else:
            key = f"x:{guid or chat_id}"
        thread_key_for_chat[chat_id] = key
        t = threads.setdefault(
            key,
            {"is_group": is_group, "members": [], "services": set(), "display_name": None},
        )
        for m in members:
            if m not in t["members"]:
                t["members"].append(m)
        if service:
            t["services"].add(service)
        if display_name and not t["display_name"]:
            t["display_name"] = display_name

    thread_ids: dict[str, int] = {}
    for idx, (key, t) in enumerate(threads.items(), start=1):
        thread_ids[key] = idx
        if t["display_name"]:
            title = t["display_name"]
        else:
            names = [person_rows[m]["name"] for m in t["members"]]
            if not names:
                title = "Unknown"
            elif len(names) <= 3:
                title = ", ".join(names[:-1]) + (" & " if len(names) > 1 else "") + names[-1]
            else:
                title = f"{names[0]}, {names[1]} & {len(names) - 2} others"
        t["title"] = title

    # A message can be in several chats, and so in several conversations.
    message_chats: dict[int, list[int]] = {}
    for chat_id, message_id in src.execute("SELECT chat_id, message_id FROM chat_message_join ORDER BY chat_id"):
        if chat_id in thread_key_for_chat:
            message_chats.setdefault(message_id, []).append(chat_id)
    recently_deleted: set[int] = set()
    if _columns(src, "chat_recoverable_message_join"):
        recently_deleted = {row[0] for row in src.execute("SELECT message_id FROM chat_recoverable_message_join")}
    skipped: Counter = Counter()
    unreadable: Counter = Counter()
    app_messages: Counter = Counter()

    # ---- attachments index ----------------------------------------------------------------
    att_cols = _columns(src, "attachment")
    att_by_message: dict[int, list[tuple]] = defaultdict(list)
    lost_by_message: dict[int, int] = {}
    if _columns(src, "message_attachment_join"):
        known = " WHERE attachment_id NOT IN (SELECT ROWID FROM attachment)" if att_cols else ""
        lost_by_message = dict(src.execute(
            f"SELECT message_id, COUNT(*) FROM message_attachment_join{known} GROUP BY message_id"))
    lost_attachment_records = sum(lost_by_message.values())
    if att_cols:
        q = (
            "SELECT maj.message_id, a.ROWID, "
            + _select(att_cols, ["guid", "filename", "mime_type", "uti", "transfer_name", "total_bytes", "is_sticker", "hide_attachment"], "a")
            + " FROM message_attachment_join maj JOIN attachment a ON a.ROWID = maj.attachment_id"
        )
        for row in src.execute(q):
            att_by_message[row[0]].append(row[1:])

    # ---- messages -------------------------------------------------------------------------
    msg_cols = _columns(src, "message")
    wanted = [
        "guid", "text", "attributedBody", "handle_id", "is_from_me", "date", "date_read",
        "date_delivered", "service", "subject", "associated_message_guid", "associated_message_type",
        "associated_message_emoji", "thread_originator_guid", "expressive_send_style_id", "item_type",
        "group_action_type", "group_title", "other_handle", "message_summary_info", "date_edited",
        "date_retracted", "is_audio_message", "balloon_bundle_id", "account", "destination_caller_id",
        "thread_originator_part", "error", "is_sent", "is_delivered", "schedule_type", "schedule_state",
        "share_status", "share_direction",
    ]
    source_rows = src.execute("SELECT COUNT(*) FROM message").fetchone()[0]
    total = source_rows or 1
    cursor = src.execute(f"SELECT ROWID, {_select(msg_cols, wanted)} FROM message ORDER BY date, ROWID")

    stats: dict[int, dict] = defaultdict(lambda: {"count": 0, "att": 0, "first": None, "last": None, "preview": None, "me": 0})
    pending_reactions: list[tuple] = []
    latest_group_title: dict[int, Optional[str]] = {}
    msg_batch: list[tuple] = []
    att_batch: list[tuple] = []
    chat_batch: list[tuple[int, int]] = []
    member_batch: list[tuple[int, int, int]] = []
    seen = hidden_attachments = poll_votes = in_several = unknown_events = 0
    send_states: Counter = Counter()
    same_name = Counter(p["name"].casefold() for p in person_rows.values())

    def name_of(pid: Optional[int], from_me: object = 0, unknown: str = "Someone") -> str:
        """For system lines, which are plain text: people who share a name get their address too."""
        if from_me:
            return "You"
        if not pid:
            return unknown
        p = person_rows[pid]
        return f"{p['name']} ({p['addresses'][0]})" if same_name[p["name"].casefold()] > 1 else p["name"]

    def flush() -> None:
        if msg_batch:
            out.executemany(
                "INSERT INTO messages (id, thread_id, guid, ts, from_me, sender_id, text, subject, service, kind,"
                " system_text, effect, app, reply_to_guid, edits, is_unsent, is_audio, read_ts, delivered_ts, attachment_count,"
                " handle, handle_service, account, line, raw_text, reply_to_part, parts, unsend, event, related_guid, notice,"
                " item, sent_to, send_state, send, edited_ts, edit_record, lost_attachments, hidden_attachments)"
                f" VALUES ({','.join('?' * 39)})",
                msg_batch,
            )
            msg_batch.clear()
        if att_batch:
            out.executemany(
                "INSERT INTO attachments (message_id, guid, name, mime, uti, bytes, src_path, missing, is_sticker, missing_reason)"
                " VALUES (?,?,?,?,?,?,?,?,?,?)",
                att_batch,
            )
            att_batch.clear()
        out.executemany("INSERT OR IGNORE INTO message_chats (message_id, chat_id) VALUES (?,?)", chat_batch)
        chat_batch.clear()
        out.executemany("INSERT OR IGNORE INTO thread_messages (thread_id, ts, message_id) VALUES (?,?,?)", member_batch)
        member_batch.clear()

    for row in cursor:
        seen += 1
        if seen % 5000 == 0:
            progress(0.08 + 0.82 * seen / total, f"Rebuilding messages ({seen:,} of {total:,})")
            flush()
        (rowid, guid, text, body, handle_id, from_me, date, date_read, date_delivered, service, subject,
         assoc_guid, assoc_type, assoc_emoji, reply_guid, effect_id, item_type, group_action, group_title,
         other_handle, summary_info, date_edited, date_retracted, is_audio, balloon, account, line, reply_part,
         error, is_sent, is_delivered, schedule_type, schedule_state, share_status, share_direction) = row

        in_chats = message_chats.get(rowid)
        if not in_chats:
            skipped["recently_deleted" if rowid in recently_deleted else "no_conversation"] += 1
            continue
        in_threads = list(dict.fromkeys(thread_ids[thread_key_for_chat[c]] for c in in_chats))
        thread_id = in_threads[0]
        ts = apple_to_unix_ms(date)
        sender = None if from_me else handle_to_person.get(handle_id)
        address, address_service = (None, None) if from_me else handles.get(handle_id, (None, None))
        assoc_type = assoc_type or 0
        assoc_target, assoc_part = _association(assoc_guid)

        # Tapbacks are stored as standalone messages pointing at their target.
        if assoc_target and (2000 <= assoc_type <= 2007 or 3000 <= assoc_type <= 3007 or assoc_type == _STICKER_PLACED):
            kind = "sticker" if assoc_type == _STICKER_PLACED else TAPBACKS[assoc_type % 1000]
            # Each person has one tapback per part, one sticker tapback, and any number of placed
            # stickers. They don't replace each other.
            slot: object = "tapback"
            if assoc_type == _STICKER_PLACED:
                slot = rowid
            elif assoc_type % 1000 == _STICKER_TAPBACK:
                slot = "sticker"
            pending_reactions.append(
                (assoc_target, assoc_part, kind, assoc_emoji or TAPBACK_EMOJI.get(kind), int(bool(from_me)), sender, ts,
                 address, slot, assoc_type >= 3000)
            )
            continue

        content = read_message_text(text, body, damaged=isinstance(text, _DamagedText), app=bool(balloon))
        body_text = content.display
        info = _read_summary_info(summary_info)
        runs = decode_parts(body)
        if text and "".join(r.text for r in runs) != text:
            runs = []  # the body describes something other than the text we show
        edited_ts = apple_to_unix_ms(date_edited)
        parts = _message_parts(runs, info, content.raw, bool(edited_ts))
        shown_now = {p["part"]: p["text"] for p in parts or []}
        # One stored wording is a sign of an edit only if the message has an edit date. Messages sets
        # that date for an unsend too, and then an unchanged part isn't an edited one.
        edits = [v for n, versions in sorted(info.edits.items()) for v in versions
                 if len(versions) > 1 or (edited_ts and not (info.retracted and versions[-1]["text"] == shown_now.get(n)))]
        kind = "message"
        system_text = event = related = item = None
        app = _app_label(balloon)
        item_type = item_type or 0
        if item_type != 0:
            kind = "system"
            actor = name_of(sender, from_me)
            other_name = name_of(handle_to_person.get(other_handle), unknown="someone")
            item = {"item_type": item_type, "group_action_type": group_action, "share_status": share_status,
                    "share_direction": share_direction}
            action = group_action or 0
            if item_type == 2:
                latest_group_title[thread_id] = group_title or None
                event = "renamed" if group_title else "name_removed"
                system_text = f"{actor} named the conversation “{group_title}”" if group_title else f"{actor} removed the name"
            elif item_type == 4 and not action:
                event, system_text = _location_line(share_status, share_direction, actor)
            elif found := EVENTS.get((item_type, action)) or EVENTS.get((item_type, None)):
                event, system_text = found[0], found[1].format(actor=actor, other=other_name)
            else:
                event = UNKNOWN_EVENT
                system_text = f"Conversation update of a kind this app doesn't know (type {item_type}, action {action})"
                unknown_events += 1
        if assoc_target and assoc_type == _POLL_VOTE:
            kind, event, related = "system", "poll_vote", assoc_target
            system_text = f"{name_of(sender, from_me)} voted in a poll"
            poll_votes += 1

        atts = att_by_message.get(rowid, [])
        visible_atts = [a for a in atts if not a[-1]]
        # The data behind a link preview or app is hidden by design; the message already shows its app.
        hidden_names = [a[5] or (Path(a[2]).name if a[2] else "attachment") for a in atts if a[-1]]
        hidden_attachments += len(hidden_names)
        if app:
            hidden_names = [n for n in hidden_names if not n.endswith(".pluginPayloadAttachment")]
        lost = lost_by_message.get(rowid, 0)
        if not lost and not atts and not app and content.raw:
            lost = content.raw.count("\ufffc")  # the text has a place for an attachment, and that is all
            lost_attachment_records += lost

        # "Unsent" means nothing of the message is left. When something survived it stays visible.
        unsend = None
        if info.retracted or date_retracted or info.failed_retractions:
            if not (info.retracted or date_retracted):
                state = "failed"
            elif body_text or subject or visible_atts or hidden_names or lost or content.undecodable:
                state = "part"
            else:
                state = "all"
                kind = "unsent"
            unsend = {"state": state, "ts": apple_to_unix_ms(date_retracted), "parts": info.retracted,
                      "failed_parts": info.failed_retractions}

        notice = None
        if kind == "message":
            if content.undecodable:
                notice = "undecodable"
            elif content.damaged:
                notice = "damaged_text"
            elif not (body_text or subject or visible_atts or hidden_names or lost or app):
                notice = "spaces" if content.raw and content.raw.isspace() else "empty"
            if app:
                app_messages[app] += 1
        if notice:
            unreadable[notice] += 1
        unreadable["edit_history"] += not info.readable
        unreadable["edit_versions"] += sum(v["text"] is None for versions in info.edits.values() for v in versions)
        unreadable["edit_versions_damaged"] += sum("damaged" in v for versions in info.edits.values() for v in versions)

        delivered_ts, read_ts = apple_to_unix_ms(date_delivered), apple_to_unix_ms(date_read)
        send_state = send = sent_to = None
        if from_me and kind != "system":
            send_state = _send_state(error, is_sent, bool(is_delivered or delivered_ts or read_ts), schedule_type)
            send_states[send_state] += 1
            sent_to = next((one_to_one[c] for c in in_chats if c in one_to_one), None)
            if not sent_to and not threads[thread_key_for_chat[in_chats[0]]]["is_group"]:
                sent_to = handles.get(handle_id, (None,))[0]
        if send_state or error or schedule_type:
            send = {"error": error, "is_sent": is_sent, "is_delivered": is_delivered,
                    "schedule_type": schedule_type, "schedule_state": schedule_state}
        waiting, sent_by_me = send_state == "scheduled", bool(from_me) and send_state not in ("scheduled", "failed")

        for a_rowid, a_guid, filename, mime, uti, transfer_name, total_bytes, is_sticker, _hidden in visible_atts:
            src_path = resolve_attachment(filename) if filename else None
            reason = "no_path" if not src_path else None if stored_file(src_path) else "not_received"
            result.missing_attachments += reason is not None
            att_batch.append(
                (rowid, a_guid, transfer_name or (Path(filename).name if filename else "attachment"),
                 mime, uti, total_bytes, str(src_path) if src_path else None, int(reason is not None), int(bool(is_sticker)),
                 reason)
            )
        result.attachments += len(visible_atts)

        msg_batch.append(
            (rowid, thread_id, guid, ts, int(bool(from_me)), sender, body_text, subject, service, kind,
             system_text, EFFECTS.get(effect_id or "", None), app, reply_guid,
             json.dumps(edits) if edits else None, int(kind == "unsent"), int(bool(is_audio)),
             read_ts, delivered_ts, len(visible_atts),
             address, address_service, account, line, content.raw if content.raw != body_text else None,
             _reply_part(reply_part) if reply_guid else None, json.dumps(parts) if parts else None,
             json.dumps(unsend) if unsend else None, event, related, notice,
             json.dumps(item) if item else None, sent_to, send_state, json.dumps(send) if send else None, edited_ts,
             None if info.readable else "unreadable", lost, json.dumps(hidden_names) if hidden_names else None)
        )
        result.messages += 1
        in_several += len(in_threads) > 1
        chat_batch.extend((rowid, c) for c in in_chats)
        for tid in in_threads:
            member_batch.append((tid, ts or 0, rowid))
            s = stats[tid]
            s["count"] += 1
            s["att"] += len(visible_atts)
            s["me"] += sent_by_me
            if ts is None or waiting:
                continue  # a scheduled message has a date in the future, on which nothing has happened yet
            s["first"] = ts if s["first"] is None else min(s["first"], ts)
            if s["last"] is None or ts >= s["last"]:
                s["last"] = ts
                if kind == "message":
                    s["preview"] = body_text or (
                        f"{len(visible_atts)} attachment{'s' if len(visible_atts) != 1 else ''}" if visible_atts
                        else app or s["preview"])
        if ts is not None and not waiting:
            result.first_ts = ts if result.first_ts is None else min(result.first_ts, ts)
            result.last_ts = ts if result.last_ts is None else max(result.last_ts, ts)
    flush()

    # ---- reactions: replay adds/removes in order so the final state is what the user saw ---
    progress(0.92, "Applying reactions")
    state: dict[tuple, tuple] = {}
    taken_back = replaced = 0
    for target, part, kind, emoji, rme, sender, ts, address, slot, removed in pending_reactions:
        who = ("me",) if rme else ("p", sender)
        key = (target, part, who, slot)
        if removed:
            taken_back += state.pop(key, None) is not None
        else:
            replaced += key in state
            state[key] = (target, part, kind, emoji, rme, sender, ts, address)
    out.executemany(
        "INSERT INTO reactions (message_guid, part, kind, emoji, from_me, sender_id, ts, handle) VALUES (?,?,?,?,?,?,?,?)",
        list(state.values()),
    )
    result.reactions = len(state)

    # ---- write threads + people -----------------------------------------------------------
    progress(0.94, "Saving conversations")
    for key, t in threads.items():
        tid = thread_ids[key]
        s = stats.get(tid)
        if not s or s["count"] == 0:
            continue
        if not t["display_name"] and latest_group_title.get(tid):
            t["title"] = latest_group_title[tid]
        out.execute(
            "INSERT INTO threads (id, key, title, is_group, services, participant_ids, message_count, attachment_count,"
            " first_ts, last_ts, last_preview, from_me_count) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (tid, key, t["title"], int(t["is_group"]), json.dumps(sorted(t["services"])), json.dumps(t["members"]),
             s["count"], s["att"], s["first"], s["last"], s["preview"], s["me"]),
        )
        result.threads += 1
    out.executemany(
        "INSERT INTO people (id, key, name, addresses, is_contact) VALUES (?,?,?,?,?)",
        [(pid, p["key"], p["name"], json.dumps(p["addresses"]), p["is_contact"]) for pid, p in person_rows.items()],
    )
    result.people = len(person_rows)
    out.executemany(
        "INSERT INTO chats (id, thread_id, guid, identifier, service, account) VALUES (?,?,?,?,?,?)",
        [(cid, thread_ids[thread_key_for_chat[cid]], guid, identifier, service, account)
         for cid, guid, identifier, _name, service, _style, account in chats],
    )

    # ---- where it came from ---------------------------------------------------------------
    stored = out.execute("SELECT id, src_path FROM attachments WHERE NOT missing ORDER BY id").fetchall()
    progress(0.95, "Recording the hash of each photo and file")
    sources += provenance.read_attachments(stored, remember_hashes, lambda n, of: progress(
        0.95 + 0.02 * n / of, f"Recording the hash of each photo and file ({n:,} of {of:,})"))

    def count(sql: str) -> int:
        return out.execute(sql).fetchone()[0]

    # source_rows == messages + reaction_rows + everything in skipped
    result.accounting = {
        "source_rows": source_rows,
        "messages": result.messages,
        "reaction_rows": len(pending_reactions),
        "skipped": dict(skipped),
        "unreadable": {k: v for k, v in unreadable.items() if v},
        "app_messages": dict(app_messages),
        "poll_votes": poll_votes,
        "messages_in_several_conversations": in_several,
        "unknown_events": unknown_events,
        **{f"send_{state}": n for state, n in send_states.items() if state},
        "reactions_taken_back": taken_back,
        "reactions_replaced": replaced,
        "replies_without_parent": count(
            "SELECT COUNT(*) FROM messages WHERE reply_to_guid IS NOT NULL AND reply_to_guid NOT IN"
            " (SELECT guid FROM messages WHERE guid IS NOT NULL)"),
        "reactions_without_target": count(
            "SELECT COUNT(*) FROM reactions WHERE message_guid NOT IN (SELECT guid FROM messages WHERE guid IS NOT NULL)"),
        "attachment_records_missing": lost_attachment_records,
        "attachments_hidden_by_messages": hidden_attachments,
        "attachments_missing": {r: n for r, n in out.execute(
            "SELECT missing_reason, COUNT(*) FROM attachments WHERE missing GROUP BY missing_reason")},
    }
    meta = {
        "source": source_label,
        "threads": result.threads,
        "messages": result.messages,
        "attachments": result.attachments,
        "missing_attachments": result.missing_attachments,
        "reactions": result.reactions,
        "people": result.people,
        "first_ts": result.first_ts,
        "last_ts": result.last_ts,
        "contacts_resolved": len(contacts),
        "format_version": ARCHIVE_FORMAT,
        "accounting": result.accounting,
        "build": search_index.new_build(),
    }
    out.executemany("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", [(k, json.dumps(v)) for k, v in meta.items()])
    provenance.write(out, sources, provenance.acquisition(started, acquisition))
    out.commit()
    whole = provenance.into_one_file(out)
    out.close()
    src.close()
    if not whole:  # the hash of the archive is made from that file
        raise OSError("The messages couldn't be written completely.")
    search_index.ensure(archive_db.parent, lambda f: progress(0.97 + 0.03 * f, "Indexing for search"))
    progress(1.0, "Done")
    return result
