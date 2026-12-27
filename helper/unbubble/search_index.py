"""The search index of an archive: a separate file next to `archive.db`, made from it and disposable.

It is kept apart so that opening an archive, however old, never changes a byte of what was captured.
Its name carries the archive's build and the version of the index, so an index that doesn't fit is
simply not found, and a new one is made. It holds the words of the messages, so it stays in the
archive's own folder and is deleted with it.
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import threading
import time
import uuid
from collections import defaultdict
from pathlib import Path
from typing import Callable, Optional

from .describe import earlier_versions
from .query import TOKENS_VERSION, tokens

INDEX_VERSION = 2  # raise it when the columns below change, or what goes into them
# Where words can be found, in the order in which a result quotes them.
FIELDS = ("text", "subject", "event", "earlier", "files")
_GAP = "\u00b6"  # stands between two wordings or file names. No query has it, so no phrase reaches across.

_locks: dict[str, threading.Lock] = defaultdict(threading.Lock)


def lock(archive_dir: Path) -> threading.Lock:
    return _locks[str(archive_dir)]


def searchable(text: Optional[str], subject: Optional[str], event: Optional[str], edits: Optional[str],
               files: Optional[list[str]], parts: Optional[str] = None, kind: str = "message") -> dict[str, list[str]]:
    """What can be found in a message, by field. Earlier wordings are the ones that an export calls so."""
    # Version 1 called a message unsent even when some of its text survived.
    m = {"kind": "message" if text else kind, "text": text, "parts": json.loads(parts) if parts else None, "edits": json.loads(edits) if edits else None}
    earlier = [v["text"] for _, versions in earlier_versions(m) for v in versions if v["text"]]
    return {"text": [text] if text else [], "subject": [subject] if subject else [], "event": [event] if event else [],
            "earlier": list(dict.fromkeys(earlier)), "files": [f for f in files or [] if f]}


def _cell(values: list[str]) -> str:
    return f" {_GAP} ".join(" ".join(t for t, _, _ in tokens(v)) for v in values)


def path_for(archive_dir: Path, build: str) -> Path:
    return archive_dir / f"search-{build}-{INDEX_VERSION}.{TOKENS_VERSION}.db"


def build_of(con: sqlite3.Connection) -> str:
    """Which writing of the archive this is. Archives from before this was noted are never rewritten."""
    row = con.execute("SELECT value FROM meta WHERE key = 'build'").fetchone()
    return json.loads(row[0]) if row else "original"


def new_build() -> str:
    return uuid.uuid4().hex[:12]


def ensure(archive_dir: Path, progress: Callable[[float], None] = lambda f: None) -> Path:
    """The index of the archive in this folder, made now if there is none that fits."""
    with lock(archive_dir):
        source = sqlite3.connect(f"{(archive_dir / 'archive.db').absolute().as_uri()}?mode=ro", uri=True)
        try:
            path = path_for(archive_dir, build_of(source))
            if path.exists():
                return path
            _sweep(archive_dir, path)
            partial = archive_dir / f"{path.name}.{uuid.uuid4().hex[:8]}.part"
            try:
                _write(source, partial, progress)
                try:
                    os.replace(partial, path)  # only a finished index ever has this name
                except OSError:
                    if not path.exists():  # else another copy of Unbubble just made the same one
                        raise
            finally:
                partial.unlink(missing_ok=True)
            return path
        finally:
            source.close()


def _sweep(archive_dir: Path, keep: Path) -> None:
    for old in archive_dir.glob("search-*"):
        try:
            if old != keep and (old.suffix == ".db" or time.time() - old.stat().st_mtime > 86_400):
                old.unlink()
        except OSError:
            logging.debug("An old search index is still in use: %s", old.name)


def _write(source: sqlite3.Connection, path: Path, progress: Callable[[float], None]) -> None:
    files: dict[int, list[str]] = {}
    for mid, name in source.execute("SELECT message_id, name FROM attachments ORDER BY id"):
        files.setdefault(mid, []).append(name)
    total = source.execute("SELECT COUNT(*) FROM messages").fetchone()[0] or 1
    out = sqlite3.connect(path)
    try:
        # The file is made in one go and thrown away if that fails, so it needs no journal.
        out.executescript("PRAGMA journal_mode = OFF; PRAGMA synchronous = OFF;")
        out.execute(f"CREATE VIRTUAL TABLE message_search USING fts5({', '.join(FIELDS)}, content='', columnsize=0,"
                    " tokenize='ascii', prefix='2 3')")

        # Archives of version 1 didn't record the parts.
        parts_column = "parts" if any(c[1] == "parts" for c in source.execute("PRAGMA table_info(messages)")) else "NULL"

        def rows():
            for n, (mid, text, subject, event, edits, parts, kind) in enumerate(source.execute(
                    f"SELECT id, text, subject, system_text, edits, {parts_column}, kind FROM messages ORDER BY id")):
                if n % 20_000 == 0:
                    progress(n / total)
                found = searchable(text, subject, event, edits, files.get(mid), parts, kind)
                if any(found.values()):
                    yield (mid, *(_cell(found[f]) for f in FIELDS))

        out.executemany(f"INSERT INTO message_search (rowid, {', '.join(FIELDS)}) VALUES (?{',?' * len(FIELDS)})", rows())
        out.execute("INSERT INTO message_search (message_search) VALUES ('optimize')")
        out.commit()
    finally:
        out.close()
