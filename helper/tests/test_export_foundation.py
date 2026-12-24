"""What the archive must keep and what the exports must say about it.

Uses only the synthetic phone in make_fixture.py. Run:  cd helper && pytest -q tests/test_export_foundation.py
"""

from __future__ import annotations

import asyncio
import csv
import json
import os
import re
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import make_fixture  # noqa: E402

# [(0, "first now"), (1, U+FFFC with a file guid), (2, "last now")] written by Apple's own NSArchiver on macOS 27.
APPLE_THREE_PARTS = bytes.fromhex(
    "040b73747265616d747970656481e803840140848484124e5341747472696275746564537472696e67008484084e534f626a656374008592"
    "848484084e53537472696e67019484012b146669727374206e6f77efbfbc6c617374206e6f7786840269490109928484840c4e5344696374"
    "696f6e617279009484016901928496961d5f5f6b494d4d657373616765506172744174747269627574654e616d658692848484084e534e75"
    "6d626572008484074e5356616c7565009484012a849999008686970201928498990292849696225f5f6b494d46696c655472616e73666572"
    "475549444174747269627574654e616d658692849696084154542d5041525486928496961d5f5f6b494d4d65737361676550617274417474"
    "7269627574654e616d658692849b9c9d990186869703089284989901928496961d5f5f6b494d4d6573736167655061727441747472696275"
    "74654e616d658692849b9c9d9902868686")


@pytest.fixture()
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("GM_DATA_DIR", str(tmp_path / "data"))
    return tmp_path / "data"


def _import(tmp_path, **kw):
    from unbubble.archive import Archive
    from unbubble.contacts import ContactBook
    from unbubble.normalize import normalize

    fx = tmp_path / "fixture"
    make_fixture.build(fx, **kw)
    directory = Archive.create("import", "test", {"device_name": "Test iPhone"})
    media = fx / "MediaDomain"
    result = normalize(
        fx / "HomeDomain/Library/SMS/sms.db", directory / "archive.db",
        ContactBook.from_ios(fx / "HomeDomain/Library/AddressBook/AddressBook.sqlitedb"),
        lambda f: media / f.removeprefix("~/"), source_label="test",
    )
    Archive.finalize(directory, threads=result.threads, messages=result.messages)
    return Archive(directory.name)


@pytest.fixture()
def archive(tmp_path, data_dir):
    a = _import(tmp_path, edge_cases=True)
    yield a
    a.close()


def _thread(archive, title="Priya Nair"):
    return next(t for t in archive.threads() if t["title"] == title)


def _messages(archive, title="Priya Nair"):
    return {m["guid"].removeprefix("EDGE-"): m for m in archive.iter_thread(_thread(archive, title)["id"])}


def _export(archive, out, formats, **kw):
    from unbubble.exporters import export

    return export(archive, out, formats, **kw)


def _json(root, title="Priya Nair"):
    data = json.loads((root / f"Data/json/{title}.json").read_text(encoding="utf-8"))
    return {m["guid"].removeprefix("EDGE-"): m for m in data["messages"]}


def _csv(root):
    with open(root / "Data/messages.csv", newline="", encoding="utf-8-sig") as fh:
        return {r["guid"].removeprefix("EDGE-"): r for r in csv.DictReader(fh)}


def _viewer(root):
    """What the offline page loads: {thread title: [message, ...]}."""
    index = json.loads((root / "viewer/index.js").read_text(encoding="utf-8").removeprefix("window.GM_INDEX = ").rstrip(";\n"))
    out = {}
    for t in index["threads"]:
        out[t["title"]] = []
        for n in range(t["chunks"]):
            body = (root / f"viewer/t/{t['id']}-{n}.js").read_text(encoding="utf-8")
            out[t["title"]] += json.loads(body.removeprefix(f"GM_chunk({t['id']},{n},").rstrip(";\n")[:-1])
    return index, out


def _pdf_pages(path: Path) -> int:
    return len(re.findall(rb"/Type /Page\b", path.read_bytes()))


def _pdf_text(path: Path) -> str:
    fitz = pytest.importorskip("pymupdf", reason="needs a PDF reader to check the text")
    with fitz.open(path) as doc:
        return "\n".join(page.get_text() for page in doc)


# ---- reading message bodies --------------------------------------------------------------------


def test_typedstream_reader_matches_apple_encoder():
    from unbubble.typedstream_text import decode_parts

    parts = [(0, "first now", None), (1, "\ufffc", "ATT-PART"), (2, "last now", None)]
    assert make_fixture.attributed_parts(parts) == APPLE_THREE_PARTS
    assert [(p.part, p.text, p.attachment_guid) for p in decode_parts(APPLE_THREE_PARTS)] == parts


