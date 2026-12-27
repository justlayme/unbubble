"""Which messages: the one filter used for searching, counting and exporting.

A `Selection` says what is wanted. `resolve` checks it against an archive and turns it into one SQL
condition, so "these search results" and "what this export holds" can't differ. Everything set has to
match (the conversations and the dates and ...); within one list, any item will do. A message is
taken whole or not at all.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, fields
from typing import TYPE_CHECKING, Any, Callable, Optional

from . import query, search_index
from .clock import Clock, parse_when
from .settings import Block, OptionsError, option
from .util import address_key, iso_from_ms

if TYPE_CHECKING:
    from .archive import Archive


class SelectionError(OptionsError):
    """The selection is empty, not valid, or names something that isn't in this archive."""


class NothingSelected(SelectionError):
    """The selection is valid, but no message matches it."""


ATTACHMENT_TYPES = ("photo", "video", "audio", "document", "contact", "location", "sticker", "other")
_BY_SUFFIX = {kind: set(names.split()) for kind, names in {
    "photo": "jpg jpeg png gif heic heif hif webp bmp tif tiff avif dng svg",
    "video": "mov mp4 m4v 3gp 3g2 avi mkv webm mpg mpeg",
    "audio": "caf amr m4a mp3 wav aac aif aiff opus ogg flac",
    "contact": "vcf",
    "document": "pdf doc docx xls xlsx ppt pptx pages numbers key txt rtf csv odt ods odp md html htm epub json xml eml ics",
}.items()}


def attachment_type(mime: Optional[str], uti: Optional[str], name: Optional[str], is_sticker: Any = 0) -> str:
    """One of ATTACHMENT_TYPES, by what Messages recorded about the file (not by its content)."""
    mime, uti, name = (mime or "").lower(), (uti or "").lower(), (name or "").lower()
    if is_sticker:
        return "sticker"
    if name.endswith(".loc.vcf") or "vlocation" in mime or "vlocation" in uti:
        return "location"
    if "vcard" in mime or "vcard" in uti:
        return "contact"
    for start, kind in (("image/", "photo"), ("video/", "video"), ("audio/", "audio"), ("text/", "document")):
        if mime.startswith(start):
            return kind
    if uti == "com.apple.coreaudio-format":
        return "audio"
    suffix = name.rpartition(".")[2] if "." in name else ""
    return next((kind for kind, known in _BY_SUFFIX.items() if suffix in known), "document" if mime == "application/pdf" else "other")


@dataclass(frozen=True)
class Selection(Block):
    """None means no limit of this kind. An empty list or text is an error, so that a mistake can
    never quietly save more, or less, than was asked for."""

    _error = SelectionError

    threads: Optional[tuple[int, ...]] = option(None, "Only these conversations, by id")
    start: Optional[str] = option(None, "From this day or time on, e.g. 2024-03-01 or 2024-03-01T09:30, in the export's time zone")
    end: Optional[str] = option(None, "Up to and including this day, minute or second")
    people: Optional[tuple[int | str, ...]] = option(None, 'Only messages sent by these people, by id; "me" is you')
    attachments: Optional[tuple[str, ...]] = option(
        None, 'Only messages with an attachment of these types; "any" for any type', choices=("any", *ATTACHMENT_TYPES))
    lines: Optional[tuple[str, ...]] = option(None, "Only messages sent from or received on these numbers or addresses of yours")
    services: Optional[tuple[str, ...]] = option(None, "Only messages of these services, e.g. iMessage, SMS or RCS")
    messages: Optional[tuple[int, ...]] = option(None, "Only these messages, by id")
    search: Optional[str] = option(None, "Only messages this search finds (see query.py for what it can say)")
    search_in: tuple[str, ...] = option(search_index.FIELDS, "Where the search looks", choices=search_index.FIELDS)

    def check(self) -> None:
        for name, what in (("threads", "Choose at least one conversation"), ("people", "Choose at least one person"),
                           ("attachments", "Choose at least one type of attachment"), ("lines", "Choose at least one of your numbers"),
                           ("services", "Choose at least one service"), ("messages", "Choose at least one message"),
                           ("search_in", "Choose at least one place to search")):
            if getattr(self, name) == ():
                raise SelectionError(what)
        for name in ("start", "end"):
            if getattr(self, name) is not None:
                try:
                    parse_when(getattr(self, name))
                except OptionsError as e:
                    raise SelectionError(e.message, name) from None
        if self.start and self.end:
            (first, _), (last, lasts) = parse_when(self.start), parse_when(self.end)
            if first - last >= lasts:  # a sum could be after the last day that there is, 9999-12-31
                raise SelectionError("The first date is after the last one")
        for person in self.people or ():
            if isinstance(person, str) and person != "me":
                raise SelectionError(f'must be the id of a person or "me", not {person!r}', "people")
        if self.search is None and set(self.search_in) != set(search_index.FIELDS):
            raise SelectionError("says where to search, but there is nothing to search for", "search_in")
        if self.search is not None:
            try:
                query.parse(self.search)
            except query.QueryError as e:
                raise e.inside("search") from None

    @property
    def everything(self) -> bool:
        """Nothing is left out."""
        return all(getattr(self, f.name) is None for f in fields(self) if f.name != "search_in")


