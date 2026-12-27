"""Where an archive came from: the hash of every source file that was read, the phone, the computer
and the times. Stored in the archive (tables `sources` and `acquisition`) when the messages are read,
and written out only by the evidence record (exporters/evidence.py).

A database is copied first and hashed while it is being copied, and the copy is what gets read. So the
hash belongs to exactly the bytes the archive was made from, and the source itself is never opened by SQLite.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import sqlite3
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from dataclasses import astuple, dataclass, fields
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Optional

from . import __version__
from .util import data_dir
from .windows_support import longpath, stored_file

SCHEMA = """
-- The files this archive was made from, with their hashes as they were read.
CREATE TABLE IF NOT EXISTS sources (
    role TEXT, name TEXT, bytes INTEGER, modified INTEGER, sha256 TEXT,
    hashed INTEGER,        -- when the hash was made; earlier than the archive if it was carried over
    note TEXT, attachment_id INTEGER
);
CREATE TABLE IF NOT EXISTS acquisition (key TEXT PRIMARY KEY, value TEXT);
"""

ROLES = {
    "messages_database": "Messages database",
    "messages_database_log": "Changes not yet merged into the Messages database",
    "contacts_database": "Contacts database",
    "contacts_database_log": "Changes not yet merged into the contacts database",
    "backup_index": "The phone's list of its files",
    "attachment": "Photo or file sent with a message",
    "screen_recording": "Screen recording",
}

# What is kept about the phone: (key, words, whether it identifies the phone or its owner).
DEVICE_FIELDS = (
    ("device_name", "Name", False), ("model", "Model", False), ("product_type", "Product type", False),
    ("model_number", "Model number", False), ("ios", "iOS version", False), ("build", "iOS build", False),
    ("time_zone", "Time zone set on the phone", False),
    ("storage_bytes", "Storage (bytes)", False), ("storage_free_bytes", "Storage free (bytes)", False),
    ("serial", "Serial number", True), ("udid", "Device identifier (UDID)", True), ("phone_number", "Phone number", True),
    ("imei", "IMEI", True), ("imei2", "Second IMEI", True), ("meid", "MEID", True), ("iccid", "SIM card number (ICCID)", True),
    ("wifi_address", "Wi-Fi address", True), ("bluetooth_address", "Bluetooth address", True),
)
_LOCKDOWN = {
    "device_name": "DeviceName", "product_type": "ProductType", "model_number": "ModelNumber", "ios": "ProductVersion",
    "build": "BuildVersion", "time_zone": "TimeZone", "serial": "SerialNumber", "udid": "UniqueDeviceID",
    "phone_number": "PhoneNumber", "imei": "InternationalMobileEquipmentIdentity", "imei2": "InternationalMobileEquipmentIdentity2",
    "meid": "MobileEquipmentIdentifier", "iccid": "IntegratedCircuitCardIdentity", "wifi_address": "WiFiAddress",
    "bluetooth_address": "BluetoothAddress",
}


def device_info(values: dict, disk: Optional[dict] = None, **known: Any) -> dict:
    """What a connected iPhone says about itself. What it doesn't say is absent, never guessed."""
    found = {key: values.get(name) for key, name in _LOCKDOWN.items()}
    found |= {"storage_bytes": (disk or {}).get("TotalDiskCapacity"), "storage_free_bytes": (disk or {}).get("TotalDataAvailable")}
    found |= known
    return {k: v for k, v in found.items() if v not in (None, "")}


def computer() -> dict:
    if sys.platform == "darwin":
        system = f"macOS {platform.mac_ver()[0]}"
    elif sys.platform == "win32":
        system = f"Windows {platform.release()} ({platform.version()})"
    else:
        system = f"{platform.system()} {platform.release()}"
    return {"system": system, "processor": platform.machine()}


@dataclass
class SourceFile:
    role: str
    name: str
    bytes: Optional[int] = None
    modified: Optional[int] = None  # UTC milliseconds, as the file system says
    sha256: Optional[str] = None
    hashed: Optional[int] = None
    note: Optional[str] = None
    attachment_id: Optional[int] = None


