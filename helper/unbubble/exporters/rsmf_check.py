"""Checks for RSMF 2.0, written from Relativity's public description of the format:

https://help.relativity.com/RelativityOne/Content/System_Guides/Relativity_Short_Message_Format/Relativity_short_message_format.htm

`manifest_errors` runs on every file before it is written; `file_errors` reads a finished file back.
Neither is Relativity's own validator, so passing them doesn't prove that a review system accepts a file.
"""

from __future__ import annotations

import email
import json
import re
import zipfile
from email import policy
from io import BytesIO
from pathlib import Path
from typing import Any, Collection, Optional

_TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?(Z|[+-]\d\d:\d\d)")
_CUSTOM = {"name": "text!", "value": "text!"}
# "text!": not empty. A list holds objects of the kind that it names. "*" before a name: it must be there.
_KINDS: dict[str, dict[str, Any]] = {
    "manifest": {"*version": "text!", "*participants": ["participant"], "*conversations": ["conversation"], "*events": ["event"],
                 "eventcollectionid": "text"},
    "participant": {"*id": "text!", "display": "text", "email": "text", "avatar": "text", "account_id": "text", "custom": ["custom"]},
    "conversation": {"*id": "text!", "display": "text", "*platform": "text!", "*type": ("direct", "channel"), "*participants": ["text!"],
                     "custodian": "text", "custom": ["custom"], "icon": "text"},
    "event": {"id": "text", "*type": ("message", "disclaimer", "join", "leave", "history", "unknown"), "parent": "text", "body": "text",
              "participant": "text", "conversation": "text", "timestamp": "time", "deleted": "flag", "importance": ("normal", "high"),
              "reactions": ["reaction"], "attachments": ["attachment"], "edits": ["edit"], "custom": ["custom"],
              "direction": ("incoming", "outgoing"), "read_receipts": ["receipt"]},
    "reaction": {"*value": "text!", "count": "number", "participants": ["text!"]},
    "attachment": {"*id": "text!", "display": "text", "size": "number"},
    "edit": {"*participant": "text!", "timestamp": "time", "previous": "text", "new": "text"},
    "receipt": {"*participant": "text!", "timestamp": "time", "action": ("read", "delivered")},
    "custom": {f"*{k}": v for k, v in _CUSTOM.items()},
}


def _shape(value: Any, kind: Any, where: str, out: list[str]) -> None:
    if isinstance(kind, list):
        if not isinstance(value, list):
            out.append(f"{where} must be a list")
            return
        for i, item in enumerate(value):
            _shape(item, kind[0], f"{where}[{i}]", out)
    elif isinstance(kind, tuple):
        if value not in kind:
            out.append(f"{where} must be one of {', '.join(kind)}")
    elif kind in _KINDS:
        if not isinstance(value, dict):
            out.append(f"{where} must be an object")
            return
        fields = {name.lstrip("*"): (name.startswith("*"), what) for name, what in _KINDS[kind].items()}
        out.extend(f"{where} has no {name}" for name, (needed, _) in fields.items() if needed and name not in value)
        for name, item in value.items():
            if name not in fields:
                out.append(f"{where} has the unknown field {name}")
            else:
                _shape(item, fields[name][1], f"{where}.{name}", out)
    else:
        good = {"text": lambda: isinstance(value, str), "text!": lambda: isinstance(value, str) and value,
                "time": lambda: isinstance(value, str) and _TIME.fullmatch(value), "flag": lambda: isinstance(value, bool),
                "number": lambda: isinstance(value, int) and not isinstance(value, bool) and value >= 0}[kind]()
        if not good:
            out.append(f"{where} isn't valid")