@pytest.mark.parametrize("length", [1, 127, 128, 146, 255, 256, 40_000])
def test_parts_of_any_length(length):
    from unbubble.typedstream_text import decode_parts, decode_raw

    blob = make_fixture.attributed_parts([(0, "é" * length, None), (3, "👋" * length, None)])
    assert [(p.part, len(p.text)) for p in decode_parts(blob)] == [(0, length), (3, length)]
    assert decode_raw(blob) == ("é" * length + "👋" * length, False)


def test_damaged_bodies_never_raise():
    from unbubble.typedstream_text import decode_parts, read_message_text

    for cut in range(len(APPLE_THREE_PARTS)):
        for blob in (APPLE_THREE_PARTS[:cut], APPLE_THREE_PARTS[:cut] + b"\xff" + APPLE_THREE_PARTS[cut + 1:]):
            decode_parts(blob)
            read_message_text(None, blob)


# ---- archive format ----------------------------------------------------------------------------


def test_every_message_keeps_its_address_line_and_service(archive):
    m = _messages(archive)
    assert m["FROM-PHONE"]["sender_id"] == m["FROM-MAIL"]["sender_id"]  # one contact
    assert (m["FROM-PHONE"]["handle"], m["FROM-MAIL"]["handle"]) == ("+16175550123", "priya.nair@example.com")
    assert m["FROM-PHONE"]["line"] == make_fixture.MY_NUMBER
    assert m["FROM-MAIL"]["account"] == "E:me@example.com" and m["FROM-MAIL"]["line"] == make_fixture.MY_EMAIL
    assert m["SENT-WORK"]["handle"] is None and m["SENT-WORK"]["line"] == make_fixture.MY_WORK_NUMBER
    assert m["FROM-PHONE"]["service"] == "iMessage" and m["FROM-PHONE"]["handle_service"] == "iMessage"


def test_raw_text_keeps_its_spaces(archive):
    m = _messages(archive)
    assert m["SPACES"]["raw_text"] == "  two leading, two  inside, trailing  \n"
    assert m["SPACES"]["text"] == "two leading, two  inside, trailing"
    assert m["FROM-PHONE"]["raw_text"] == m["FROM-PHONE"]["text"] == "from my phone"


def test_edits_and_unsends_are_kept_per_part(archive):
    m = _messages(archive)
    edited = m["EDIT-PARTS"]
    assert [(e["part"], e["text"]) for e in edited["edits"]] == [
        (0, "first before"), (0, "first now"), (2, "last before"), (2, "last middle"), (2, "last now")]
    assert [(p["part"], p["state"]) for p in edited["parts"]] == [(0, "edited"), (1, "kept"), (2, "edited")]
    assert edited["parts"][1]["attachment_guid"] == "ATT-PART"
    assert edited["text"] == "first now\nlast now" and edited["raw_text"] == "first now\ufffclast now"

    partly = m["UNSENT-PART"]
    assert partly["kind"] == "message" and partly["text"] == "this part stays" and not partly["is_unsent"]
    assert partly["unsend"]["state"] == "part" and partly["unsend"]["parts"] == [1] and partly["unsend"]["ts"]
    assert m["UNSENT-ALL"]["kind"] == "unsent" and m["UNSENT-ALL"]["unsend"]["state"] == "all"
    failed = m["UNSEND-FAILED"]
    assert failed["kind"] == "message" and failed["text"] == "the unsend of this failed"
    assert failed["unsend"]["state"] == "failed" and failed["unsend"]["failed_parts"] == [0]
    assert m["BAD-VERSION"]["edits"][0]["text"] is None  # known to exist, not readable


def test_replies_keep_the_parent_guid_and_part(archive):
    m = _messages(archive)
    assert m["REPLY-PART"]["reply_to"]["guid"] == "EDGE-EDIT-PARTS" and m["REPLY-PART"]["reply_to_part"] == 2
    assert m["REPLY-PART"]["reply_to"]["text"] == "last now"  # the part that was answered
    gone = m["REPLY-GONE"]
    assert gone["reply_to"] is None and gone["reply_to_guid"] == "GONE-0001" and gone["reply_to_part"] == 0
    assert any("isn't in this archive" in n for n in gone["notes"])