def hash_file(path: Path | str, copy_to: Optional[Path] = None, check_stop: Callable[[], None] = lambda: None) -> tuple[str, int]:
    """(SHA-256, size) of what was read. With `copy_to`, those same bytes are also written there.
    `check_stop` raises something when it isn't wanted any more."""
    digest, size = hashlib.sha256(), 0
    with open(path, "rb") as src, open(copy_to or os.devnull, "wb") as out:
        while chunk := src.read(1 << 20):
            check_stop()
            digest.update(chunk)
            size += len(chunk)
            if copy_to:
                out.write(chunk)
    return digest.hexdigest(), size


def into_one_file(con: sqlite3.Connection) -> bool:
    """Bring everything committed into the database file itself, which is what gets hashed. Closing does
    it too, but says nothing when it couldn't, and the hash changes when a later reader finishes it."""
    busy, left, _ = con.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
    return not busy and left <= 0


def now() -> int:
    return int(time.time() * 1000)


def source_name(path: Path) -> str:
    """The file as its source calls it: the place in the phone's backup when there is one."""
    parts = path.parts
    for domain in ("HomeDomain", "MediaDomain"):
        if domain in parts:
            return "/".join(parts[len(parts) - 1 - parts[::-1].index(domain):])
    try:
        return "~/" + path.relative_to(Path.home()).as_posix()
    except ValueError:
        return path.as_posix().removeprefix("//?/")


def is_private(name: str) -> bool:
    """Whether the name of a source tells where it was on somebody's computer."""
    return not name.startswith(("HomeDomain/", "MediaDomain/", "~/Library/Messages/", "~/Library/SMS/")) and "/" in name


def read_file(path: Path, role: str, **more: Any) -> SourceFile:
    """The record of one source file, made by reading all of it."""
    out = SourceFile(role, source_name(path), **more)
    try:
        info = os.stat(longpath(path))
        out.modified = info.st_mtime_ns // 1_000_000
        out.sha256, out.bytes = hash_file(longpath(path))
        out.hashed = now()
    except OSError as e:
        out.note = f"It couldn't be read to make a hash: {e.strerror or e}"
    return out


# ---- databases ----------------------------------------------------------------------------------


def _reading_folder() -> Path:
    folder = data_dir() / "tmp"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def discard_leftovers() -> None:
    """Copies left behind when the app was stopped while reading."""
    for folder in _reading_folder().glob("reading-*"):
        shutil.rmtree(folder, ignore_errors=True)


def _state(files: Iterable[Path]) -> list:
    out = []
    for f in files:
        try:
            info = os.stat(longpath(f))
            out.append((info.st_size, info.st_mtime_ns, info.st_ino))
        except FileNotFoundError:
            out.append(None)
    return out


