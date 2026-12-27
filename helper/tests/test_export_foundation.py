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

    return export(archive, out, make_fixture.options(formats, **kw))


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

    assert archive.manifest["format_version"] == archive.format_version == ARCHIVE_FORMAT == 3
    name = archive.id
    archive.con.execute(f"PRAGMA user_version = {ARCHIVE_FORMAT + 1}")
    archive.con.commit()
    archive.close()
    with pytest.raises(ArchiveTooNew):
        Archive(name).threads()


def test_the_manifest_is_always_whole_and_waits_for_whoever_reads_it(data_dir, monkeypatch):
    """An archive without a readable manifest counts as unfinished, and is removed at the next start."""
    from unbubble import archive as module

    d = module.Archive.create("import", "x")
    before, replace, refused = (d / "manifest.json").read_bytes(), os.replace, []

    def busy(src, dst):
        if len(refused) < times:
            refused.append(dst)
            raise PermissionError(13, "in use")  # what Windows says while a scanner reads it
        replace(src, dst)

    monkeypatch.setattr(module.os, "replace", busy)
    monkeypatch.setattr(module.time, "sleep", lambda s: None)
    times = 99
    with pytest.raises(PermissionError):
        module.Archive.finalize(d, messages=1)
    assert {p.name: p.read_bytes() for p in d.iterdir()} == {"manifest.json": before}
    times = len(refused) + 2
    module.Archive.finalize(d, messages=1)
    assert json.loads((d / "manifest.json").read_text(encoding="utf-8"))["messages"] == 1 and [p.name for p in d.iterdir()] == ["manifest.json"]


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


def test_older_archives_still_open_and_export(data_dir, tmp_path):
    from unbubble.archive import Archive

    d = data_dir / "archives" / "20260101-000000-abcdef"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps({"id": d.name, "source": "iphone", "label": "Old", "created": 1, "status": "ready"}))
    con = sqlite3.connect(d / "archive.db")
    con.executescript(V1_SCHEMA)
    con.execute("INSERT INTO people VALUES (1, 'k', 'Ana', '[\"+15550001\"]', 1)")
    con.execute("INSERT INTO threads VALUES (1, 'p:k', 'Ana', 0, '[\"SMS\"]', '[1]', 3, 1, 1000, 3000, 'x', 0)")
    con.executemany("INSERT INTO messages VALUES (?,1,?,?,0,1,?,NULL,'SMS',?,NULL,NULL,NULL,?,?,?,0,NULL,NULL,?)", [
        (1, "A", 1000, "hello", "message", None, '[{"text":"helo","ts":1},{"text":"hello","ts":2}]', 0, 0),
        (2, "B", 2000, "still here", "unsent", "GONE", None, 1, 0),
        (3, "C", 3000, "pic", "message", "A", None, 0, 1)])
    con.execute("INSERT INTO attachments VALUES (1, 3, 'x', 'a.jpg', 'image/jpeg', NULL, 5, '/nope/a.jpg', 1, 0)")
    con.execute("INSERT INTO messages_fts(messages_fts) VALUES('rebuild')")
    con.commit()
    con.close()

    a = Archive(d.name)
    assert a.format_version == 1 and a.summary()["format_version"] == 1
    m = list(a.iter_thread(1))
    assert [x["guid"] for x in m] == ["A", "B", "C"]
    # Not recorded then: unknown, never guessed.
    for key in ("handle", "account", "line", "raw_text", "parts", "reply_to_part", "chat_guids"):
        assert m[0][key] is None, key
    assert m[1]["kind"] == "message" and m[1]["unsend"]["state"] == "part"  # its text was hidden before
    assert m[1]["reply_to_guid"] == "GONE" and m[2]["reply_to"]["text"] == "hello"
    assert m[2]["attachments"][0]["missing_reason"] is None
    assert a.messages(1, limit=2)["next_before"] and a.search("still") and a.locate(1, 2)["messages"]
    result = _export(a, tmp_path / "out", ["html", "pdf", "json", "csv"])
    assert not result.problems and (result.root / "PDF/Ana.pdf").exists()