def manifest_errors(manifest: Any, files: Collection[str]) -> list[str]:
    """What is wrong with a manifest that goes into a zip with these other files."""
    out: list[str] = []
    _shape(manifest, "manifest", "manifest", out)
    if out:
        return out
    for name in ("participants", "conversations", "events"):
        if not manifest[name]:
            out.append(f"{name} is empty")
    people = [p["id"] for p in manifest["participants"]]
    chats = {c["id"]: set(c["participants"]) for c in manifest["conversations"]}
    ids = [e["id"] for e in manifest["events"] if "id" in e]
    for name, values in (("participant", people), ("conversation", [c["id"] for c in manifest["conversations"]]), ("event", ids)):
        if len(set(values)) != len(values):
            out.append(f"two {name}s have the same id")
    for c in manifest["conversations"]:
        if not set(c["participants"]) <= set(people):
            out.append(f"conversation {c['id']} has a participant that isn't listed")
        if "custodian" in c and c["custodian"] not in c["participants"]:
            out.append(f"the custodian of conversation {c['id']} isn't in it")
    used: set[str] = set()
    home = {e.get("id"): e.get("conversation") for e in manifest["events"]}
    for i, e in enumerate(manifest["events"]):
        members = chats.get(e.get("conversation"))
        if members is None:
            out.append(f"event {i} is in no listed conversation")
            continue
        named = {x for x in [e.get("participant"), *(x["participant"] for x in e.get("edits", []) + e.get("read_receipts", [])),
                             *(p for r in e.get("reactions", []) for p in r.get("participants", []))] if x is not None}
        if not named <= members:
            out.append(f"event {i} names somebody who isn't in the conversation")
        if "parent" in e and (e["parent"] not in home or home[e["parent"]] != e["conversation"] or e["parent"] == e.get("id")):
            out.append(f"event {i} answers an event that isn't in this conversation")
        for r in e.get("reactions", []):
            if len(r["value"]) > 30:
                out.append(f"a reaction of event {i} is longer than 30 characters")
        used |= {a["id"] for a in e.get("attachments", [])}
    if missing := used - set(files):
        out.append(f"the zip doesn't have {', '.join(sorted(missing))}")
    return out


def file_errors(path: Path, manifest_out: Optional[dict] = None) -> list[str]:
    """What is wrong with a finished .rsmf file. `manifest_out` is filled with its manifest."""
    data = Path(path).read_bytes()
    if not data.startswith(b"X-RSMF-Version: 2.0.0\r\n"):
        return ["the first line isn't the header X-RSMF-Version"]
    out = []
    head, _, _ = data.partition(b"\r\n\r\n")
    if re.search(rb"(?<!\r)\n|\r(?!\n)", data):
        out.append("a line doesn't end with CR LF")
    if max(map(len, data.split(b"\r\n"))) > 998:
        out.append("a line is longer than 998 characters")
    if not head.isascii():
        out.append("the headers aren't ASCII")
    message = email.message_from_bytes(data, policy=policy.default)
    out += [f"there is no header {h}" for h in ("From", "Date") if message[h] is None]
    out += [f"{type(d).__name__} in the header {h}" for h, v in message.items() for d in v.defects]
    out += [type(d).__name__ for part in message.walk() for d in part.defects]
    attached = list(message.iter_attachments())
    if len(attached) != 1 or attached[0].get_filename() != "rsmf.zip" or attached[0]["Content-Transfer-Encoding"] != "base64":
        return [*out, "there must be one attachment, rsmf.zip, in base64"]
    with zipfile.ZipFile(BytesIO(attached[0].get_payload(decode=True))) as z:
        if broken := z.testzip():
            out.append(f"{broken} in the zip is damaged")
        names = z.namelist()
        if len(set(names)) != len(names) or any("/" in n or "\\" in n for n in names):
            out.append("the files must be at the top of the zip, each once")
        manifest = json.loads(z.read("rsmf_manifest.json").decode("utf-8"))
    if manifest_out is not None:
        manifest_out.update(manifest)
    out += manifest_errors(manifest, names)
    if out:
        return out
    listed = {a["id"] for e in manifest["events"] for a in e.get("attachments", [])}
    if extra := set(names) - listed - {"rsmf_manifest.json"}:
        out.append(f"no event has the file {', '.join(sorted(extra))}")
    times = [e["timestamp"] for e in manifest["events"] if "timestamp" in e]
    for header, value in (("EventCount", str(len(manifest["events"]))), ("AttachmentCount", str(len(listed))),
                          ("EventCollectionID", manifest.get("eventcollectionid")),
                          ("BeginDate", min(times, default=None)), ("EndDate", max(times, default=None))):
        if message[f"X-RSMF-{header}"] != value:
            out.append(f"the header X-RSMF-{header} doesn't agree with the manifest")
    return out