@dataclass(frozen=True)
class Limit:
    """One part of a selection, as SQL on `messages m`."""

    kind: str  # the field of the selection, "dates" for both of its dates
    condition: str
    params: tuple
    unknown: str  # true for a message that this part can't judge, because what it goes by isn't stored


@dataclass
class Resolved:
    """A selection checked against one archive."""

    selection: Selection
    limits: list[Limit] = field(default_factory=list)
    first: Optional[int] = None  # the dates as UTC milliseconds, both included
    last: Optional[int] = None
    tree: Any = None  # the search
    people: list[str] = field(default_factory=list)  # names, for the description

    def add(self, kind: str, condition: str, *params: Any, unknown: str = "0") -> None:
        self.limits.append(Limit(kind, condition, params, unknown))

    @property
    def condition(self) -> str:
        return " AND ".join(x.condition for x in self.limits) or "1"

    @property
    def params(self) -> list:
        return [p for x in self.limits for p in x.params]

    def unjudged(self, count: Callable[[str, list], int]) -> dict[str, int]:
        """How many messages are left out only because something isn't stored, by what it is that can't
        be judged. Whatever another part of the selection leaves out anyway isn't counted; a message
        that two parts can't judge is counted for both. `count` runs a query on `messages m`."""
        out = {}
        for one in self.limits:
            if one.unknown == "0":
                continue
            where, params = [f"({one.unknown})", f"NOT COALESCE({one.condition}, 0)"], [*one.params]
            for x in self.limits:
                if x is not one:
                    where.append(f"(COALESCE({x.condition}, 0) OR ({x.unknown}))")
                    params += x.params
            if n := count(" AND ".join(where), params):
                out[one.kind] = n
        return out


def _some(n: int, one: str, many: str) -> str:
    return f"{n:,} of the chosen {one if n == 1 else many} {'is' if n == 1 else 'are'}n't in this archive"