def test_a_reply_in_an_older_archive_quotes_what_the_message_still_shows(data_dir):
    """Version 1 called a message unsent even when some of its text survived."""
    from unbubble.archive import Archive

    d = data_dir / "archives" / "20260101-000000-abcdef"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps({"id": d.name, "source": "iphone", "label": "Old", "created": 1, "status": "ready"}))
    con = sqlite3.connect(d / "archive.db")
    con.executescript(V1_SCHEMA)
    con.execute("INSERT INTO threads VALUES (1, 'p:k', 'Ana', 0, '[\"SMS\"]', '[]', 4, 0, 1000, 4000, 'x', 4)")
    con.executemany("INSERT INTO messages VALUES (?,1,?,?,1,NULL,?,NULL,'SMS',?,NULL,NULL,NULL,?,NULL,?,0,NULL,NULL,0)", [
        (1, "REST", 1000, "still here", "unsent", None, 1), (2, "GONE", 2000, None, "unsent", None, 1),
        (3, "TO-REST", 3000, "a", "message", "REST", 0), (4, "TO-GONE", 4000, "b", "message", "GONE", 0)])
    con.commit()
    con.close()
    a = Archive(d.name)
    m = {x["guid"]: x for x in a.iter_thread(1)}
    assert m["REST"]["kind"] == "message" and m["GONE"]["kind"] == "unsent"
    assert (m["TO-REST"]["reply_to"]["text"], m["TO-REST"]["reply_to"]["part_state"]) == ("still here", None)
    assert m["TO-GONE"]["reply_to"]["part_state"] == "message_unsent"
    a.close()


def test_screen_recordings_use_the_same_format(data_dir, tmp_path):
    """The archive a recording writes, without the video reading (which needs the OCR packages)."""
    from unbubble.archive import Archive
    from unbubble.recording import _write_db

    d = Archive.create("screen_recording", "Sam (screen recording)")
    meta = _write_db(d, {"title": "Sam", "is_group": False, "recorded_at": "2026-01-02T03:04", "messages": [
        {"text": "hi", "from_me": False, "sender": "Sam", "header": None},
        {"text": "hello", "from_me": True, "sender": "Me", "header": None}]})
    Archive.finalize(d, **meta)
    a = Archive(d.name)
    assert a.format_version == 3 and [m["text"] for m in a.messages(1)["messages"]] == ["hi", "hello"]
    assert a.search("hello", thread_id=1)
    result = _export(a, tmp_path / "out", ["html", "pdf", "json", "csv"])
    assert not result.problems


# ---- attachments -------------------------------------------------------------------------------


def test_missing_attachments_say_why(archive):
    m = _messages(archive)
    assert m["ATT-NO-PATH"]["attachments"][0]["missing_reason"] == "no_path"
    assert m["ATT-GONE"]["attachments"][0]["missing_reason"] == "not_received"
    assert m["EDIT-PARTS"]["attachments"][0]["missing_reason"] is None


def test_existence_checks_go_through_longpath(tmp_path, data_dir, monkeypatch):
    """On Windows only the extended form of a very long path is found."""
    from unbubble import windows_support

    hidden = tmp_path / "long"
    monkeypatch.setattr(windows_support, "longpath", lambda p: str(p).replace(f"{os.sep}MediaDomain{os.sep}", f"{os.sep}MediaStored{os.sep}"))
    real = make_fixture.build

    def build(fx, **kw):
        real(fx, **kw)
        os.rename(fx / "MediaDomain", fx / "MediaStored")

    monkeypatch.setattr(make_fixture, "build", build)
    a = _import(tmp_path)
    atts = {x["name"]: x for m in _messages(a, "Maya Okafor").values() for x in m["attachments"]}
    assert not atts["IMG_0413.jpeg"]["missing"] and atts["trip.MOV"]["missing"]
    found = a.attachment_path(atts["IMG_0413.jpeg"]["id"])
    assert found and found[0].exists()
    assert not hidden.exists()


def _attachment_states(root):
    states = {}
    for m in _viewer(root)[1]["Maya Okafor"] + _viewer(root)[1]["Priya Nair"]:
        for a in m.get("a", []):
            states[a["n"]] = (a["st"], bool(a.get("f")))
    return states


