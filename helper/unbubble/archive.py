"""Read side of a captured archive: summaries, thread lists, paged messages and search."""

from __future__ import annotations

import json
import shutil
import sqlite3
import time
import unicodedata
import uuid
from collections import Counter
from pathlib import Path
from typing import Any, Iterator, Optional

from . import describe
from .normalize import ARCHIVE_FORMAT
from .util import address_key, data_dir
from .windows_support import stored_file


class ArchiveTooNew(ValueError):
    """Written by a later Unbubble; reading it with this one could misstate what it holds."""


def archives_root() -> Path:
    root = data_dir() / "archives"
    root.mkdir(parents=True, exist_ok=True)
    return root


class Archive:
    def __init__(self, archive_id: str) -> None:
        if not archive_id or "/" in archive_id or "\\" in archive_id or ".." in archive_id:
            raise ValueError("Invalid archive id")
        self.id = archive_id
        self.dir = archives_root() / archive_id
        if not (self.dir / "manifest.json").exists():
            raise FileNotFoundError(f"No archive {archive_id}")
        self._con: Optional[sqlite3.Connection] = None
        self._version = 0
        self._labels: dict[int, dict[int, str]] = {}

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
        path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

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
        for d in archives_root().iterdir():
            mf = d / "manifest.json"
            try:
                if not mf.exists() or json.loads(mf.read_text(encoding="utf-8")).get("status") != "ready":
                    shutil.rmtree(d, ignore_errors=True)
            except (OSError, json.JSONDecodeError):
                shutil.rmtree(d, ignore_errors=True)

    def delete(self) -> None:
        self.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    @property
    def con(self) -> sqlite3.Connection:
        if self._con is None:
            con = sqlite3.connect(self.dir / "archive.db", check_same_thread=False)
            con.row_factory = sqlite3.Row
            version = con.execute("PRAGMA user_version").fetchone()[0] or 1  # version 1 wrote none
            if version > ARCHIVE_FORMAT:
                con.close()
                raise ArchiveTooNew("This archive was made by a newer version of Unbubble. Update Unbubble to open it.")
            self._version, self._con = version, con
        return self._con

    @property
    def format_version(self) -> int:
        """Older archives stay readable: what they never recorded reads as None, meaning unknown."""
        self.con  # noqa: B018 - opening reads the version
        return self._version

    def close(self) -> None:
        if self._con is not None:
            self._con.close()
            self._con = None

    @property
    def manifest(self) -> dict:
        return json.loads((self.dir / "manifest.json").read_text(encoding="utf-8"))

    # ---- queries --------------------------------------------------------------------------

    def summary(self) -> dict:
        meta = {row["key"]: json.loads(row["value"]) for row in self.con.execute("SELECT key, value FROM meta")}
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

    def people(self) -> dict[int, dict]:
        return {
            r["id"]: {"id": r["id"], "name": r["name"], "addresses": json.loads(r["addresses"]), "is_contact": bool(r["is_contact"])}
            for r in self.con.execute("SELECT * FROM people")
        }

    def threads(self, query: str = "") -> list[dict]:
        people = self.people()
        rows = self.con.execute("SELECT * FROM threads ORDER BY last_ts DESC").fetchall()
        q = query.strip().lower()
        out = []
        for r in rows:
            participants = [people[p] for p in json.loads(r["participant_ids"]) if p in people]
            if q and q not in r["title"].lower() and not any(
                q in a.lower() for p in participants for a in p["addresses"]
            ):
                continue
            out.append({
                "id": r["id"], "title": r["title"], "is_group": bool(r["is_group"]),
                "services": json.loads(r["services"]), "participants": participants,
                "message_count": r["message_count"], "attachment_count": r["attachment_count"],
                "from_me_count": r["from_me_count"], "first_ts": r["first_ts"], "last_ts": r["last_ts"],
                "last_preview": r["last_preview"],
            })
        return out

    def _in_thread(self) -> tuple[str, str, str]:
        """(FROM/WHERE for one conversation's messages, its time column, its id column)."""
        if self.format_version >= 2:
            return ("FROM thread_messages k JOIN messages m ON m.id = k.message_id WHERE k.thread_id = ?",
                    "k.ts", "k.message_id")
        return "FROM messages m WHERE m.thread_id = ?", "COALESCE(m.ts,0)", "m.id"

    def sender_addresses(self, thread_id: int) -> dict[int, list[str]]:
        """The addresses each person used in this conversation (empty if the archive is too old to know)."""
        if self.format_version < 2:
            return {}
        source, _, _ = self._in_thread()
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
            source, _, _ = self._in_thread()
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
            f"SELECT a.*, m.guid AS message_guid {source.replace(' WHERE', ' JOIN attachments a ON a.message_id = m.id WHERE')}"
            f" ORDER BY {ts}, {mid}, a.id", (thread_id,)
        ).fetchall()

    def _hydrate(self, rows: list[sqlite3.Row], people: dict[int, dict], thread_id: Optional[int] = None) -> list[dict]:
        if not rows:
            return []
        v2, v3 = self.format_version >= 2, self.format_version >= 3
        labels = self.speaker_labels(thread_id) if thread_id is not None else {}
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
                "sender": name_of(x, "Someone"), "sender_label": label_of(x, "Someone"), "handle": x["handle"] if v2 else None, "ts": x["ts"],
            })
        parents: dict[str, sqlite3.Row] = {}
        reply_guids = list({r["reply_to_guid"] for r in rows if r["reply_to_guid"]})
        if reply_guids:
            for p in self.con.execute(
                f"SELECT * FROM messages WHERE guid IN ({','.join('?' * len(reply_guids))})", reply_guids
            ):
                parents[p["guid"]] = p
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
            if p["kind"] == "unsent":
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
            return {"guid": guid, "text": text, "sender": name_of(p, "Someone"), "sender_label": label_of(p, "Someone"),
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
                "reply_to_guid": reply_guid, "reply_to_part": reply_part,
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

    def search(self, query: str, thread_id: Optional[int] = None, limit: int = 100) -> list[dict]:
        q = query.strip()
        if not q:
            return []
        fts = " ".join('"' + tok.replace('"', '""') + '"*' for tok in q.split())
        params: list[Any] = [fts]
        sql = (
            "SELECT m.id, m.thread_id, m.ts, m.from_me, m.sender_id, t.title,"
            " snippet(messages_fts, 0, '\u0002', '\u0003', '…', 14) AS snip"
            " FROM messages_fts JOIN messages m ON m.id = messages_fts.rowid JOIN threads t ON t.id = m.thread_id"
            " WHERE messages_fts MATCH ?"
        )
        if thread_id:
            sql += (" AND m.id IN (SELECT message_id FROM thread_messages WHERE thread_id = ?)" if self.format_version >= 2
                    else " AND m.thread_id = ?")
            params.append(thread_id)
        sql += " ORDER BY m.ts DESC LIMIT ?"
        params.append(max(1, min(limit, 500)))
        people = self.people()
        return [
            {"id": r["id"], "thread_id": r["thread_id"], "thread_title": r["title"], "ts": r["ts"],
             "sender": "You" if r["from_me"] else people.get(r["sender_id"], {}).get("name", "Unknown"),
             "snippet": r["snip"]}
            for r in self.con.execute(sql, params)
        ]

    def locate(self, thread_id: int, message_id: int, context: int = 60) -> dict:
        """A page of messages centred on one message (for jumping to a search hit)."""
        anchor = self.con.execute("SELECT ts, id FROM messages WHERE id = ?", (message_id,)).fetchone()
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