def test_polls_apps_and_empty_messages_are_explained(archive):
    m = _messages(archive)
    assert m["POLL"]["app"] == "Poll"
    vote = m["VOTE"]
    assert vote["kind"] == "system" and vote["event"] == "poll_vote" and vote["related_guid"] == "EDGE-POLL"
    assert vote["system_text"] == "Priya Nair voted in a poll"
    assert m["FINDMY"]["app"] == "Location" and m["FINDMY"]["notice"] is None
    assert m["UNDECODABLE"]["notice"] == "undecodable" and m["UNDECODABLE"]["notes"]
    assert m["EMPTY"]["notice"] == "empty" and m["EMPTY"]["notes"]
    assert m["BAD-BYTES"]["text"] == "caf\ufffd" and m["BAD-BYTES"]["notice"] == "damaged_text"


def test_sticker_does_not_replace_an_emoji_reaction(archive):
    r = _messages(archive)["SENT-WORK"]["reactions"]
    assert [x["kind"] for x in r] == ["love", "sticker", "sticker"]
    assert {x["handle"] for x in r} == {"+16175550123"}


def test_message_in_two_chats_is_in_both(archive):
    m = _messages(archive)["TWO-CHATS"]
    assert m["chat_guids"] == ["iMessage;+;chat8812", "iMessage;-;+16175550123"]
    group = _messages(archive, "Tahoe 2024 🏔️")
    assert group["TWO-CHATS"]["text"] == "for you and the group"
    t = _thread(archive, "Tahoe 2024 🏔️")
    assert t["message_count"] == len(group)
    assert m["also_in_threads"] == [t["id"]]
    assert [x["guid"] for x in archive.messages(t["id"], limit=1)["messages"]] == ["EDGE-TWO-CHATS"]
    assert archive.search("for you and the group", thread_id=t["id"])


def test_every_row_is_accounted_for(archive, tmp_path):
    acc = archive.summary()["stats"]["accounting"]
    with sqlite3.connect(tmp_path / "fixture/HomeDomain/Library/SMS/sms.db") as con:
        rows = con.execute("SELECT COUNT(*) FROM message").fetchone()[0]
    assert acc["source_rows"] == rows == acc["messages"] + acc["reaction_rows"] + sum(acc["skipped"].values())
    assert acc["skipped"] == {"no_conversation": 1, "recently_deleted": 1}
    assert acc["unreadable"] == {"undecodable": 1, "empty": 1, "damaged_text": 1, "edit_history": 1, "edit_versions": 1}
    assert acc["poll_votes"] == 1 and acc["app_messages"] == {"Poll": 1, "Location": 1, "link": 1}
    assert acc["reactions_without_target"] == 1
    assert acc["attachment_records_missing"] == 1
    assert acc["messages_in_several_conversations"] == 1
    assert acc["replies_without_parent"] == 1


def test_archive_has_a_format_version(archive):
    from unbubble.archive import ARCHIVE_FORMAT, Archive, ArchiveTooNew

    assert archive.manifest["format_version"] == archive.format_version == ARCHIVE_FORMAT == 2
    name = archive.id
    archive.con.execute(f"PRAGMA user_version = {ARCHIVE_FORMAT + 1}")
    archive.con.commit()
    archive.close()
    with pytest.raises(ArchiveTooNew):
        Archive(name).threads()


V1_SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE people (id INTEGER PRIMARY KEY, key TEXT UNIQUE, name TEXT, addresses TEXT, is_contact INTEGER);
CREATE TABLE threads (id INTEGER PRIMARY KEY, key TEXT UNIQUE, title TEXT, is_group INTEGER, services TEXT,
    participant_ids TEXT, message_count INTEGER DEFAULT 0, attachment_count INTEGER DEFAULT 0,
    first_ts INTEGER, last_ts INTEGER, last_preview TEXT, from_me_count INTEGER DEFAULT 0);
CREATE TABLE messages (id INTEGER PRIMARY KEY, thread_id INTEGER, guid TEXT UNIQUE, ts INTEGER, from_me INTEGER,
    sender_id INTEGER, text TEXT, subject TEXT, service TEXT, kind TEXT, system_text TEXT,
    effect TEXT, app TEXT, reply_to_guid TEXT, edits TEXT, is_unsent INTEGER DEFAULT 0,
    is_audio INTEGER DEFAULT 0, read_ts INTEGER, delivered_ts INTEGER, attachment_count INTEGER DEFAULT 0);
CREATE TABLE reactions (id INTEGER PRIMARY KEY, message_guid TEXT, part INTEGER, kind TEXT, emoji TEXT,
    from_me INTEGER, sender_id INTEGER, ts INTEGER);
CREATE TABLE attachments (id INTEGER PRIMARY KEY, message_id INTEGER, guid TEXT, name TEXT, mime TEXT, uti TEXT,
    bytes INTEGER, src_path TEXT, missing INTEGER, is_sticker INTEGER);
CREATE VIRTUAL TABLE messages_fts USING fts5(text, content='messages', content_rowid='id');
"""