def test_three_attachment_states_in_every_format(archive, tmp_path, monkeypatch):
    from unbubble import exporters

    left_out = _export(archive, tmp_path / "a", ["html", "json", "csv"], include_attachments=False).root
    s = _attachment_states(left_out)
    assert s["IMG_0413.jpeg"] == ("left_out", False) and s["trip.MOV"] == ("not_on_device", False)
    assert _json(left_out, "Maya Okafor")

    real = exporters.shutil.copy2

    def copy(src, dst, **kw):
        if "IMG_0413" in str(src):
            raise PermissionError(13, "Permission denied")
        return real(src, dst, **kw)

    monkeypatch.setattr(exporters.shutil, "copy2", copy)
    result = _export(archive, tmp_path / "b", ["html", "json", "csv"])
    s = _attachment_states(result.root)
    assert s["IMG_0413.jpeg"] == ("copy_failed", False) and s["trip.MOV"] == ("not_on_device", False)
    assert s["IMG_0500.jpeg"] == ("copied", True)
    assert any(p.kind == "attachment" and "IMG_0413.jpeg" in p.what for p in result.problems)
    states = {a["name"]: a["state"] for m in _json(result.root, "Maya Okafor").values() for a in m["attachments"]}
    assert states["IMG_0413.jpeg"] == "copy_failed" and states["trip.MOV"] == "not_on_device"
    cells = " ".join(r["attachments"] for r in _csv(result.root).values())
    assert "IMG_0413.jpeg (couldn't be copied)" in cells and "trip.MOV (not on this device)" in cells


def test_icloud_is_never_given_as_the_cause():
    root = Path(__file__).resolve().parents[2]
    for path in [*(root / "helper/unbubble").rglob("*.py"), *(root / "helper/unbubble/exporters/viewer").glob("*.js"),
                 *(root / "web/src").rglob("*.ts*")]:
        assert "in iCloud" not in path.read_text(encoding="utf-8"), path


# ---- selection and folder ----------------------------------------------------------------------


def test_an_empty_selection_is_an_error(archive, tmp_path):
    from unbubble.exporters import SelectionError

    for bad in ([], [999_999], [_thread(archive)["id"], 999_999]):
        with pytest.raises(SelectionError):
            _export(archive, tmp_path / "out", ["json"], thread_ids=bad)
    assert not (tmp_path / "out").exists()
    one = _export(archive, tmp_path / "out", ["json"], thread_ids=[_thread(archive)["id"]]).root
    assert [p.name for p in (one / "Data/json").iterdir()] == ["Priya Nair.json"]
    everything = _export(archive, tmp_path / "out", ["json"]).root
    assert len(list((everything / "Data/json").iterdir())) == len(archive.threads())


def test_rpc_only_treats_an_absent_selection_as_all(archive, tmp_path):
    from unbubble import rpc

    async def run():
        sent = []

        async def send(msg):
            sent.append(msg)

        r = rpc.Rpc(send, "direct")
        try:
            base = {"archive_id": archive.id, "formats": ["json"], "destination": str(tmp_path / "out")}
            for i, bad in enumerate(([], None, [999_999], "all")):
                await r.handle({"id": i, "method": "export.start", "params": {**base, "thread_ids": bad}})
            await asyncio.sleep(0.05)
            assert [m["error"]["code"] for m in sent] == ["bad_selection"] * 4
            await r.handle({"id": 9, "method": "export.start", "params": base})
            await rpc.HUB.job
            await asyncio.sleep(0.05)
            saved = next(m["data"] for m in sent if m.get("event") == "export.saved")
            assert saved["problems"] == [] and len(list(Path(saved["path"], "Data/json").iterdir())) == 4
        finally:
            r.close()

    asyncio.run(run())


def test_what_the_website_receives_leaves_out_your_own_lines(archive):
    from unbubble import rpc

    async def run():
        async def send(_):
            pass

        r = rpc.Rpc(send, "direct")
        try:
            return await r.m_archive_thread_dump(archive.id, _thread(archive)["id"])
        finally:
            r.close()

    dump = asyncio.run(run())
    assert dump["messages"] and not any(k in m for m in dump["messages"] for k in ("account", "line", "chat_guids"))