@contextmanager
def database(db: Path, role: str) -> Iterator[tuple[Path, list[SourceFile]]]:
    """A private copy of an SQLite database to read, and the record of the files it was copied from.
    The copy is deleted afterwards."""
    with tempfile.TemporaryDirectory(dir=_reading_folder(), prefix="reading-", ignore_cleanup_errors=True) as folder:
        copy = Path(folder) / "source.db"
        # SQLite keeps recent changes in "-wal" (or an unfinished one in "-journal"). They are part of the database.
        files = {db.with_name(db.name + suffix): copy.with_name(copy.name + suffix) for suffix in ("", "-wal", "-journal")}
        for attempt in range(3):
            before, records = _state(files), []
            for (path, target), state in zip(files.items(), before):
                target.unlink(missing_ok=True)
                if state is None and path != db:
                    continue
                try:
                    sha, size = hash_file(longpath(path), target)
                except FileNotFoundError:
                    if path == db:
                        raise
                    continue  # merged into the database just now; the comparison below notices
                records.append(SourceFile(role if path == db else f"{role}_log", source_name(path), size,
                                          state and state[1] // 1_000_000, sha, now()))
            if _state(files) == before:
                break
            time.sleep(0.3 * (attempt + 1))
        else:
            records = [_consistent_copy(db, copy, role)]
        yield copy, records


def _consistent_copy(db: Path, copy: Path, role: str) -> SourceFile:
    """For a database another program keeps writing to: files copied one after the other wouldn't fit
    together, so SQLite makes the copy. The hash of the file itself then stays unknown."""
    for suffix in ("", "-wal", "-journal", "-shm"):
        copy.with_name(copy.name + suffix).unlink(missing_ok=True)
    with closing(sqlite3.connect(f"{Path(db).absolute().as_uri()}?mode=ro", uri=True)) as source, closing(sqlite3.connect(copy)) as target:
        source.backup(target)
    sha, size = hash_file(copy)
    return SourceFile(role, source_name(db), note=(
        "Another program kept changing this file while it was read, so the hash of the file itself isn't known. "
        f"What was read is a copy of its content made by SQLite, {size:,} bytes, SHA-256 {sha}"))


# ---- photos and files ---------------------------------------------------------------------------


class _Remembered:
    """Hashes made when this phone was read before, so that a repeat run doesn't read every photo
    again. One is used only if the file still has the same size and time, and keeps its own date."""

    def __init__(self, path: Path) -> None:
        self.con = sqlite3.connect(path)
        self.con.execute("CREATE TABLE IF NOT EXISTS hashes (path TEXT PRIMARY KEY, bytes INTEGER, modified_ns INTEGER,"
                         " sha256 TEXT, hashed INTEGER)")
        self.known = {r[0]: r[1:] for r in self.con.execute("SELECT path, bytes, modified_ns, sha256, hashed FROM hashes")}

    def get(self, path: str, info: os.stat_result) -> Optional[tuple[str, int]]:
        found = self.known.get(path)
        return found[2:] if found and found[:2] == (info.st_size, info.st_mtime_ns) else None

    def save(self, rows: list[tuple]) -> None:
        self.con.executemany("INSERT OR REPLACE INTO hashes VALUES (?,?,?,?,?)", rows)
        self.con.commit()
        self.con.close()


def read_attachments(files: Iterable[tuple[int, str]], remember_in: Optional[Path] = None,
                     progress: Callable[[int, int], None] = lambda done, total: None) -> list[SourceFile]:
    """Hash the stored photos and files, given as (attachment id, path). One file is read once."""
    by_path: dict[str, list[int]] = {}
    for attachment_id, path in files:
        by_path.setdefault(path, []).append(attachment_id)
    remembered = _Remembered(remember_in) if remember_in else None

    def one(path: str) -> tuple[SourceFile, Optional[tuple]]:
        stored = stored_file(path)
        try:
            info = os.stat(stored) if stored else None
        except OSError:
            info = None
        if remembered and info and (old := remembered.get(path, info)):
            return SourceFile("attachment", source_name(Path(path)), info.st_size, info.st_mtime_ns // 1_000_000, *old), None
        record = read_file(Path(path), "attachment")
        return record, (path, info.st_size, info.st_mtime_ns, record.sha256, record.hashed) if info and record.sha256 else None

    out, fresh = [], []
    with ThreadPoolExecutor(4) as pool:
        for n, (path, (record, new)) in enumerate(zip(by_path, pool.map(one, by_path)), start=1):
            out += [SourceFile(*astuple(record)[:-1], attachment_id) for attachment_id in by_path[path]]
            if new:
                fresh.append(new)
            if n % 100 == 0:
                progress(n, len(by_path))
    if remembered:
        remembered.save(fresh)
    return out


# ---- in the archive -----------------------------------------------------------------------------

_COLUMNS = tuple(f.name for f in fields(SourceFile))


def write(con: sqlite3.Connection, sources: Iterable[SourceFile], acquisition: dict) -> None:
    con.executemany(f"INSERT INTO sources ({', '.join(_COLUMNS)}) VALUES ({','.join('?' * len(_COLUMNS))})", map(astuple, sources))
    con.executemany("INSERT OR REPLACE INTO acquisition VALUES (?,?)", [(k, json.dumps(v)) for k, v in acquisition.items()])


def acquisition(started: int, more: Optional[dict] = None) -> dict:
    from .clock import computer_zone

    return {"started": started, "finished": now(), "app_version": __version__, "computer": computer(),
            "computer_time_zone": computer_zone(), **(more or {})}


def _has(con: sqlite3.Connection, table: str) -> bool:
    return bool(con.execute("SELECT 1 FROM main.sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone())


def read_sources(con: sqlite3.Connection) -> Optional[list[SourceFile]]:
    """The files the archive was made from. None for an archive that never recorded them."""
    if not _has(con, "sources"):
        return None
    return [SourceFile(*row) for row in con.execute(f"SELECT {', '.join(_COLUMNS)} FROM sources ORDER BY rowid")] or None


def read_acquisition(con: sqlite3.Connection) -> dict:
    """How it was read. Empty for an archive that never recorded it."""
    return {k: json.loads(v) for k, v in con.execute("SELECT key, value FROM acquisition")} if _has(con, "acquisition") else {}
