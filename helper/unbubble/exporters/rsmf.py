"""Relativity Short Message Format 2.0, for review systems.

An .rsmf file is an e-mail file: headers (X-RSMF-...), the messages as text, and one attachment,
rsmf.zip, with rsmf_manifest.json and the files that were sent. Each file has one conversation and,
by default, one day of it. `rsmf_check.py` names the description this follows.

What the format has a place for goes there. The rest becomes a `custom` name and value of its event:
who a delivered or read mark of a group is from isn't stored, for example, so it names nobody.
"""

from __future__ import annotations

import base64
import binascii
import json
import os
import re
import shutil
import tempfile
import uuid
import zipfile
from dataclasses import dataclass, field
from datetime import timedelta
from email.headerregistry import Address
from email.policy import SMTP
from email.utils import format_datetime
from pathlib import Path
from typing import Any, Optional

from .. import __version__, describe
from ..clock import Clock
from ..settings import Block, option
from ..util import address_key, phone_digits
from ..windows_support import longpath
from . import Problem
from .registry import Exporter, register
from .rsmf_check import manifest_errors
from .wording import FIELDS, app_of, message_lines, one_line, own_text, reactions, unsent_line

VERSION = "2.0.0"
MAX_BYTES = 140 * 1024 * 1024  # of attachments in one file: about 190 MB once encoded. Relativity advises at most 200 MB
OWNER = "owner"
UNKNOWN = "unknown"
_EMAIL = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+")
_OWN_ID = re.compile(r"message-\d+")
_UTC = Clock("UTC")


@dataclass(frozen=True)
class Settings(Block):
    split: str = option("day", "How much of a conversation goes in one file, in the export's time zone",
                        choices=("day", "week", "month", "conversation"))
    max_events: int = option(10_000, "Start another file after this many messages. Relativity advises at most 10,000", min=1, max=1_000_000)
    custodian: str = option("", "The person whose messages these are, for the review system, as given")


def _iso(ts: Optional[int]) -> Optional[str]:
    when = _UTC.at(ts)  # always with milliseconds, so that these sort as text
    return when.isoformat(timespec="milliseconds").replace("+00:00", "Z") if when else None


def _custom(pairs: list[tuple[str, Any]]) -> list[dict]:
    """The format doesn't allow an empty value."""
    return [{"name": name, "value": str(value)} for name, value in pairs if value not in (None, "")]


def _timed(who: dict, ts: Optional[int]) -> dict:
    return {**who, "timestamp": _iso(ts)} if _iso(ts) else who


@dataclass
class _Part:
    """What goes in one file."""

    key: str
    messages: list[dict] = field(default_factory=list)
    files: dict[str, Path] = field(default_factory=dict)  # name in the zip -> copied file
    bytes: int = 0