def test_each_export_gets_its_own_folder(archive, tmp_path, monkeypatch):
    from unbubble import exporters

    monkeypatch.setattr(exporters.time, "strftime", lambda *a: "2026-01-02 03.04")
    roots = [_export(archive, tmp_path / "out", ["json"]).root for _ in range(3)]
    assert len(set(roots)) == 3
    (roots[0] / "mine.txt").write_text("kept")
    assert _export(archive, tmp_path / "out", ["json"]).root not in roots
    assert (roots[0] / "mine.txt").read_text() == "kept"


# ---- PDF ---------------------------------------------------------------------------------------


def test_long_message_continues_over_pages(archive, tmp_path):
    result = _export(archive, tmp_path / "out", ["pdf"])
    assert not result.problems
    pdf = result.root / "PDF/Priya Nair.pdf"
    assert _pdf_pages(pdf) >= 2
    text = _pdf_text(pdf)
    assert re.findall(r"word\d{4}", text) == make_fixture.LONG_MESSAGE.split()


def test_one_bad_conversation_does_not_stop_the_others(archive, tmp_path, monkeypatch):
    bad = _thread(archive, "Maya Okafor")["id"]
    from unbubble.archive import Archive

    real = Archive.iter_thread

    def broken(self, thread_id, chunk=2000):
        for i, m in enumerate(real(self, thread_id, chunk)):
            if thread_id == bad and i == 3:
                raise ValueError("synthetic failure")
            yield m

    monkeypatch.setattr(Archive, "iter_thread", broken)
    result = _export(archive, tmp_path / "out", ["html", "pdf", "json", "csv"])
    pdfs = [p.name for p in (result.root / "PDF").iterdir()]
    assert len(pdfs) == 3 and "Maya Okafor.pdf" not in pdfs and all(n.endswith(".pdf") for n in pdfs)
    assert len(list((result.root / "Data/json").iterdir())) == 3
    assert "Maya Okafor" not in {r["thread"] for r in _csv(result.root).values()}
    index, _ = _viewer(result.root)
    assert len(index["threads"]) == 3 and index["failed"] == ["Maya Okafor"]
    assert {(p.kind, p.format, p.what) for p in result.problems} == {
        ("conversation", f, "Maya Okafor") for f in ("html", "pdf", "json", "csv")}
    report = (result.root / "Export report.txt").read_text(encoding="utf-8")
    assert "Maya Okafor" in report and "synthetic failure" in report


def test_a_full_disk_stops_the_export(archive, tmp_path, monkeypatch):
    import errno

    from unbubble.exporters import pdf

    def full(*a, **kw):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(pdf, "_write_thread_pdf", full)
    with pytest.raises(OSError):
        _export(archive, tmp_path / "out", ["pdf"])


def test_pdf_draws_joined_emoji_whole_and_never_drops_anything():
    from unbubble.exporters.pdf import Fonts

    fonts = Fonts()
    # One picture for the family, the flag and the burning heart.
    for whole in ("👨\u200d👩\u200d👧", "🇺🇸", "❤\ufe0f\u200d🔥", "1\ufe0f\u20e3"):
        runs = fonts.runs(whole)
        assert sum(len(chars) for _, chars in runs) == 1, whole
        assert fonts.original(runs) == whole
    # The font has no skin tones: the tone follows as a patterned square, so tones stay distinct.
    light, dark = fonts.runs("👍🏻"), fonts.runs("👍🏿")
    assert light != dark and all(sum(len(c) for _, c in r) == 2 for r in (light, dark))
    # It draws a woman and a man at a laptop alike: show the parts, joined by a plus.
    woman, man = fonts.runs("👩\u200d💻"), fonts.runs("👨\u200d💻")
    assert woman != man and sum(len(c) for _, c in woman) == 3
    # Nothing covers this private character: a visible box that still knows what it stands for.
    unknown = fonts.runs("a\U000F1234b")
    assert fonts.original(unknown) == "a\U000F1234b" and fonts.substituted
    for text in ("👩🏽\u200d💻", "👨🏻\u200d🤝\u200d👨🏿", "\u200d👍", "👍\u200d", "🇺", "🏽", "plain", "日本語 ‼\ufe0f", "x\ufe0f"):
        assert fonts.original(fonts.runs(text)) == text, text


