"""Read side of a captured archive: summaries, conversation lists, counts, paged messages and search.

`Archive.select` gives the same archive reduced to a selection. Every way of reading messages goes
through `_in_thread` or `_picked`, so whoever reads the reduced one can't see past the selection.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import threading
import time
import unicodedata
import uuid
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Optional

from . import describe, provenance, query, search_index
from .clock import Clock
from .normalize import ARCHIVE_FORMAT
from .selection import Resolved, Selection, attachment_type, resolve
from .util import address_key, data_dir, phone_digits
from .windows_support import longpath, remove, stored_file


@dataclass
class _Connection:
    con: Optional[sqlite3.Connection] = None
    searches: bool = False  # whether the search index is attached to it


class NotDeleted(Exception):
    """Some or all of an archive is still on disk. The message says which, for the person who deleted it."""


class ArchiveTooNew(ValueError):
    """Written by a later Unbubble; reading it with this one could misstate what it holds."""


def archives_root() -> Path:
    root = data_dir() / "archives"
    root.mkdir(parents=True, exist_ok=True)
    return root


# Conversations without a date come last, whichever way the dates go; ties are always in the same order.
_ORDER: dict[str, Callable[[dict], tuple]] = {
    "recent": lambda t: (t["last_ts"] is None, -(t["last_ts"] or 0), t["id"]),
    "oldest": lambda t: (t["first_ts"] is None, t["first_ts"] or 0, t["id"]),
    "name": lambda t: (not (k := [w for w, _, _ in query.tokens(t["title"])]), k, t["title"], t["id"]),
    "messages": lambda t: (-t["message_count"], t["id"]),
}
SORTS = tuple(_ORDER)


def is_damaged(e: sqlite3.DatabaseError) -> bool:
    """Whether the archive itself is broken, and not only busy, locked or on a disk that is full."""
    return getattr(e, "sqlite_errorcode", 0) & 0xFF in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB) or "no such table" in str(e)


class Archive:
    # Joined to every query that has `messages m`; an archive reduced to a selection fills it in.
    _picked = ""
    _only_threads: Optional[tuple[int, ...]] = None  # the conversations that were chosen for it, if any were

    def __init__(self, archive_id: str) -> None:
        if not archive_id or "/" in archive_id or "\\" in archive_id or ".." in archive_id:
            raise ValueError("Invalid archive id")
        self.id = archive_id
        self.dir = archives_root() / archive_id
        if not (self.dir / "manifest.json").exists():
            raise FileNotFoundError(f"No archive {archive_id}")
        self._connections: dict[int, _Connection] = {}  # by thread
        self._version = 0
        self._labels: dict[int, dict[int, str]] = {}
        self._senders: Optional[dict[int, set[int]]] = None
        self._recording: Optional[dict] = None
        self._opening = threading.RLock()

    # ---- lifecycle ------------------------------------------------------------------------

    @staticmethod
    def create(source: str, label: str, extra: Optional[dict] = None) -> Path:
        archive_id = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
        directory = archives_root() / archive_id
        directory.mkdir(parents=True)
        manifest = {"id": archive_id, "source": source, "label": label, "created": int(time.time() * 1000),
                    "format_version": ARCHIVE_FORMAT,
                    "status": "building", **(extra or {})}
        (directory / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        return directory

    @staticmethod
    def finalize(directory: Path, **fields: Any) -> None:
        path = directory / "manifest.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        manifest.update(fields)
        manifest["status"] = "ready"
        manifest["format_version"] = ARCHIVE_FORMAT
        if (directory / "archive.db").exists():
            sha = provenance.hash_file(directory / "archive.db")[0]
            # The first one is that of the reading, and stays when a correction writes the database again.
            manifest.setdefault("first_archive_sha256", manifest.get("archive_sha256") or sha)
            manifest["archive_sha256"] = sha
        # Written beside it first: an archive whose manifest is cut off, by a full disk, counts as one never finished.
        partial = path.with_name(path.name + ".new")
        try:
            partial.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
            for attempt in range(5):
                try:
                    os.replace(partial, path)
                    break
                except PermissionError:  # on Windows, while a virus scanner or this app's own list reads either one
                    if attempt == 4:
                        raise
                    time.sleep(0.1 * (attempt + 1))
        finally:
            partial.unlink(missing_ok=True)

    @staticmethod
    def list_all() -> list[dict]:
        items = []
        for d in sorted(archives_root().iterdir(), reverse=True):
            mf = d / "manifest.json"
            if not mf.exists():
                continue
            try:
                manifest = json.loads(mf.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                continue
            if manifest.get("status") != "ready":
                continue
            items.append(manifest)
        return items

    @staticmethod
    def discard_incomplete() -> None:
        provenance.discard_leftovers()
        for d in archives_root().iterdir():
            mf = d / "manifest.json"
            try:
                if not mf.exists() or json.loads(mf.read_text(encoding="utf-8")).get("status") != "ready":
                    shutil.rmtree(d, ignore_errors=True)
            except (OSError, json.JSONDecodeError):
                shutil.rmtree(d, ignore_errors=True)

    def delete(self, once_locked: Callable[[], None] = lambda: None) -> None:
        with search_index.lock(self.dir):  # an index being made would keep its files open
            once_locked()
            self.close()
            # The messages first. While Windows has them open for someone, nothing is deleted, and that is said.
            for attempt in range(5):
                try:
                    remove(self.dir / "archive.db")
                    break
                except PermissionError as e:
                    if attempt == 4:
                        raise NotDeleted("Another program has these messages open, so nothing was deleted. Close it, and delete them again") from e
                    time.sleep(0.1 * (attempt + 1))
            shutil.rmtree(longpath(self.dir), ignore_errors=True)
            if self.dir.exists():
                (self.dir / "manifest.json").unlink(missing_ok=True)  # without it, the rest goes at the next start
                raise NotDeleted("The messages were deleted, but some of their photos or files are open in another program. "
                                 "Close it and start Unbubble again: it deletes the rest then")

    @property
    def con(self) -> sqlite3.Connection:
        """The connection of this thread. Requests from the page arrive on several threads, and they can't
        share one: while one thread reads a row of it, holding Python's lock and waiting for SQLite's,
        another can be in `attachment_type`, holding SQLite's and waiting for Python's, for ever."""
        with self._opening:
            mine = self._connection()
            if mine.con is None:
                con = sqlite3.connect(self.dir / "archive.db", check_same_thread=False)
                try:
                    con.row_factory = sqlite3.Row
                    version = con.execute("PRAGMA user_version").fetchone()[0] or 1  # version 1 wrote none
                    if version > ARCHIVE_FORMAT:
                        raise ArchiveTooNew("This archive was made by a newer version of Unbubble. Update Unbubble to open it.")
                    con.create_function("attachment_type", 4, attachment_type, deterministic=True)
                except BaseException:
                    con.close()  # Windows can't delete or replace a file that stays open
                    raise
                self._version, mine.con = version, con
            return mine.con

    def _connection(self) -> "_Connection":
        # Threads that have ended leave their number, and so their connection, to a new one.
        return self._connections.setdefault(threading.get_ident(), _Connection())

    def open_index(self, progress: Callable[[float], None] = lambda f: None) -> None:
        """Make sure the search can be used. The first time, that reads every message once."""
        con = self.con
        with self._opening:
            if self._connection().searches:
                return
        path = search_index.ensure(self.dir, progress)
        con.execute("ATTACH DATABASE ? AS search", (str(path),))
        with self._opening:
            self._connection().searches = True

    @property
    def format_version(self) -> int:
        """Older archives stay readable: what they never recorded reads as None, meaning unknown."""
        self.con  # noqa: B018 - opening reads the version
        return self._version

    def close(self) -> None:
        with self._opening:
            for c in self._connections.values():
                if c.con is not None:
                    c.con.close()
            self._connections.clear()

    @property
    def manifest(self) -> dict:
        return json.loads((self.dir / "manifest.json").read_text(encoding="utf-8"))

    # ---- queries --------------------------------------------------------------------------

    def summary(self) -> dict:
        meta = {row["key"]: json.loads(row["value"]) for row in self.con.execute("SELECT key, value FROM meta WHERE key <> 'recording'")}
        busiest = [
            dict(r) for r in self.con.execute(
                "SELECT id, title, message_count FROM threads ORDER BY message_count DESC LIMIT 5"
            )
        ]
        per_year = [
            {"year": r[0], "count": r[1]} for r in self.con.execute(
                "SELECT strftime('%Y', ts/1000, 'unixepoch') AS y, COUNT(*) FROM messages"
                f" WHERE ts IS NOT NULL{' AND send_state IS NOT ?' if self.format_version >= 3 else ''} GROUP BY y ORDER BY y",
                ("scheduled",) if self.format_version >= 3 else (),
            )
        ]
        return {**self.manifest, "format_version": self.format_version, "stats": meta, "busiest": busiest, "per_year": per_year}

    def sources(self) -> Optional[list[provenance.SourceFile]]:
        """The files it was made from, with their hashes. None in an archive that never recorded them."""
        return provenance.read_sources(self.con)

    def acquisition(self) -> dict:
        """When, with what and from which phone it was read. It has personal identifiers, so it is
        kept out of `summary`; only the evidence record shows it."""
        return provenance.read_acquisition(self.con)

    def _of_recording(self) -> dict:
        """What only messages from a screen recording have, by message id. See `recording._write_db`."""
        if self._recording is None:
            row = self.con.execute("SELECT value FROM meta WHERE key = 'recording'").fetchone()
            found = json.loads(row[0]) if row else {}
            self._recording = {k: {int(i): v for i, v in found.get(k, {}).items()} for k in ("headings", "corrected")}
            self._recording["by_hand"] = found.get("by_hand")
        return self._recording

    def changed_by_hand(self) -> Optional[dict]:
        """How many of its messages, names and dates a person changed after the reading, by kind."""
        return self._of_recording()["by_hand"]

    def people(self) -> dict[int, dict]:
        return {
            r["id"]: {"id": r["id"], "name": r["name"], "addresses": json.loads(r["addresses"]), "is_contact": bool(r["is_contact"])}
            for r in self.con.execute("SELECT * FROM people")
        }

    def threads(self, text: str = "", *, sort: str = "recent", kind: Optional[str] = None, service: Optional[str] = None,
                person: Optional[int] = None, with_attachments: bool = False) -> list[dict]:
        """The conversations. `text` finds titles, names and addresses, also of people who wrote here
        and have left; `kind` is "group" or "one_to_one"; `person` is somebody in it, now or before."""
        if sort not in SORTS:
            raise ValueError(f"Conversations can be sorted by {', '.join(SORTS)}, not {sort!r}")
        if kind not in (None, "group", "one_to_one"):
            raise ValueError(f"The kind of a conversation is group or one_to_one, not {kind!r}")
        people = self.people()
        q = text.strip().casefold()
        digits = "".join(c for c in q if c.isdigit()) if phone_digits(q) else ""
        words = " ".join(t for t, _, _ in query.tokens(q))

        def named(name: str) -> bool:
            return q in name.casefold() or bool(words) and words in " ".join(t for t, _, _ in query.tokens(name))

        def reached(address: str) -> bool:
            return q in address.casefold() or len(digits) >= 3 and digits in "".join(c for c in address if c.isdigit())

        senders = self._thread_senders() if q or person is not None else {}
        out = []
        for r in self.con.execute("SELECT * FROM threads"):
            members = json.loads(r["participant_ids"])
            everyone = {*members, *senders.get(r["id"], ())}
            services = json.loads(r["services"])
            if q and not named(r["title"]) and not any(
                    named(people[p]["name"]) or any(map(reached, people[p]["addresses"])) for p in everyone if p in people):
                continue
            if (kind and bool(r["is_group"]) != (kind == "group") or person is not None and person not in everyone
                    or service and service.casefold() not in {x.casefold() for x in services}
                    or with_attachments and not r["attachment_count"]):
                continue
            out.append({
                "id": r["id"], "title": r["title"], "is_group": bool(r["is_group"]),
                "services": services, "participants": [people[p] for p in members if p in people],
                "message_count": r["message_count"], "attachment_count": r["attachment_count"],
                "from_me_count": r["from_me_count"], "first_ts": r["first_ts"], "last_ts": r["last_ts"],
                "last_preview": r["last_preview"],
            })
        return sorted(out, key=_ORDER[sort])

    def _thread_senders(self) -> dict[int, set[int]]:
        """Who ever wrote in each conversation."""
        if self._senders is None:
            pairs = ("thread_messages k JOIN messages m ON m.id = k.message_id", "k.thread_id") if self.format_version >= 2 else (
                "messages m", "m.thread_id")
            found: dict[int, set[int]] = {}
            for tid, sender in self.con.execute(f"SELECT DISTINCT {pairs[1]}, m.sender_id FROM {pairs[0]} WHERE m.sender_id IS NOT NULL"):
                found.setdefault(tid, set()).add(sender)
            self._senders = found
        return self._senders

    # ---- counts ---------------------------------------------------------------------------

    def counts(self, thread_id: Optional[int] = None) -> dict:
        """How many messages each person sent, here or in one conversation. The parts add up to `total`:
        you + people + unknown_sender + updates (lines such as "Sam left") + not_sent (yours that are
        scheduled or failed)."""
        if thread_id is None:
            source, params = f"FROM messages m{self._picked} WHERE 1", ()
        else:
            source, params = self._in_thread()[0], (thread_id,)
        waiting = "m.send_state IN ('scheduled', 'failed')" if self.format_version >= 3 else "0"
        people = self.people()
        out: dict = {"total": 0, "attachments": 0, "you": 0, "unknown_sender": 0, "updates": 0, "not_sent": 0, "people": []}
        for r in self.con.execute(
                f"SELECT m.from_me, CASE WHEN m.from_me THEN NULL ELSE m.sender_id END AS sender, m.kind = 'system' AS upd,"
                f" COALESCE({waiting}, 0) AS waits, COUNT(*) AS n, SUM(m.attachment_count) AS files, MIN(m.ts) AS first, MAX(m.ts) AS last"
                f" {source} GROUP BY 1, 2, 3, 4", params):
            out["total"] += r["n"]
            out["attachments"] += r["files"] or 0
            if r["upd"]:
                out["updates"] += r["n"]
            elif r["from_me"]:
                out["not_sent" if r["waits"] else "you"] += r["n"]
            elif r["sender"] not in people:
                out["unknown_sender"] += r["n"]
            else:
                out["people"].append({**people[r["sender"]], "messages": r["n"], "attachments": r["files"] or 0,
                                      "first_ts": r["first"], "last_ts": r["last"]})
        out["people"].sort(key=lambda p: (-p["messages"], p["id"]))
        return out

    def numbers(self) -> list[dict]:
        """Every phone number or address with messages from it, or to it in a conversation with one
        person, and when. A group shows who received a message only by its members, so messages of
        yours in groups aren't counted for anybody. Conversation updates aren't messages."""
        people = self.people()
        found: dict[str, dict] = {}

        def add(address: Optional[str], person: Optional[int], way: str, row: sqlite3.Row) -> None:
            key = address_key(address) if address else f"person {person}"
            e = found.setdefault(key, {
                "address": address, "stored_as": [], "person_id": person, "name": people[person]["name"] if person in people else address,
                "is_contact": person in people and people[person]["is_contact"], "possible_addresses": None,
                "received": 0, "sent": 0, "first_ts": None, "last_ts": None, "services": []})
            if address is None and person in people:  # an archive too old to say which address it was
                known = people[person]["addresses"]
                e["address"], e["possible_addresses"] = (known[0], None) if len(known) == 1 else (None, known)
            if address and address not in e["stored_as"]:
                e["stored_as"].append(address)
            e[way] += row["n"]
            dates = [d for d in (e["first_ts"], e["last_ts"], row["first"], row["last"]) if d is not None]
            e["first_ts"], e["last_ts"] = min(dates, default=None), max(dates, default=None)
            e["services"] = sorted({*e["services"], *([row["service"]] if row["service"] else [])})

        what = "m.service, COUNT(*) AS n, MIN(m.ts) AS first, MAX(m.ts) AS last"
        handle = "m.handle" if self.format_version >= 2 else "NULL"
        for r in self.con.execute(f"SELECT {handle} AS address, m.sender_id AS person, {what} FROM messages m{self._picked}"
                                  " WHERE NOT m.from_me AND m.kind <> 'system' GROUP BY 1, 2, 3 ORDER BY n DESC"):
            if r["address"] or r["person"] in people:
                add(r["address"], r["person"], "received", r)
        if self.format_version >= 3:
            sent = (f"SELECT m.sent_to AS address, NULL AS person, {what} FROM messages m{self._picked} WHERE m.from_me AND m.kind <> 'system'"
                    " AND m.sent_to IS NOT NULL AND COALESCE(m.send_state, '') NOT IN ('scheduled', 'failed') GROUP BY 1, 3 ORDER BY n DESC")
        elif self.format_version == 2:
            sent = (f"SELECT address, NULL AS person, {what} FROM (SELECT mc.message_id AS id, MIN(c.identifier) AS address FROM message_chats mc"
                    " JOIN chats c ON c.id = mc.chat_id JOIN threads t ON t.id = c.thread_id AND NOT t.is_group"
                    " WHERE c.identifier IS NOT NULL GROUP BY 1) to_one JOIN messages m ON m.id = to_one.id"
                    f"{self._picked} WHERE m.from_me AND m.kind <> 'system' GROUP BY 1, 3 ORDER BY n DESC")
        else:
            sent = (f"SELECT NULL AS address, json_extract(t.participant_ids, '$[0]') AS person, {what} FROM messages m{self._picked}"
                    " JOIN threads t ON t.id = m.thread_id AND NOT t.is_group WHERE m.from_me AND m.kind <> 'system' GROUP BY 2, 3 ORDER BY n DESC")
        owner = {address_key(a): p["id"] for p in people.values() for a in p["addresses"]}
        for r in self.con.execute(sent):
            person = r["person"] if r["person"] is not None else owner.get(address_key(r["address"]))
            if r["address"] or person in people:
                add(r["address"], person, "sent", r)
        return sorted(found.values(), key=lambda e: (-(e["last_ts"] or 0), e["address"] or ""))

    def facets(self) -> dict:
        """What there is to filter by, with the number of messages."""
        def tally(sql: str) -> list[dict]:
            return [{"value": v, "messages": n} for v, n in self.con.execute(sql)]
        return {
            "services": tally("SELECT service, COUNT(*) FROM messages WHERE service IS NOT NULL GROUP BY 1 ORDER BY 2 DESC, 1"),
            "lines": tally("SELECT line, COUNT(*) FROM messages WHERE line IS NOT NULL GROUP BY 1 ORDER BY 2 DESC, 1")
            if self.format_version >= 2 else None,
            "attachments": tally("SELECT attachment_type(mime, uti, name, is_sticker), COUNT(DISTINCT message_id) FROM attachments"
                                 " GROUP BY 1 ORDER BY 2 DESC, 1"),
        }

    # ---- messages -------------------------------------------------------------------------

    def select(self, selection: Selection, clock: Clock) -> "SelectedArchive":
        """This archive with only the messages of the selection. It has a connection of its own;
        close it when done."""
        return SelectedArchive(self, selection, clock)

    def _left_out(self, ids: list[int]) -> set[int]:
        """Which of these messages are in the archive but not in the selection."""
        return set()

    def _in_thread(self, whole: bool = False) -> tuple[str, str, str]:
        """(FROM/WHERE for one conversation's messages, its time column, its id column). `whole` is for
        what is true of the conversation itself, whatever is selected."""
        picked = "" if whole else self._picked
        if self.format_version >= 2:
            # CROSS JOIN: read in the order of the conversation, however few messages are selected.
            return (f"FROM thread_messages k CROSS JOIN messages m ON m.id = k.message_id{picked} WHERE k.thread_id = ?",
                    "k.ts", "k.message_id")
        return f"FROM messages m{picked} WHERE m.thread_id = ?", "COALESCE(m.ts,0)", "m.id"

    def sender_addresses(self, thread_id: int) -> dict[int, list[str]]:
        """The addresses each person used in this conversation (empty if the archive is too old to know)."""
        if self.format_version < 2:
            return {}
        source, _, _ = self._in_thread(whole=True)
        out: dict[int, list[str]] = {}
        for sender, handle in self.con.execute(
            f"SELECT DISTINCT m.sender_id, m.handle {source} AND m.handle IS NOT NULL ORDER BY 1, 2", (thread_id,)
        ):
            out.setdefault(sender, []).append(handle)
        return out

    def merges_addresses(self, thread_id: int) -> bool:
        """Whether this conversation with one person joins chats with several of their addresses, so
        that each message has to say which one it was."""
        if self.format_version < 2:
            return False
        rows = self.con.execute(
            "SELECT DISTINCT c.identifier FROM chats c JOIN threads t ON t.id = c.thread_id WHERE t.id = ? AND NOT t.is_group"
            " AND EXISTS (SELECT 1 FROM message_chats mc WHERE mc.chat_id = c.id)", (thread_id,))
        return len({address_key(r[0]) for r in rows if r[0]}) > 1

    def speaker_labels(self, thread_id: int) -> dict[int, str]:
        """What to call each person in this conversation: their name, with an address when somebody
        else here has the same name."""
        if thread_id not in self._labels:
            source, _, _ = self._in_thread(whole=True)
            row = self.con.execute("SELECT participant_ids FROM threads WHERE id = ?", (thread_id,)).fetchone()
            here = set(json.loads(row[0])) if row else set()
            here |= {r[0] for r in self.con.execute(f"SELECT DISTINCT m.sender_id {source}", (thread_id,))}
            here |= {r[0] for r in self.con.execute(
                "SELECT DISTINCT x.sender_id FROM reactions x JOIN messages m ON m.guid = x.message_guid"
                f" WHERE m.id IN (SELECT m.id {source})", (thread_id,))}
            people = {i: p for i, p in self.people().items() if i in here}
            names = Counter(unicodedata.normalize("NFC", p["name"]).casefold() for p in people.values())
            self._labels[thread_id] = {
                i: f"{p['name']} ({p['addresses'][0]})"
                if names[unicodedata.normalize("NFC", p["name"]).casefold()] > 1 and p["addresses"] else p["name"]
                for i, p in people.items()}
        return self._labels[thread_id]

    def thread_attachments(self, thread_id: int) -> list[sqlite3.Row]:
        source, ts, mid = self._in_thread()
        return self.con.execute(
            "SELECT a.*, m.guid AS message_guid, m.ts AS message_ts, m.from_me AS message_from_me, m.sender_id AS message_sender_id"
            f" {source.replace(' WHERE', ' JOIN attachments a ON a.message_id = m.id WHERE')}"
            f" ORDER BY {ts}, {mid}, a.id", (thread_id,)
        ).fetchall()

    def _hydrate(self, rows: list[sqlite3.Row], people: dict[int, dict], thread_id: Optional[int] = None) -> list[dict]:
        if not rows:
            return []
        v2, v3 = self.format_version >= 2, self.format_version >= 3
        labels = self.speaker_labels(thread_id) if thread_id is not None else {}
        recording = self._of_recording()
        ids = [r["id"] for r in rows]
        guids = [r["guid"] for r in rows]
        marks = ",".join("?" * len(ids))

        def loads(value: Optional[str]) -> Any:
            return json.loads(value) if value else None

        def name_of(row: sqlite3.Row, fallback: str) -> str:
            return "You" if row["from_me"] else people.get(row["sender_id"], {}).get("name", fallback)

        def label_of(row: sqlite3.Row, fallback: str) -> str:
            return "You" if row["from_me"] else labels.get(row["sender_id"]) or name_of(row, fallback)

        atts: dict[int, list[dict]] = {}
        for a in self.con.execute(f"SELECT * FROM attachments WHERE message_id IN ({marks}) ORDER BY id", ids):
            atts.setdefault(a["message_id"], []).append({
                "id": a["id"], "name": a["name"], "mime": a["mime"], "uti": a["uti"], "bytes": a["bytes"],
                "guid": a["guid"], "missing": bool(a["missing"]),
                "missing_reason": a["missing_reason"] if v2 else None, "is_sticker": bool(a["is_sticker"]),
            })
        reacts: dict[str, list[dict]] = {}
        for x in self.con.execute(f"SELECT * FROM reactions WHERE message_guid IN ({marks}) ORDER BY ts, id", guids):
            reacts.setdefault(x["message_guid"], []).append({
                "kind": x["kind"], "emoji": x["emoji"], "part": x["part"], "from_me": bool(x["from_me"]),
                "sender": name_of(x, "Someone"), "sender_label": label_of(x, "Someone"), "sender_id": x["sender_id"],
                "handle": x["handle"] if v2 else None, "ts": x["ts"],
            })
        parents: dict[str, sqlite3.Row] = {}
        unclear: set[str] = set()  # GUIDs that several messages have: a reply to one doesn't say which it answers
        reply_guids = list({r["reply_to_guid"] for r in rows if r["reply_to_guid"]})
        if reply_guids:
            for p in self.con.execute(
                f"SELECT * FROM messages WHERE guid IN ({','.join('?' * len(reply_guids))})", reply_guids
            ):
                if p["guid"] in parents:
                    unclear.add(p["guid"])
                parents[p["guid"]] = p
        parents = {g: p for g, p in parents.items() if g not in unclear}
        # What the selection leaves out isn't quoted either; the reply says that it was left out.
        not_quoted = self._left_out([p["id"] for p in parents.values()])
        left_out = {g for g, p in parents.items() if p["id"] in not_quoted}
        parents = {g: p for g, p in parents.items() if g not in left_out}
        parent_files: dict[int, list[sqlite3.Row]] = {}
        for a in self.con.execute(
            f"SELECT message_id, guid, name FROM attachments WHERE message_id IN ({','.join('?' * len(parents))}) ORDER BY id",
            [p["id"] for p in parents.values()],
        ):
            parent_files.setdefault(a["message_id"], []).append(a)
        chats: dict[int, list[str]] = {}
        sent_to: dict[int, list[str]] = {}  # by the chats of this conversation, when it is with one person
        threads: dict[int, list[int]] = {}
        if v2:
            for mid, guid, identifier, here in self.con.execute(
                "SELECT mc.message_id, c.guid, c.identifier, c.thread_id = ? AND NOT t.is_group FROM message_chats mc"
                " JOIN chats c ON c.id = mc.chat_id LEFT JOIN threads t ON t.id = c.thread_id"
                f" WHERE mc.message_id IN ({marks}) ORDER BY c.id", [thread_id, *ids]
            ):
                chats.setdefault(mid, []).append(guid)
                if here and identifier and identifier not in sent_to.setdefault(mid, []):
                    sent_to[mid].append(identifier)
            for mid, tid in self.con.execute(
                f"SELECT message_id, thread_id FROM thread_messages WHERE message_id IN ({marks}) ORDER BY thread_id", ids
            ):
                threads.setdefault(mid, []).append(tid)

        def quoted(guid: str, part: Optional[int]) -> Optional[dict]:
            p = parents.get(guid)
            if p is None:
                return None
            files = parent_files.get(p["id"], [])
            text, state = p["text"], None
            if not text:
                text = "Attachment" if files else f"[{p['app']}]" if p["app"] else ""
            parts = {x["part"]: x for x in (loads(p["parts"]) if v2 else None) or []}
            answered = parts.get(part)
            if p["kind"] == "unsent" if v2 else p["is_unsent"] and not p["text"]:  # version 1: see below
                state = "message_unsent"
            elif part is not None and (parts or part != 0 or "\ufffc" in (p["raw_text"] or "").strip("\ufffc")):
                # Only a part was answered. Quoting the rest of the message would put words in the
                # answer that it wasn't about.
                if answered and answered["state"] == "unsent":
                    state = "unsent"
                elif answered and answered.get("attachment_guid"):
                    name = next((f["name"] for f in files if f["guid"] == answered["attachment_guid"]), None)
                    text = f"Attachment: {name}" if name else "Attachment"
                elif answered and (answered["text"] or "").strip():
                    text = answered["text"].strip()
                else:
                    state = "unavailable"
            if state:
                text = describe.REPLY_PARTS[state][0]
            return {"id": p["id"], "guid": guid, "text": text, "sender": name_of(p, "Someone"), "sender_label": label_of(p, "Someone"),
                    "part_state": state}

        found = self.con.execute("SELECT is_group FROM threads WHERE id = ?", (thread_id,)).fetchone()
        in_group = bool(found and found[0])
        out = []
        for r in rows:
            kind, unsend = r["kind"], loads(r["unsend"]) if v2 else None
            if not v2 and r["is_unsent"]:
                # Version 1 called a message unsent even when some of its text survived.
                state = "part" if r["text"] else "all"
                kind = "message" if r["text"] else "unsent"
                unsend = {"state": state, "ts": None, "parts": None, "failed_parts": None}
            reply_guid, reply_part = r["reply_to_guid"], r["reply_to_part"] if v2 else None
            unsent_edit = (unsend or {}).get("state") in ("all", "part")
            m = {
                "id": r["id"], "guid": r["guid"], "ts": r["ts"], "from_me": bool(r["from_me"]),
                "sender": name_of(r, "Unknown"), "sender_label": label_of(r, "Unknown"), "sender_id": r["sender_id"],
                "handle": r["handle"] if v2 else None, "handle_service": r["handle_service"] if v2 else None,
                "account": r["account"] if v2 else None, "line": r["line"] if v2 else None,
                "text": r["text"], "raw_text": (r["raw_text"] if r["raw_text"] is not None else r["text"]) if v2 else None,
                "subject": r["subject"], "service": r["service"],
                "kind": kind, "system_text": r["system_text"], "event": r["event"] if v2 else None,
                "related_guid": r["related_guid"] if v2 else None, "effect": r["effect"], "app": r["app"],
                "reply_to": quoted(reply_guid, reply_part) if reply_guid else None,
                "reply_to_guid": reply_guid, "reply_to_part": reply_part, "reply_to_left_out": reply_guid in left_out,
                "reply_to_unclear": reply_guid in unclear,
                "edits": loads(r["edits"]),
                # Messages also sets the edit date when a message, or part of it, is unsent.
                "edited": bool(r["edits"] or (v3 and r["edited_ts"] and not unsent_edit)),
                "edited_ts": r["edited_ts"] if v3 else None, "edit_record": r["edit_record"] if v3 else None,
                "sent_to": ", ".join(sent_to.get(r["id"], [])) or (r["sent_to"] if v3 and not in_group else None)
                if r["from_me"] and kind != "system" else None,
                "send_state": r["send_state"] if v3 else None, "send": loads(r["send"]) if v3 else None,
                "item": loads(r["item"]) if v3 else None,
                "lost_attachments": r["lost_attachments"] or 0 if v3 else 0,
                "hidden_attachments": loads(r["hidden_attachments"]) if v3 else None,
                "is_unsent": kind == "unsent", "unsend": unsend,
                "parts": loads(r["parts"]) if v2 else None, "notice": r["notice"] if v2 else None,
                "is_audio": bool(r["is_audio"]), "read_ts": r["read_ts"], "delivered_ts": r["delivered_ts"],
                "attachments": atts.get(r["id"], []), "reactions": reacts.get(r["guid"], []),
                "chat_guids": chats.get(r["id"], []) if v2 else None,
                "also_in_threads": [t for t in threads.get(r["id"], []) if t != thread_id] if v2 else None,
            }
            if r["id"] in recording["headings"]:
                m["time_heading"] = recording["headings"][r["id"]]
            if r["id"] in recording["corrected"]:
                m["corrected"] = {"read_as": recording["corrected"][r["id"]]}
            m["notes"] = describe.message_notes(m)
            out.append(m)
        return out

    def _page(self, thread_id: int, compare: str, cursor: tuple[int, int], newest_first: bool, limit: int) -> list[sqlite3.Row]:
        source, ts, mid = self._in_thread()
        order = " DESC" if newest_first else ""
        return self.con.execute(
            f"SELECT m.* {source} AND ({ts}, {mid}) {compare} (?, ?) ORDER BY {ts}{order}, {mid}{order} LIMIT ?",
            (thread_id, *cursor, limit),
        ).fetchall()

    def messages(self, thread_id: int, before: Optional[tuple[int, int]] = None, limit: int = 200) -> dict:
        """Newest-first pages; `before` is the (ts, id) cursor of the oldest message already loaded."""
        limit = max(1, min(int(limit), 1000))
        rows = self._page(thread_id, "<", before or (2**62, 2**62), True, limit + 1)
        has_more = len(rows) > limit
        rows = list(reversed(rows[:limit]))
        msgs = self._hydrate(rows, self.people(), thread_id)
        cursor = [rows[0]["ts"] or 0, rows[0]["id"]] if rows and has_more else None
        return {"messages": msgs, "next_before": cursor}

    def iter_thread(self, thread_id: int, chunk: int = 2000) -> Iterator[dict]:
        people = self.people()
        last = (-(2**62), -1)
        while True:
            rows = self._page(thread_id, ">", last, False, chunk)
            if not rows:
                return
            yield from self._hydrate(rows, people, thread_id)
            last = (rows[-1]["ts"] or 0, rows[-1]["id"])

    def search(self, text: str, thread_id: Optional[int] = None, limit: int = 100) -> list[dict]:
        """The newest messages with all of these words or beginnings of words. `find` is the full search."""
        tree = query.every_word(text)
        if tree is None:
            return []
        selection = Selection(threads=(thread_id,) if thread_id else None)
        return self._find(resolve(self, selection, Clock("UTC"), tree), "newest", max(1, min(limit, 500)), None)["hits"]

    def find(self, selection: Selection, clock: Clock, *, sort: str = "newest", limit: int = 100,
             after: Optional[tuple[int, int]] = None) -> dict:
        """A page of the messages a selection holds, with the number of all of them. `after` is the
        `next` of the page before: pages never repeat or skip a message. Exporting the same selection
        saves exactly these messages."""
        if sort not in ("newest", "oldest"):
            raise ValueError(f"Results can be sorted by newest or oldest, not {sort!r}")
        if not 1 <= limit <= 500:
            raise ValueError("A page has 1 to 500 results")
        return self._find(resolve(self, selection, clock), sort, limit, after)

    def _find(self, r: Resolved, sort: str, limit: int, after: Optional[tuple[int, int]]) -> dict:
        v2 = self.format_version >= 2
        total = self.con.execute(f"SELECT COUNT(*) FROM messages m{self._picked} WHERE {r.condition}", r.params).fetchone()[0]
        compare, order = ("<", " DESC") if sort == "newest" else (">", "")
        turn = f" AND (COALESCE(m.ts, 0), m.id) {compare} (?, ?)" if after else ""
        rows = self.con.execute(
            f"SELECT m.* FROM messages m{self._picked} WHERE {r.condition}{turn} ORDER BY COALESCE(m.ts, 0){order}, m.id{order} LIMIT ?",
            [*r.params, *(after or ()), limit + 1]).fetchall()
        more, rows = len(rows) > limit, rows[:limit]
        ids = json.dumps([m["id"] for m in rows])
        files: dict[int, list[str]] = {}
        for mid, name in self.con.execute("SELECT message_id, name FROM attachments WHERE message_id IN"
                                          " (SELECT value FROM json_each(?)) ORDER BY id", (ids,)):
            files.setdefault(mid, []).append(name)
        homes: dict[int, list[int]] = {}
        if v2:
            for mid, tid in self.con.execute("SELECT message_id, thread_id FROM thread_messages WHERE message_id IN"
                                             " (SELECT value FROM json_each(?)) ORDER BY thread_id", (ids,)):
                homes.setdefault(mid, []).append(tid)
        people, titles = self.people(), dict(self.con.execute("SELECT id, title FROM threads").fetchall())
        hits = []
        for m in rows:
            here = homes.get(m["id"]) or [m["thread_id"]]
            wanted = [t for t in here if self._only_threads is None or t in self._only_threads] or here
            thread = next((t for t in wanted if t in (r.selection.threads or wanted)), wanted[0])
            marked = []
            for name, values in search_index.searchable(m["text"], m["subject"], m["system_text"], m["edits"], files.get(m["id"]),
                                                        m["parts"] if v2 else None, m["kind"]).items():
                for value in values:
                    marks = query.spans(value, r.tree) if r.tree and name in r.selection.search_in else []
                    if marks or not r.tree:
                        marked.append((name, value, marks))
            hits.append({
                "id": m["id"], "thread_id": thread, "thread_title": titles.get(thread), "ts": m["ts"], "from_me": bool(m["from_me"]),
                "sender_id": m["sender_id"], "kind": m["kind"],
                "sender": "You" if m["from_me"] else people.get(m["sender_id"], {}).get("name", "Unknown"),
                "snippet": query.snippet(*marked[0][1:]) if marked else "",
                # Where the words are. "earlier" is a wording the message had before it was edited.
                "found_in": list(dict.fromkeys(f for f, _, _ in marked)) if r.tree else [],
                "attachments": len(files.get(m["id"], ())),
            })
        last = rows[-1] if rows else None
        return {"total": total, "hits": hits, "next": [last["ts"] or 0, last["id"]] if more else None,
                "understood_as": str(r.tree) if r.tree else None}

    def locate(self, thread_id: int, message_id: int, context: int = 60) -> dict:
        """A page of messages centred on one message (for jumping to a search hit)."""
        anchor = self.con.execute(f"SELECT m.ts, m.id FROM messages m{self._picked} WHERE m.id = ?", (message_id,)).fetchone()
        if not anchor:
            return {"messages": [], "next_before": None}
        at = (anchor["ts"] or 0, anchor["id"])
        older = self._page(thread_id, "<=", at, True, context + 1)
        newer = self._page(thread_id, ">", at, False, context)
        has_more = len(older) > context
        older = list(reversed(older[:context]))
        rows = older + list(newer)
        cursor = [older[0]["ts"] or 0, older[0]["id"]] if older and has_more else None
        return {"messages": self._hydrate(rows, self.people(), thread_id), "next_before": cursor, "anchor": message_id,
                "has_newer": len(newer) == context}

    def attachment_path(self, attachment_id: int) -> Optional[tuple[Path, Optional[str], str]]:
        row = self.con.execute("SELECT src_path, mime, name FROM attachments WHERE id = ?", (attachment_id,)).fetchone()
        path = stored_file(row["src_path"]) if row else None
        return (path, row["mime"], row["name"]) if path else None


class SelectedArchive(Archive):
    """An archive in which only the selected messages exist, for exporters. Conversations have the
    counts and dates of what is selected, and `left_out`: how many of their messages aren't. Once
    closed it can't be used again: its queries then fail instead of finding everything."""

    def __init__(self, whole: Archive, selection: Selection, clock: Clock) -> None:
        super().__init__(whole.id)
        self.selection, self._only_threads = selection, selection.threads
        try:
            self.resolved = resolve(self, selection, clock)
            if not selection.everything:
                con = self.con
                con.execute("PRAGMA temp_store = MEMORY")
                con.execute("CREATE TEMP TABLE selected (id INTEGER PRIMARY KEY)")
                con.execute(f"INSERT INTO selected SELECT m.id FROM messages m WHERE {self.resolved.condition}", self.resolved.params)
                con.commit()
                self._picked = " CROSS JOIN temp.selected s ON s.id = m.id"
            self.totals = self._totals()
        except BaseException:
            self.close()
            raise

    def _count(self, sql: str) -> int:
        return self.con.execute(sql).fetchone()[0]

    def _totals(self) -> dict:
        """`messages` are in the selection and `left_out` aren't, each counted once however many
        conversations it is in. `unjudged` says how many of those left out a part of the selection
        couldn't judge, because Messages didn't store what it goes by: see `Resolved.unjudged`."""
        out: dict = {"messages": self._count(f"SELECT COUNT(*) FROM messages m{self._picked}"), "left_out": 0, "unjudged": {}}
        if self._picked:
            out["left_out"] = self._count("SELECT COUNT(*) FROM messages m WHERE m.id NOT IN (SELECT id FROM temp.selected)")
            if out["left_out"]:
                out["unjudged"] = self.resolved.unjudged(
                    lambda where, params: self.con.execute(f"SELECT COUNT(*) FROM messages m WHERE {where}", params).fetchone()[0])
        return out

    def messages_in(self, thread_ids: Iterable[int]) -> int:
        """How many selected messages these conversations have, each counted once."""
        source = "SELECT DISTINCT message_id AS id, thread_id FROM thread_messages" if self.format_version >= 2 else "SELECT id, thread_id FROM messages"
        picked = " AND id IN (SELECT id FROM temp.selected)" if self._picked else ""
        return self.con.execute(f"SELECT COUNT(DISTINCT id) FROM ({source}) WHERE thread_id IN (SELECT value FROM json_each(?)){picked}",
                                (json.dumps(list(thread_ids)),)).fetchone()[0]

    def left_out_of(self, thread_ids: list[int]) -> int:
        """How many messages of these conversations aren't selected, each counted once."""
        if not self._picked:
            return 0
        source = "SELECT DISTINCT message_id AS id, thread_id FROM thread_messages" if self.format_version >= 2 else "SELECT id, thread_id FROM messages"
        return self.con.execute(
            f"SELECT COUNT(DISTINCT id) FROM ({source}) WHERE thread_id IN (SELECT value FROM json_each(?))"
            " AND id NOT IN (SELECT id FROM temp.selected)", (json.dumps(thread_ids),)).fetchone()[0]

    def _left_out(self, ids: list[int]) -> set[int]:
        if not self._picked or not ids:
            return set()
        here = {r[0] for r in self.con.execute("SELECT id FROM temp.selected WHERE id IN (SELECT value FROM json_each(?))", (json.dumps(ids),))}
        return set(ids) - here

    def threads(self, text: str = "", *, sort: str = "recent", with_attachments: bool = False, **kwargs: Any) -> list[dict]:
        found = super().threads(text, sort=sort, with_attachments=with_attachments, **kwargs)
        if not self._picked:
            return [{**t, "left_out": 0} for t in found]
        only = set(self.selection.threads) if self.selection.threads is not None else None
        out = []
        for t in found:
            if only is None or t["id"] in only:
                now = self._selected_counts(t["id"])
                if now["message_count"] and (now["attachment_count"] or not with_attachments):
                    out.append({**t, **now, "left_out": t["message_count"] - now["message_count"]})
        return sorted(out, key=_ORDER[sort])  # by the figures of what is selected, which are the ones shown

    def _selected_counts(self, thread_id: int) -> dict:
        """The same figures that importing stores for a whole conversation."""
        source, ts, mid = self._in_thread()
        v3 = self.format_version >= 3
        waits = "COALESCE(m.send_state, '') = 'scheduled'" if v3 else "0"  # its date is in the future
        unsent = "COALESCE(m.send_state, '') IN ('scheduled', 'failed')" if v3 else "0"
        n, files, mine, first, last = self.con.execute(
            f"SELECT COUNT(*), COALESCE(SUM(m.attachment_count), 0), COALESCE(SUM(m.from_me AND NOT {unsent}), 0),"
            f" MIN(CASE WHEN NOT {waits} THEN m.ts END), MAX(CASE WHEN NOT {waits} THEN m.ts END) {source}", (thread_id,)).fetchone()
        shown = self.con.execute(
            f"SELECT m.text, m.attachment_count AS files, m.app {source} AND m.kind = 'message' AND m.ts IS NOT NULL AND NOT {waits}"
            f" AND (m.text <> '' OR m.attachment_count OR m.app IS NOT NULL) ORDER BY {ts} DESC, {mid} DESC LIMIT 1", (thread_id,)).fetchone()
        preview = shown and (shown["text"] or (f"{shown['files']} attachment{'s' if shown['files'] != 1 else ''}" if shown["files"] else shown["app"]))
        return {"message_count": n, "attachment_count": files, "from_me_count": mine, "first_ts": first, "last_ts": last, "last_preview": preview}