def resolve(archive: "Archive", s: Selection, clock: Clock, tree: Any = None) -> Resolved:
    """`tree` replaces the parsed search, for a query that isn't in the search language."""
    out = Resolved(s)
    con, version = archive.con, archive.format_version

    def known(ids: tuple[int, ...], table: str, one: str, many: str, where: str) -> None:
        here = {r[0] for r in con.execute(f"SELECT id FROM {table} WHERE id IN (SELECT value FROM json_each(?))", (json.dumps(ids),))}
        if missing := set(ids) - here:
            raise SelectionError(_some(len(missing), one, many), where)

    if s.threads is not None:
        known(s.threads, "threads", "conversations", "conversations", "threads")
        out.add("threads", "m.id IN (SELECT message_id FROM thread_messages WHERE thread_id IN (SELECT value FROM json_each(?)))"
                if version >= 2 else "m.thread_id IN (SELECT value FROM json_each(?))", json.dumps(s.threads))
    if s.messages is not None:
        known(s.messages, "messages", "messages", "messages", "messages")
        out.add("messages", "m.id IN (SELECT value FROM json_each(?))", json.dumps(s.messages))
    where = "start"
    try:
        out.first = clock.bounds(s.start, None)[0]
        where = "end"
        out.last = clock.bounds(None, s.end)[1]
    except OptionsError as e:
        raise SelectionError(e.message, where) from None
    if ends := [(sql, ts) for sql, ts in (("m.ts >= ?", out.first), ("m.ts <= ?", out.last)) if ts is not None]:
        out.add("dates", f"({' AND '.join(sql for sql, _ in ends)})", *(ts for _, ts in ends), unknown="m.ts IS NULL")
    if s.people is not None:
        ids = tuple(p for p in s.people if p != "me")
        known(ids, "people", "people", "people", "people")
        parts = ["(NOT m.from_me AND m.sender_id IN (SELECT value FROM json_each(?)))"] + (["m.from_me"] if "me" in s.people else [])
        out.add("people", f"({' OR '.join(parts)})", json.dumps(ids), unknown="NOT m.from_me AND m.sender_id IS NULL")
        named = archive.people()
        out.people = [f"{named[p]['name']} ({', '.join(named[p]['addresses'])})" if named[p]["addresses"] else named[p]["name"] for p in ids]
        out.people = (["you"] if "me" in s.people else []) + out.people
    if s.attachments is not None:
        if "any" in s.attachments:
            # A message can refer to an attachment that Messages has no record of. It had one all the same.
            lost = " OR m.lost_attachments > 0" if version >= 3 else ""
            out.add("attachments", f"(m.id IN (SELECT message_id FROM attachments){lost})")
        else:
            out.add("attachments", "m.id IN (SELECT message_id FROM attachments WHERE attachment_type(mime, uti, name, is_sticker)"
                    " IN (SELECT value FROM json_each(?)))", json.dumps(s.attachments), unknown="m.lost_attachments > 0" if version >= 3 else "0")
    if s.services is not None:
        stored = {r[0] for r in con.execute("SELECT DISTINCT service FROM messages WHERE service IS NOT NULL")}
        wanted = {x.casefold() for x in s.services}
        for x in s.services:
            if x.casefold() not in {y.casefold() for y in stored}:
                raise SelectionError(f"no message in this archive has the service {x!r}. There is: {', '.join(sorted(stored)) or 'none'}", "services")
        out.add("services", "m.service IN (SELECT value FROM json_each(?))", json.dumps([y for y in stored if y.casefold() in wanted]),
                unknown="m.service IS NULL")
    if s.lines is not None:
        if version < 2:
            raise SelectionError("this archive was made by an older Unbubble, which didn't record your own number of each message", "lines")
        stored = {r[0] for r in con.execute("SELECT DISTINCT line FROM messages WHERE line IS NOT NULL")}
        for x in s.lines:
            if address_key(x) not in {address_key(y) for y in stored}:
                raise SelectionError(f"no message in this archive was sent from or received on {x!r}. There is: {', '.join(sorted(stored)) or 'none recorded'}", "lines")
        keys = {address_key(x) for x in s.lines}
        out.add("lines", "m.line IN (SELECT value FROM json_each(?))", json.dumps([y for y in stored if address_key(y) in keys]), unknown="m.line IS NULL")
    if s.search is not None and tree is None:
        tree = query.parse(s.search)
    if tree is not None:
        archive.open_index()
        out.tree = tree
        only = f"{{{' '.join(s.search_in)}}} : " if set(s.search_in) != set(search_index.FIELDS) else ""
        # What the search looks in and couldn't be read. Archives before formats 2 and 3 didn't record it.
        unread = [sql for name, since, sql in (
            ("text", 2, "m.notice IN ('undecodable', 'damaged_text')"), ("files", 3, "m.lost_attachments > 0"), ("earlier", 3, "m.edit_record IS NOT NULL"),
            ("earlier", 2, "EXISTS (SELECT 1 FROM json_each(m.edits) e WHERE json_extract(e.value, '$.text') IS NULL OR json_extract(e.value, '$.damaged'))"))
            if name in s.search_in and version >= since]
        out.add("search", "m.id IN (SELECT rowid FROM search.message_search WHERE message_search MATCH ?)", only + tree.fts(),
                unknown=" OR ".join(unread) or "0")
    return out


_FIELD_NAMES = {"text": "message text", "subject": "subject lines", "event": "conversation updates",
                "earlier": "earlier wordings of edited messages", "files": "attachment names"}
_TYPE_NAMES = {"photo": "a photo", "video": "a video", "audio": "an audio file", "document": "a document", "contact": "a contact card",
               "location": "a location", "sticker": "a sticker", "other": "a file of another type"}


def describe_filter(r: Resolved, clock: Clock) -> list[str]:
    """The filter in plain sentences, for the export and its report. Empty when nothing is filtered."""
    s, out = r.selection, []
    if s.threads is not None:
        out.append(f"Conversations: {len(s.threads):,} chosen")
    if s.start or s.end:
        def show(x: str) -> str:
            return re.sub("[T ]", " ", x.strip())
        when = f"from {show(s.start)} to {show(s.end)}, both included" if s.start and s.end else (
            f"from {show(s.start)} on" if s.start else f"up to and including {show(s.end or '')}")
        utc = " to ".join(iso_from_ms(x) or "" for x in (r.first, r.last) if x is not None)
        out.append(f"Dates: {when}, in the time zone {clock.zone_name} (in UTC {utc})")
    if s.people is not None:
        out.append(f"Sent by: {'; '.join(r.people)}")
    if s.attachments is not None:
        out.append("Only messages with " + ("an attachment" if "any" in s.attachments else " or ".join(_TYPE_NAMES[t] for t in s.attachments)))
    if s.lines is not None:
        out.append(f"Sent from or received on your number or address: {', '.join(s.lines)}")
    if s.services is not None:
        out.append(f"Service: {', '.join(s.services)}")
    if s.messages is not None:
        out.append(f"Messages chosen one by one: {len(s.messages):,}")
    if s.search is not None:
        out.append(f"Search: {s.search.strip()}")
        out.append(f"  understood as {r.tree}, ignoring capitals, accents and punctuation")
        out.append(f"  looking in {', '.join(_FIELD_NAMES[f] for f in search_index.FIELDS if f in s.search_in)}")
    return out