def test_pdf_text_can_be_copied_out_exactly(archive, tmp_path):
    text = _pdf_text(_export(archive, tmp_path / "out", ["pdf"]).root / "PDF/Priya Nair.pdf")
    assert "👨\u200d👩\u200d👧 👩🏽\u200d💻 👍🏽 👍🏿 🇺🇸 ❤\ufe0f\u200d🔥 done" in text
    assert "patterned square" in text  # the page explains the substitution


def test_pdf_shows_what_happened_to_a_message(archive, tmp_path):
    text = re.sub(r"\s+", " ", _pdf_text(_export(archive, tmp_path / "out", ["pdf"]).root / "PDF/Priya Nair.pdf"))
    for expected in ("[Location]", "[Poll]", "voted in a poll", "this part stays", "Part of this message was unsent",
                     "the unsend of this failed", "Replying to a message that isn't in this archive",
                     "first before", "last before / last middle", "from priya.nair@example.com",
                     "[clip.MOV — not on this device", "couldn't be decoded"):
        assert expected in text, expected


# ---- CSV and HTML ------------------------------------------------------------------------------


def test_csv_neutralises_formulas_and_json_does_not(archive, tmp_path):
    root = _export(archive, tmp_path / "out", ["json", "csv"]).root
    data, rows = _json(root), _csv(root)
    for i in range(5):
        original = data[f"FORMULA-{i}"]["raw_text"]
        assert original[0] in "=+-@\t"
        assert rows[f"FORMULA-{i}"]["text"][0] == "'"
    assert rows["FORMULA-0"]["text"] == "'" + data["FORMULA-0"]["text"]
    for name in ("messages.csv", "threads.csv"):
        with open(root / "Data" / name, newline="", encoding="utf-8-sig") as fh:
            assert not [c for row in csv.reader(fh) for c in row if c.lstrip()[:1] in tuple("=+-@")]


def test_csv_has_labels_addresses_and_history(archive, tmp_path):
    rows = _csv(_export(archive, tmp_path / "out", ["csv"]).root)
    assert rows["FINDMY"]["app"] == "Location" and rows["POLL"]["app"] == "Poll"
    assert rows["FROM-MAIL"]["sender_address"] == "priya.nair@example.com"
    assert rows["SENT-WORK"]["your_line"] == "'" + make_fixture.MY_WORK_NUMBER and rows["SENT-WORK"]["read_utc"]
    assert rows["REPLY-GONE"]["reply_to_guid"] == "GONE-0001"
    assert "last before" in rows["EDIT-PARTS"]["edit_history"] and rows["EDIT-PARTS"]["edited"] == "1"
    assert rows["UNSENT-PART"]["unsend_state"] == "part" and rows["UNSENT-PART"]["text"] == "this part stays"
    assert rows["UNSENT-ALL"]["unsend_state"] == "all" and rows["UNSEND-FAILED"]["unsend_state"] == "failed"
    assert (rows["UNSENT-ALL"]["unsent"], rows["UNSENT-PART"]["unsent"]) == ("1", "0")
    assert rows["UNDECODABLE"]["note"] and rows["EMPTY"]["note"]


def test_html_has_times_labels_and_notes(archive, tmp_path):
    root = _export(archive, tmp_path / "out", ["html"]).root
    _, threads = _viewer(root)
    m = threads["Priya Nair"]
    sent = next(x for x in m if x.get("x") == "sent from the work line")
    assert sent["rd"] and sent["dl"] and sent["rd"] > sent["dl"]
    partly = next(x for x in m if x.get("x") == "this part stays")
    assert partly["k"] == "message" and any("unsent" in n for n in partly["nt"])
    assert any("isn't in this archive" in n for x in m for n in x.get("nt", []))
    assert next(x for x in m if x.get("x") == "from my laptop")["ad"] == "from priya.nair@example.com"


def test_export_report_accounts_for_the_import(archive, tmp_path):
    root = _export(archive, tmp_path / "out", ["json"]).root
    report = (root / "Export report.txt").read_text(encoding="utf-8")
    assert "recently deleted" in report.lower() and "couldn't be decoded" in report
    source = json.loads((root / "Data/threads.json").read_text(encoding="utf-8"))
    assert source["source"]["format_version"] == 3 and source["accounting"]["skipped"]["recently_deleted"] == 1