class _Conversation:
    def __init__(self, ctx, settings: Settings, t: dict, folder: Path, repeated: frozenset[str] = frozenset()) -> None:
        self.ctx, self.settings, self.t, self.folder = ctx, settings, t, folder
        self.repeated = repeated  # the GUIDs that several messages have
        self.title = one_line(t["title"])
        self.name = ctx.thread_dirs[t["id"]]
        self.id = f"conversation-{t['id']}"
        # The same for every file of this conversation, and for another export of the same archive.
        self.collection = str(uuid.uuid5(uuid.NAMESPACE_URL, f"unbubble:{ctx.archive.id}:{t['id']}"))
        self.owner = one_line(settings.custodian) or "Owner of the messages"
        self.people = {p["id"]: p for p in ctx.archive.people().values()}
        self.labels = ctx.archive.speaker_labels(t["id"])
        self.others = [p["id"] for p in t["participants"]]
        self.files: list[Path] = []

    # ---- the parts ------------------------------------------------------------------------

    def _key(self, m: dict) -> str:
        when = self.ctx.clock.at(m["ts"])
        if self.settings.split == "conversation":
            return ""
        if when is None:
            return "undated"
        if self.settings.split == "month":
            return f"{when:%Y-%m}"
        if self.settings.split == "week":
            try:
                monday = when.date() - timedelta(days=when.weekday())
                return f"{monday} to {monday + timedelta(days=6)}"
            except OverflowError:
                pass
        return f"{when:%Y-%m-%d}"

    def _files(self, m: dict) -> dict[str, tuple[dict, Path]]:
        """The saved attachments, by their name in the zip: plain, because review systems compare it
        letter by letter. The real name is what is displayed."""
        out = {}
        for a in m["attachments"]:
            if file := self.ctx.copied.get(a["id"]):
                suffix = Path(a["name"] or "").suffix
                name = f"{a['id']}{suffix.lower() if re.fullmatch(r'[.][A-Za-z0-9]{1,10}', suffix) else ''}"
                out[name] = (a, self.ctx.root / file)
        return out

    def write(self) -> list[Path]:
        """The files it wrote. A day can come back: where clocks were set back at midnight, its last hour is
        lived twice, and messages of the next day are in between. So parts are numbered for each day over
        the whole conversation."""
        part, written, saved = None, 0, {}  # key -> files so far

        def save(more: bool = False) -> None:
            n = saved.get(part.key, 0) + 1
            saved[part.key] = n
            self._save(part, n if n > 1 or more else 0)

        for m in self.ctx.archive.iter_thread(self.t["id"]):
            key, files = self._key(m), self._files(m)
            size = sum(Path(longpath(p)).stat().st_size for _, p in files.values())
            if part and key != part.key:
                save()
                part = None
            elif part and (len(part.messages) >= self.settings.max_events or part.bytes and part.bytes + size > MAX_BYTES):
                save(more=True)
                part = None
            part = part or _Part(key)
            part.messages.append(m)
            part.files.update({name: path for name, (_, path) in files.items()})
            part.bytes += size
            written += 1
        if part:
            save()
        if written != self.t["message_count"]:
            raise ValueError(f"{written:,} of {self.t['message_count']:,} messages were read")
        # What counts is what is on the disk, so the files are opened again.
        found = sum(map(_events_in, self.files))
        if found != written:
            raise ValueError(f"the files hold {found:,} of {written:,} messages")
        return self.files

    # ---- the manifest ---------------------------------------------------------------------

    def _who(self, from_me: bool, sender_id: Optional[int]) -> str:
        return OWNER if from_me else f"person-{sender_id}" if sender_id in self.people else UNKNOWN

    def _named(self, m: dict) -> dict:
        """The message with the owner's name for "You", which would mean the reader to a reviewer. Of several
        messages with the GUID that it answers, none is named as the one."""
        def name(x: dict) -> dict:
            return {**x, "sender_label": self.owner} if x.get("from_me", x["sender_label"] == "You") else x

        return {**name(m), "reactions": [name(r) for r in m["reactions"]], "reply_to": None if m["reply_to_guid"] in self.repeated else m["reply_to"] and name(m["reply_to"])}

    def _participant(self, pid: str, lines: set[str]) -> dict:
        if pid == UNKNOWN:
            return {"id": UNKNOWN, "display": "Unknown sender"}
        if pid == OWNER:
            display, addresses = self.owner, sorted(lines)
        else:
            person = self.people[int(pid.removeprefix("person-"))]
            display, addresses = one_line(self.labels.get(person["id"]) or person["name"]), person["addresses"]
        out: dict = {"id": pid, "display": display}
        mail = [a for a in addresses if _EMAIL.fullmatch(a)]
        if mail:
            out["email"] = mail[0]
        if account := next((a for a in addresses if a not in mail), None) or next(iter(mail), None):
            out["account_id"] = account
        if custom := _custom([("Address", a) for a in addresses] if len(addresses) > 1 else []):
            out["custom"] = custom
        return out

    def _edits(self, m: dict, who: str) -> list[dict]:
        out = []
        by_part: dict = {}
        for v in m["edits"] or []:
            by_part.setdefault(v.get("part"), []).append(v)
        for versions in by_part.values():
            for before, after in zip(versions, versions[1:]):
                texts = {"previous": before["text"], "new": after["text"]}  # absent when it couldn't be decoded
                out.append({**_timed({"participant": who}, after["ts"]), **{k: v for k, v in texts.items() if v is not None}})
        if not m["edited"] or m["kind"] == "unsent":
            return out
        # The record can lack the wording that came last, or all of them. Then the edit has no "new".
        gone = {p["part"] for p in m["parts"] or [] if p["state"] == "unsent"}
        ended = [v[-1] for part, v in describe.earlier_versions(m) if len(v) == len(by_part[part]) and part not in gone]
        for before in ended or ([] if out else [{"text": None}]):
            out.append({**_timed({"participant": who}, m["edited_ts"]), **({} if before["text"] is None else {"previous": before["text"]})})
        return out

    def _receipts(self, m: dict) -> tuple[list[dict], list[tuple[str, Any]]]:
        """(receipts, the marks of which it isn't known who they are from)"""
        reader = None if m["kind"] == "system" else OWNER if not m["from_me"] else (
            f"person-{self.others[0]}" if not self.t["is_group"] and len(self.others) == 1 else None)
        receipts, unknown = [], []
        for action, ts in (("delivered", m["delivered_ts"]), ("read", m["read_ts"])):
            if ts and reader and _iso(ts):
                receipts.append({**_timed({"participant": reader}, ts), "action": action})
            elif ts:
                unknown.append((action.capitalize(), self.ctx.clock.stamp(ts)))
        return receipts, unknown

    def _event_id(self, m: dict) -> str:
        """The GUID, by which a message can be found in other tools and exports. A damaged or merged database
        can have messages without one, or several with the same. Those go by their number, which is unique."""
        guid = m["guid"]
        return guid if guid and guid not in self.repeated and not _OWN_ID.fullmatch(guid) else f"message-{m['id']}"

    def _event(self, m: dict, here: set[str]) -> dict:
        ctx, clock, who = self.ctx, self.ctx.clock, self._who(m["from_me"], m["sender_id"])
        system = m["kind"] == "system"
        # Who joined isn't stored, only written in the line, so only leaving has a type of its own.
        kind = "message" if not system else "leave" if m["event"] == "member_left" and who != UNKNOWN else "unknown"
        e = _timed({"id": self._event_id(m), "type": kind, "conversation": self.id, "participant": who}, m["ts"])
        text = "\n".join(x for x in (m["subject"], own_text(m)) if x)
        saved = self._files(m)
        absent = [a for a in m["attachments"] if a["id"] not in {x["id"] for x, _ in saved.values()}]
        ours = ""
        if not text:
            # A reviewer must not see an empty message without a word about why.
            says = [unsent_line(m, clock)] if m["kind"] == "unsent" else [app_of(m)] if app_of(m) else []
            says += [ctx.attachment_label(a) for a in absent] + ([] if saved else describe.timed_notes(m, clock.stamp))
            ours = " ".join(f"[{x}]" for x in dict.fromkeys(says))
        # A review screen shows the body before anything else, so what never went out says so there.
        sending = describe.not_sent(m)
        e["body"] = f"[{sending}] {text or ours}".strip() if sending else text or ours
        if m["kind"] == "unsent":
            e["deleted"] = True
        if not system:
            e["direction"] = "outgoing" if m["from_me"] else "incoming"
        receipts, marks = self._receipts(m)
        if m["reply_to_guid"] in here:
            e["parent"] = m["reply_to_guid"]
        if groups := self._reactions(m):
            e["reactions"] = groups
        if saved:
            e["attachments"] = [{"id": name, "display": a["name"] or name, "size": Path(longpath(path)).stat().st_size}
                                for name, (a, path) in saved.items()]
        if edits := self._edits(m, who):
            e["edits"] = edits
        if receipts:
            e["read_receipts"] = receipts
        elsewhere = m["reply_to_guid"] and m["reply_to_guid"] not in here
        unclear = m["reply_to_guid"] in self.repeated
        own_id = e["id"] != m["guid"]
        e["custom"] = _custom([
            ("Message number", m["id"]), ("Message GUID", m["guid"] if own_id else None),
            ("Event id", f"made by Unbubble, because {'the GUID cannot tell this message from others' if m['guid'] else 'Messages stored no GUID for this message'}"
             if own_id else None),
            ("Body", "written by Unbubble, because the message has no text" if ours else
             "written by Unbubble from what Messages stored about this update" if system else sending and "its first words, in brackets, are Unbubble's"),
            ("Subject", m["subject"]), ("Service", m["service"]), ("From address", m["handle"]), ("Sent to", m["sent_to"]),
            ("Your number or address", m["line"]), ("App", app_of(m)), ("Effect", m["effect"]),
            ("Update", m["event"]), ("Unsent", clock.stamp(describe.unsent_ts(m))),
            ("Reply to message", m["reply_to_guid"] if elsewhere else None),
            ("Reply to part", None if m["reply_to_part"] is None else m["reply_to_part"] + 1),
            ("Reply to text", "not known, because several messages have this GUID" if unclear else
             m["reply_to"]["text"] if elsewhere and m["reply_to"] else None), *marks,
            *(("Reaction", r) for r in reactions(self._named(m), clock)),
            *(("Edit history", describe.version_text(v) + (f" ({clock.stamp(v['ts'])}" + (f", part {v['part'] + 1})" if v.get("part") is not None else ")") if v["ts"] else ""))
              for v in m["edits"] or []),
            *(("Attachment not included", ctx.attachment_label(a)) for a in absent),
            *(("Note", note) for note in describe.timed_notes(m, clock.stamp))])
        if not e["custom"]:
            del e["custom"]
        return e

    def _reactions(self, m: dict) -> list[dict]:
        groups: dict[str, list[str]] = {}
        for r in m["reactions"]:
            groups.setdefault((r["emoji"] or r["kind"])[:30], []).append(self._who(r["from_me"], r["sender_id"]))
        return [{"value": value, "count": len(who), "participants": list(dict.fromkeys(who))} for value, who in groups.items()]

    def _manifest(self, part: _Part) -> dict:
        here: set[str] = set()
        events = []
        for m in part.messages:
            events.append(self._event(m, here))
            if events[-1]["id"] == m["guid"]:
                here.add(m["guid"])
        members = dict.fromkeys([OWNER, *(f"person-{p}" for p in self.others)])
        for m, e in zip(part.messages, events):
            members.setdefault(e["participant"])
            for r in e.get("reactions", []):
                members.update(dict.fromkeys(r["participants"]))
        lines = {one_line(m["line"]) for m in part.messages if m["line"]}
        group = self.t["is_group"]
        about = _custom([
            *(("Excerpt", x) for x in [self.ctx.excerpt(self.t)]), *(("Filter", x.strip()) for x in self.ctx.filter_lines()), *(("Source", x) for x in self.ctx.source_lines()),
            ("You", f'In lines about the conversation, "You" is {self.owner}'), ("Time zone of the days", self.ctx.clock.zone_name),
            ("Participants", "Everyone Messages lists here or who wrote here. Who was in the group on a given day isn't stored." if group else ""),
            ("Made by", f"Unbubble {__version__}, {self.ctx.clock.stamp(self.ctx.exported_at)}")])
        return {
            "version": VERSION, "eventcollectionid": self.collection,
            "participants": [self._participant(p, lines) for p in members],
            "conversations": [{"id": self.id, "display": self.title, "platform": " / ".join(self.t["services"]) or "Apple Messages",
                               "type": "channel" if group else "direct", "participants": list(members), "custodian": OWNER, "custom": about}],
            "events": events}

    # ---- the file -------------------------------------------------------------------------

    def _mailbox(self, person: dict) -> Address:
        """An e-mail needs addresses, and a phone number isn't one. The ending .invalid, which can never
        exist on the internet, shows that these were made for this file."""
        if mail := person.get("email"):
            user, _, domain = mail.rpartition("@")
            return Address(person["display"], user, domain)
        key = address_key(person.get("account_id")) if phone_digits(person.get("account_id")) else ""
        return Address(person["display"], key or person["id"], "phone.invalid" if key else "messages.invalid")

    def _headers(self, manifest: dict, part: _Part, subject: str, boundary: str) -> bytes:
        times = sorted(e["timestamp"] for e in manifest["events"] if "timestamp" in e)
        stamps = [m["ts"] for m in part.messages if _iso(m["ts"])]
        people = {p["id"]: p for p in manifest["participants"]}
        sender = manifest["events"][0]["participant"]
        conversation = manifest["conversations"][0]
        when = _UTC.at(min(stamps) if stamps else self.ctx.exported_at)
        headers: list[tuple[str, Any]] = [
            ("X-RSMF-Version", VERSION), ("X-RSMF-Generator", f"Unbubble {__version__}"), ("X-RSMF-BeginDate", times[0] if times else None),
            ("X-RSMF-EndDate", times[-1] if times else None), ("X-RSMF-EventCount", str(len(manifest["events"]))),
            ("X-RSMF-Application", conversation["platform"]), ("X-RSMF-Custodian", one_line(self.settings.custodian)),
            ("X-RSMF-Participants", "; ".join(p["display"] for p in people.values())), ("X-RSMF-AttachmentCount", str(len(part.files))),
            ("X-RSMF-EventCollectionID", self.collection), ("From", self._mailbox(people[sender])),
            ("To", [self._mailbox(p) for i, p in people.items() if i != sender]), ("Subject", subject), ("Date", format_datetime(when)),
            ("MIME-Version", "1.0"), ("Content-Type", f'multipart/mixed; boundary="{boundary}"')]
        return b"".join(SMTP.fold_binary(*SMTP.header_store_parse(name, value)) for name, value in headers if value)

    def _save(self, part: _Part, number: int) -> None:
        manifest = self._manifest(part)
        if wrong := manifest_errors(manifest, part.files):
            raise ValueError(f"the file wouldn't be valid: {wrong[0]}")
        what = f"{part.key}{f' (part {number:03})' if number else ''}".strip()
        subject = f"{self.title}{', ' + what if what else ''}"
        boundary = f"rsmf-{uuid.uuid4().hex}"
        clock = self.ctx.clock
        text = [subject, f"{describe.time_zone(clock.zone_name)}."] + ([x] if (x := self.ctx.excerpt(self.t)) else []) + self.ctx.source_lines()
        if any(m["kind"] == "system" for m in part.messages):
            text.append(f'In lines about the conversation, "You" is {self.owner}.')
        for m in part.messages:
            text += ["", *message_lines(self._named(m), clock, FIELDS, self.ctx.attachment_label)]
        path = self.folder / f"{self.name}{' ' + what if what else ''}.rsmf"
        with tempfile.TemporaryFile() as packed, open(longpath(path), "xb") as fh:
            with zipfile.ZipFile(packed, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("rsmf_manifest.json", json.dumps(manifest, ensure_ascii=False, indent=1))
                for name, file in part.files.items():
                    z.write(longpath(file), name)
            fh.write(self._headers(manifest, part, subject, boundary) + b"\r\n")
            fh.write(f"--{boundary}\r\nContent-Type: text/plain; charset=\"utf-8\"\r\nContent-Transfer-Encoding: quoted-printable\r\n\r\n".encode())
            for line in text:
                fh.write(binascii.b2a_qp(line.encode("utf-8", "replace"), istext=False).replace(b"\n", b"\r\n") + b"\r\n")
            fh.write(f"--{boundary}\r\nContent-Type: application/zip; name=\"rsmf.zip\"\r\nContent-Transfer-Encoding: base64\r\n"
                     "Content-Disposition: attachment; filename=\"rsmf.zip\"\r\n\r\n".encode())
            packed.seek(0)
            while chunk := packed.read(57 * 4096):
                fh.write(base64.encodebytes(chunk).replace(b"\n", b"\r\n"))
            fh.write(f"--{boundary}--\r\n".encode())
            size = fh.tell()
        self.files.append(path)
        if size > 200 * 1024 * 1024:
            self.ctx.limits.append(Problem("conversation", self.title, f"{path.name} has {size / 1024 ** 2:,.0f} MB because of one large attachment. "
                                           "Relativity advises at most 200 MB.", "rsmf"))


def _events_in(path: Path) -> int:
    """How many events the manifest in a finished file has."""
    with open(longpath(path), "rb") as fh, tempfile.TemporaryFile() as packed:
        for line in fh:
            # No text can hold this line: an equals sign is written as =3D there.
            if line == b'Content-Disposition: attachment; filename="rsmf.zip"\r\n':
                break
        next(fh, None)  # the empty line after the headers
        rest = b""
        for line in fh:
            if line.startswith(b"--"):
                break
            rest += line.strip()
            if len(rest) >= 1 << 16:
                whole = len(rest) // 4 * 4
                packed.write(binascii.a2b_base64(rest[:whole]))
                rest = rest[whole:]
        packed.write(binascii.a2b_base64(rest))
        with zipfile.ZipFile(packed) as z:
            return len(json.loads(z.read("rsmf_manifest.json"))["events"])


def write_rsmf(ctx, settings: Settings, progress) -> None:
    out = ctx.root / "RSMF"
    out.mkdir(parents=True, exist_ok=True)
    ctx.file_counts["rsmf"] = 0
    # Of the whole archive, so that a message has the same id whatever is chosen and however it is split.
    repeated = frozenset(r[0] for r in ctx.archive.con.execute("SELECT guid FROM messages WHERE guid <> '' GROUP BY guid HAVING COUNT(*) > 1"))
    for i, t in enumerate(ctx.threads):
        progress(i / max(len(ctx.threads), 1), f"Writing RSMF · {t['title']}")
        name = ctx.thread_dirs[t["id"]]
        partial = out / f"{name}.part"
        with ctx.conversation(t, "rsmf", lambda partial=partial: shutil.rmtree(longpath(partial), ignore_errors=True)):
            os.mkdir(longpath(partial))
            files = _Conversation(ctx, settings, t, partial, repeated).write()
            ctx.place(partial, out / name)
            ctx.file_counts["rsmf"] += len(files)


register(Exporter("rsmf", "RSMF for e-discovery", write_rsmf, Settings, order=60, per_conversation=("RSMF", ".rsmf"),
                  detail="For review systems that read Relativity's short message format 2.0."))
