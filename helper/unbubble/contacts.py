"""Resolve phone numbers and emails to contact names.

Two sources:
* iPhone: `HomeDomain/Library/AddressBook/AddressBook.sqlitedb` captured with the messages.
* Mac:    `~/Library/Application Support/AddressBook/**/AddressBook-v22.abcddb`.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Optional

from . import provenance
from .util import address_key, phone_digits


@dataclass
class Contact:
    contact_id: str
    name: str


class ContactBook:
    """Finds a contact by address. A number with a country code matches the same full number, or one
    saved without a country code whose last ten digits agree. Two different country codes never match."""

    def __init__(self) -> None:
        self.sources: list[provenance.SourceFile] = []  # the files it was read from
        self._ids: set[str] = set()
        self._exact: dict[str, Contact] = {}
        self._by_ending: dict[str, list[tuple[str, bool, Contact]]] = {}

    def __len__(self) -> int:
        return len(self._ids)

    def add(self, contact_id: str, name: str, addresses: Iterable[str]) -> None:
        name = (name or "").strip()
        if not name:
            return
        contact = Contact(contact_id, name)
        for addr in addresses:
            phone = phone_digits(addr)
            if phone:
                self._by_ending.setdefault(phone[0][-10:], []).append((*phone, contact))
            if not phone or phone[1]:
                key = address_key(addr)
                if key:
                    self._exact.setdefault(key, contact)
                else:
                    continue
            self._ids.add(contact_id)

    def lookup(self, address: Optional[str]) -> Optional[Contact]:
        if not address:
            return None
        phone = phone_digits(address)
        if not phone:
            return self._exact.get(address_key(address))
        digits, international = phone
        if international and (found := self._exact.get(address_key(address))):
            return found
        candidates = self._by_ending.get(digits[-10:], [])
        if international:
            candidates = [c for c in candidates if not c[1]]
        candidates = [c for c in candidates if c[0] == digits] or candidates
        if len({c[0] for c in candidates}) > 1 and len({c[2].name for c in candidates}) > 1:
            return None  # different numbers of different people end alike: showing the number is safer than a guess
        return candidates[0][2] if candidates else None

    def _read(self, db: Path, load: Callable[[sqlite3.Connection], None]) -> None:
        """Load one contacts database and note its hash. One that can't be read costs names, not messages."""
        try:
            with provenance.database(db, "contacts_database") as (copy, read), closing(sqlite3.connect(copy)) as con:
                con.text_factory = lambda b: b.decode("utf-8", errors="replace")
                try:
                    load(con)
                except sqlite3.DatabaseError as e:
                    read[0].note = " ".join(x for x in (read[0].note, f"It couldn't be read completely, so names may be missing: {e}") if x)
                self.sources += read
        except (OSError, sqlite3.DatabaseError) as e:
            # Python adds the path to what the system says, and the record can be asked to leave folders out.
            why = e.strerror or type(e).__name__ if isinstance(e, OSError) else e
            self.sources.append(provenance.SourceFile("contacts_database", provenance.source_name(db), note=(
                f"It couldn't be read, so its names are missing: {why}")))

    # ---- loaders ---------------------------------------------------------------------------

    @classmethod
    def from_ios(cls, path: Path) -> "ContactBook":
        book = cls()
        if not path.exists():
            return book

        def load(con: sqlite3.Connection) -> None:
            people = {
                row[0]: _compose_name(row[1], row[2], row[3], row[4])
                for row in con.execute("SELECT ROWID, First, Last, Organization, Nickname FROM ABPerson")
            }
            addresses: dict[int, list[str]] = {}
            # property 3 = phone, 4 = email
            for record_id, value in con.execute(
                "SELECT record_id, value FROM ABMultiValue WHERE property IN (3, 4) AND value IS NOT NULL"
            ):
                addresses.setdefault(record_id, []).append(value)
            for rid, name in people.items():
                book.add(f"ios:{rid}", name, addresses.get(rid, []))

        book._read(path, load)
        return book

    @classmethod
    def from_macos(cls, root: Optional[Path] = None) -> "ContactBook":
        book = cls()
        root = root or Path.home() / "Library" / "Application Support" / "AddressBook"
        if not root.exists():
            return book
        try:
            dbs = list(root.glob("AddressBook-v22.abcddb")) + list(root.glob("Sources/*/AddressBook-v22.abcddb"))
        except PermissionError:
            return book
        for index, db in enumerate(dbs):
            def load(con: sqlite3.Connection, index: int = index) -> None:
                people = {
                    row[0]: _compose_name(row[1], row[2], row[3], row[4])
                    for row in con.execute(
                        "SELECT Z_PK, ZFIRSTNAME, ZLASTNAME, ZORGANIZATION, ZNICKNAME FROM ZABCDRECORD"
                    )
                }
                addresses: dict[int, list[str]] = {}
                for owner, value in con.execute("SELECT ZOWNER, ZFULLNUMBER FROM ZABCDPHONENUMBER"):
                    if value:
                        addresses.setdefault(owner, []).append(value)
                for owner, value in con.execute("SELECT ZOWNER, ZADDRESS FROM ZABCDEMAILADDRESS"):
                    if value:
                        addresses.setdefault(owner, []).append(value)
                for pk, name in people.items():
                    book.add(f"mac{index}:{pk}", name, addresses.get(pk, []))

            book._read(db, load)
        return book


def _compose_name(first: Optional[str], last: Optional[str], org: Optional[str], nick: Optional[str]) -> str:
    full = " ".join(p for p in (first, last) if p and p.strip())
    return full or (org or "") or (nick or "")
