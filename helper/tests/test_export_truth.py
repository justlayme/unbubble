"""An export must never say something about a conversation that isn't so, nor hide that something is.

Every test builds a small synthetic phone. Run:  cd helper && pytest -q tests/test_export_truth.py
"""

from __future__ import annotations

import itertools
import json
import plistlib
import re
import sqlite3
import struct
import subprocess
import sys
import unicodedata
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import make_fixture  # noqa: E402
from make_fixture import SCHEMA, _jpeg_bytes, attributed_body, attributed_parts, ns  # noqa: E402
from test_export_foundation import _csv, _json, _pdf_text, _viewer, data_dir  # noqa: E402, F401

from unbubble.exporters.bidi import END_ISOLATE, ISOLATE  # noqa: E402

T = 1_710_000_000  # Saturday, March 9, 2024
JPEG = _jpeg_bytes((90, 120, 160))


class Phone:
    def __init__(self, root: Path) -> None:
        self.files = root / "files"
        self.files.mkdir(parents=True)
        self.db = root / "sms.db"
        self.con = sqlite3.connect(self.db)
        self.con.executescript(SCHEMA)
        self.contacts: list[tuple[str, str, list[str]]] = []
        self.clock = T

    def handle(self, address, service="iMessage"):
        return self.con.execute("INSERT INTO handle (id, service) VALUES (?,?)", (address, service)).lastrowid

    def chat(self, handles, name=None, identifier=None, group=None):
        group = len(handles) > 1 or name is not None if group is None else group
        if identifier is None and not group:
            identifier = self.con.execute("SELECT id FROM handle WHERE ROWID = ?", (handles[0],)).fetchone()[0]
        n = self.con.execute("SELECT COUNT(*) FROM chat").fetchone()[0]
        chat = self.con.execute("INSERT INTO chat (guid, chat_identifier, style, service_name, display_name) VALUES (?,?,?,?,?)",
                                (f"chat-{n}", identifier or f"chat{n}", 43 if group else 45, "iMessage", name)).lastrowid
        self.con.executemany("INSERT INTO chat_handle_join VALUES (?,?)", [(chat, h) for h in handles])
        return chat

    def add(self, chat, guid, text=None, handle=None, at=None, info=None, **kw):
        self.clock += 60
        cols = {"guid": guid, "text": text, "is_from_me": int(handle is None), "handle_id": handle or 0,
                "date": ns(at or self.clock), "service": "iMessage", "is_sent": int(handle is None), **kw}
        if info is not None:
            cols["message_summary_info"] = info if isinstance(info, bytes) else plistlib.dumps(info, fmt=plistlib.FMT_BINARY)
        row = self.con.execute(f"INSERT INTO message ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                               list(cols.values())).lastrowid
        self.con.execute("INSERT INTO chat_message_join VALUES (?,?,0)", (chat, row))
        return row

    def attach(self, row, name, data=JPEG, mime="image/jpeg", hidden=0, guid=None):
        n = self.con.execute("SELECT COUNT(*) FROM attachment").fetchone()[0]
        (self.files / str(n)).write_bytes(data)
        a = self.con.execute("INSERT INTO attachment (guid, filename, mime_type, transfer_name, total_bytes, hide_attachment)"
                             " VALUES (?,?,?,?,?,?)", (guid or f"ATT-{n}", str(n), mime, name, len(data), hidden)).lastrowid
        self.con.execute("INSERT INTO message_attachment_join VALUES (?,?)", (row, a))

    def read(self):
        from unbubble.archive import Archive
        from unbubble.contacts import ContactBook
        from unbubble.normalize import normalize

        self.con.commit()
        book = ContactBook()
        for contact in self.contacts:
            book.add(*contact)
        d = Archive.create("import", "test", {"device_name": "Test iPhone"})
        result = normalize(self.db, d / "archive.db", book, lambda f: self.files / f, source_label="test")
        Archive.finalize(d, threads=result.threads)
        return Archive(d.name)


@pytest.fixture()
def phone(tmp_path, data_dir):  # noqa: F811
    return Phone(tmp_path / "phone")


@pytest.fixture()
def alex(phone):
    """A phone with one contact, Alex Kim: .h is the handle and .c the chat."""
    phone.h = phone.handle("+13125550111")
    phone.c = phone.chat([phone.h])
    phone.contacts.append(("1", "Alex Kim", ["(312) 555-0111"]))
    return phone


ALL = ["json", "csv", "html", "pdf"]


def export_all(phone, tmp_path, title=None, formats=ALL, **kw):
    from unbubble.exporters import export

    archive = phone.read()
    result = export(archive, tmp_path / "out", make_fixture.options(formats, **kw))
    root = result.root
    title = title or archive.threads()[0]["title"]
    out = SimpleNamespace(archive=archive, result=result, root=root, title=title,
                          report=(root / "Export report.txt").read_text(encoding="utf-8"))
    if "json" in formats:
        out.json = _json(root, title)
    if "csv" in formats:
        out.csv = _csv(root)
    if "html" in formats:
        out.html = _viewer(root)[1][title]
    return out


def pdf_words(out, title=None):
    return re.sub(r"\s+", " ", _pdf_text(out.root / f"PDF/{title or out.title}.pdf"))


def html_with(out, text):
    return next(m for m in out.html if text in (m.get("x") or "") + (m.get("y") or ""))


# ---- file names --------------------------------------------------------------------------------


def _titles_survive(phone, tmp_path, titles):
    for n, title in enumerate(titles):
        a, b = phone.handle(f"+1312555{n:04d}"), phone.handle(f"+1313555{n:04d}")
        phone.add(phone.chat([a, b], name=title), f"M{n}", f"words {n}", handle=a)
    from unbubble.exporters import export

    result = export(phone.read(), tmp_path / "out", make_fixture.options(["json", "pdf"]))
    out = SimpleNamespace(root=result.root)
    assert not result.problems
    index = json.loads((out.root / "Data/threads.json").read_text(encoding="utf-8"))["threads"]
    files = {p.name for p in (out.root / "Data/json").iterdir()}
    assert len(index) == len(files) == len(titles) == len(list((out.root / "PDF").iterdir()))
    for entry in index:
        messages = json.loads((out.root / "Data" / entry["file"]).read_text(encoding="utf-8"))
        assert messages["thread"]["title"] == entry["title"]


@pytest.mark.parametrize("order", sorted(set(itertools.permutations(["Family", "Family", "Family (2)"]))))
def test_a_numbered_name_never_takes_a_real_title(phone, tmp_path, order):
    _titles_survive(phone, tmp_path, order)


def test_titles_that_macos_or_windows_treat_as_one_file(phone, tmp_path):
    nfc, nfd = unicodedata.normalize("NFC", "José"), unicodedata.normalize("NFD", "José")
    assert nfc != nfd
    _titles_survive(phone, tmp_path, [nfc, nfd, "JOSÉ", "Straße", "STRASSE", "a/b", "ab", "x" * 70, "x" * 65])


def test_an_exported_file_is_never_replaced(phone, tmp_path, monkeypatch):
    from unbubble import exporters

    monkeypatch.setattr(exporters, "_unique_names", lambda threads, on_disk: {t["id"]: "Same" for t in threads})
    for n in range(2):
        a, b = phone.handle(f"+1312555{n:04d}"), phone.handle(f"+1313555{n:04d}")
        phone.add(phone.chat([a, b], name=f"Group {n}"), f"M{n}", f"words {n}", handle=a)
    result = exporters.export(phone.read(), tmp_path / "out", make_fixture.options(["json", "pdf"]))
    assert {(p.format, "already written" in p.reason) for p in result.problems} == {("json", True), ("pdf", True)}
    assert [p.name for p in (result.root / "PDF").iterdir()] == ["Same.pdf"]


# ---- what was sent, and where ------------------------------------------------------------------


def test_failed_and_scheduled_messages_are_not_shown_as_sent(alex, tmp_path):
    alex.add(alex.c, "OK", "this went out")
    alex.add(alex.c, "FAILED", "never delivered", error=22, is_sent=0)
    alex.add(alex.c, "PARTLY", "error but delivered", error=22, is_delivered=1)
    alex.add(alex.c, "PENDING", "no mark at all", is_sent=0)
    alex.add(alex.c, "LATER", "happy birthday", at=T + 86400 * 2000, is_sent=0, schedule_type=2, schedule_state=1)
    alex.add(alex.c, "WAS-LATER", "scheduled and sent", schedule_type=2, schedule_state=3)
    out = export_all(alex, tmp_path)
    states = {"OK": None, "FAILED": "failed", "PARTLY": "failed_but_delivered", "PENDING": "unconfirmed",
              "LATER": "scheduled", "WAS-LATER": None}
    assert {g: m["send_state"] for g, m in out.json.items()} == states
    assert {g: r["send_state"] or None for g, r in out.csv.items()} == states
    assert out.json["FAILED"]["send"]["error"] == 22 and "Not delivered" in out.csv["FAILED"]["note"]
    assert "Scheduled" in out.csv["LATER"]["note"] and any("Scheduled" in n for n in html_with(out, "happy")["nt"])
    assert not out.csv["OK"]["note"] and not out.csv["WAS-LATER"]["note"]
    assert "weren't delivered: 1" in out.report and "not sent yet: 1" in out.report
    t = out.archive.threads()[0]
    assert t["last_ts"] == max(m["ts"] for g, m in out.json.items() if g != "LATER") and t["from_me_count"] == 4
    assert {y["year"] for y in out.archive.summary()["per_year"]} == {"2024"}
    text = pdf_words(out)
    assert "Not delivered" in text and "Scheduled with Send Later" in text
    assert "Period March 9, 2024 Source" in text


def test_a_merged_conversation_says_which_address(phone, tmp_path):
    number, mail = phone.handle("+16175550123"), phone.handle("priya@example.com")
    by_phone, by_mail = phone.chat([number]), phone.chat([mail])
    phone.contacts.append(("1", "Priya Nair", ["+16175550123", "Priya@Example.com"]))
    phone.add(by_phone, "IN", "hello", handle=number)
    phone.add(by_mail, "OUT-MAIL", "to the email")
    phone.add(by_phone, "OUT-PHONE", "to the phone")
    out = export_all(phone, tmp_path)
    assert {g: m["sent_to"] for g, m in out.json.items()} == {
        "IN": None, "OUT-MAIL": "priya@example.com", "OUT-PHONE": "+16175550123"}
    assert out.csv["OUT-MAIL"]["sent_to"] == "priya@example.com" and out.csv["IN"]["sent_to"] == ""
    assert [m["ad"] for m in out.html] == ["from +16175550123", "to priya@example.com", "to +16175550123"]
    text = pdf_words(out)
    for expected in ("from +16175550123", "to priya@example.com", "to +16175550123"):
        assert expected in text


def test_one_address_is_not_repeated_on_every_message(alex, tmp_path):
    alex.add(alex.c, "IN", "hi", handle=alex.h)
    alex.add(alex.c, "OUT", "hello")
    out = export_all(alex, tmp_path)
    assert out.json["OUT"]["sent_to"] == "+13125550111" and not any("ad" in m for m in out.html)


# ---- edits -------------------------------------------------------------------------------------


def _versions(*texts):
    return {"ec": {"0": [{"d": ns(T + n), "t": t if isinstance(t, bytes) else attributed_body(t)} for n, t in enumerate(texts)]}}


def test_an_edit_always_shows(alex, tmp_path):
    edited = {"handle": alex.h, "date_edited": ns(T + 300)}
    alex.add(alex.c, "NO-RECORD", "changed words", **edited)
    alex.add(alex.c, "DAMAGED", "changed again", info=b"not a plist", **edited)
    alex.add(alex.c, "ONE-OLD", "new wording", info=_versions("old wording"), **edited)
    alex.add(alex.c, "ONE-SAME", "same wording", info=_versions("same wording"), **edited)
    alex.add(alex.c, "TWO", "second try", info=_versions("first try", "second try"), **edited)
    alex.add(alex.c, "NEVER", "not edited", handle=alex.h)
    # Messages sets the edit date for an unsend as well. That isn't an edit.
    alex.add(alex.c, "UNSENT-REST", "what is left", info={"rp": [1]}, **edited)
    out = export_all(alex, tmp_path)
    for guid in ("NO-RECORD", "DAMAGED", "ONE-OLD", "ONE-SAME", "TWO"):
        assert out.json[guid]["edited"] and out.json[guid]["edited_ts"] == (T + 300) * 1000, guid
        assert out.csv[guid]["edited"] == "1" and out.csv[guid]["edited_utc"] == "2024-03-09T16:05:00Z", guid
        assert html_with(out, out.json[guid]["text"])["et"]
    for guid in ("NEVER", "UNSENT-REST"):
        assert not out.json[guid]["edited"] and not any("Edited" in n for n in out.json[guid]["notes"]), guid
    assert out.json["NO-RECORD"]["notes"] == out.json["ONE-SAME"]["notes"] == ["Edited, but the earlier wording isn't stored"]
    assert out.json["DAMAGED"]["notes"] == ["Edited, but the edit record couldn't be read"]
    assert not out.json["ONE-OLD"]["notes"] and not out.json["TWO"]["notes"]
    text = pdf_words(out)
    assert "earlier versions: old wording" in text and "earlier versions: first try" in text
    assert "earlier versions: same" not in text and "first try / second" not in text


def test_an_edit_whose_record_lacks_the_newest_wording_of_a_part(alex, tmp_path):
    body = attributed_parts([(0, "part one now", None), (1, "part two", None)])
    alex.add(alex.c, "PARTS", None, handle=alex.h, attributedBody=body, date_edited=ns(T + 300), info=_versions("part one before"))
    out = export_all(alex, tmp_path, formats=["json", "pdf"])
    assert "earlier versions: part one before" in pdf_words(out)
    assert out.json["PARTS"]["parts"][0]["state"] == "edited"


@pytest.mark.parametrize("info, whole", [
    ({}, True), ({"ec": {}, "rp": [], "rdfp": []}, True), ({"rp": [1]}, True),
    ({"ec": "damaged"}, False), ({"ec": []}, False), ({"ec": {"0": ["damaged"]}}, False), ({"ec": {"\u00b2": []}}, False),
    ({"rp": "damaged"}, False), ({"rp": 1}, False), ({"rp": ["x"]}, False), ({"rp": ["\u00b2"]}, False), ({"rdfp": "damaged"}, False)])
def test_a_history_that_cant_be_understood_is_said_to_be_unreadable(alex, info, whole):
    alex.add(alex.c, "M", "words", handle=alex.h, info=info)
    a = alex.read()
    (m,) = a.iter_thread(1)
    assert m["text"] == "words" and m["edit_record"] == (None if whole else "unreadable")
    counted = a.summary()["stats"]["accounting"]["unreadable"]
    assert counted.get("edit_history", 0) == (not whole)


# ---- system lines ------------------------------------------------------------------------------


@pytest.mark.parametrize("columns, event, expected", [
    ({"item_type": 1, "group_action_type": 7}, "unknown", "Conversation update of a kind this app doesn't know (type 1, action 7)"),
    ({"item_type": 3, "group_action_type": 0}, "member_left", "Alex Kim left the conversation"),
    ({"item_type": 3, "group_action_type": 1}, "photo_changed", "Alex Kim changed the group photo"),
    ({"item_type": 3, "group_action_type": 2}, "photo_removed", "Alex Kim removed the group photo"),
    ({"item_type": 3, "group_action_type": 4}, "background_changed", "Alex Kim changed the conversation background"),
    ({"item_type": 3, "group_action_type": 6}, "background_removed", "Alex Kim removed the conversation background"),
    ({"item_type": 3, "group_action_type": 9}, "unknown", "Conversation update of a kind this app doesn't know (type 3, action 9)"),
    ({"item_type": 4, "share_status": 0}, "location_started", "Alex Kim started sharing a location"),
    ({"item_type": 4, "share_status": 1}, "location_stopped", "Alex Kim stopped sharing a location"),
    ({"item_type": 4, "share_status": 1, "share_direction": 1}, "location_stopped", "Location sharing stopped (Alex Kim)"),
    ({"item_type": 4, "share_status": 8}, "location_sharing", "Location sharing changed (Alex Kim)"),
    ({"item_type": 42}, "unknown", "Conversation update of a kind this app doesn't know (type 42, action 0)"),
])
def test_system_lines_only_say_what_the_codes_mean(alex, tmp_path, columns, event, expected):
    alex.add(alex.c, "EVENT", None, handle=alex.h, **columns)
    out = export_all(alex, tmp_path, formats=["json", "csv", "html"])
    assert out.json["EVENT"]["system_text"] == out.csv["EVENT"]["text"] == out.html[0]["y"] == expected
    assert out.json["EVENT"]["event"] == out.csv["EVENT"]["event"] == event
    assert {k: v for k, v in out.json["EVENT"]["item"].items() if k in columns} == columns
    assert ("doesn't know: 1" in out.report) == (event == "unknown")


# ---- nothing to read ---------------------------------------------------------------------------


def test_nothing_to_read_gives_the_real_reason(alex, tmp_path):
    lost = alex.add(alex.c, "LOST", "\ufffc", handle=alex.h)
    alex.con.execute("INSERT INTO message_attachment_join VALUES (?, 999)", (lost,))
    lost = alex.add(alex.c, "LOST-TEXT", "look at this", handle=alex.h)
    alex.con.executemany("INSERT INTO message_attachment_join VALUES (?,?)", [(lost, 998), (lost, 997)])
    alex.add(alex.c, "NO-JOIN", "\ufffc", handle=alex.h)
    alex.attach(alex.add(alex.c, "HIDDEN", None, handle=alex.h), "x.pdf", b"%PDF-", "application/pdf", hidden=1)
    alex.attach(alex.add(alex.c, "LINK", "https://example.com", handle=alex.h,
                         balloon_bundle_id="com.apple.messages.URLBalloonProvider"),
                "A1.pluginPayloadAttachment", b"x", None, hidden=1)
    alex.add(alex.c, "SPACE", "   ", handle=alex.h)
    alex.add(alex.c, "EMPTY", None, handle=alex.h)
    out = export_all(alex, tmp_path)
    expected = {"LOST": "An attachment's record is missing from Messages",
                "LOST-TEXT": "The records of 2 attachments are missing from Messages",
                "NO-JOIN": "An attachment's record is missing from Messages",
                "HIDDEN": "Has an attachment that Messages hides (x.pdf)", "LINK": "", "SPACE": "Contains only spaces",
                "EMPTY": "Messages stored no text or attachment for this message"}
    assert {g: r["note"] for g, r in out.csv.items()} == expected
    assert {g: "; ".join(m["notes"]) for g, m in out.json.items()} == expected
    assert "record is missing from Messages: 4" in out.report and "Messages itself hides, such as the data of link previews: 2" in out.report
    assert "nothing but spaces: 1" in out.report and "no text or attachment stored: 1" in out.report
    text = pdf_words(out)
    assert all(f"[{note}]" in text for note in expected.values() if note)


# ---- replies -----------------------------------------------------------------------------------


def test_a_reply_never_quotes_words_it_did_not_answer(alex, tmp_path):
    def reply(guid, to, part):
        alex.add(alex.c, guid, f"answer {guid}", thread_originator_guid=to, thread_originator_part=f"{part}:0:5")

    alex.add(alex.c, "PARTLY", None, handle=alex.h, attributedBody=attributed_body("surviving words"),
             date_retracted=ns(T + 90), info={"rp": [1]})
    alex.add(alex.c, "GONE", None, handle=alex.h, date_retracted=ns(T + 90), info={"rp": [0]})
    three = attributed_parts([(0, "above", None), (1, "\ufffc", "PIC"), (2, "below", None)])
    alex.attach(alex.add(alex.c, "THREE", None, handle=alex.h, attributedBody=three), "IMG_1.jpeg", guid="PIC")
    alex.add(alex.c, "PLAIN", "one part", handle=alex.h)
    alex.attach(alex.add(alex.c, "UNDIVIDED", "above \ufffc below", handle=alex.h), "IMG_2.jpeg")
    cases = {"R1": ("PARTLY", 1, "[a part that was unsent]"), "R2": ("PARTLY", 0, "surviving words"),
             "R3": ("PARTLY", 7, "[a part that isn't available]"), "R4": ("GONE", 0, "[a message that was unsent]"),
             "R5": ("THREE", 1, "Attachment: IMG_1.jpeg"), "R6": ("THREE", 2, "below"), "R7": ("PLAIN", 0, "one part"),
             "R8": ("PLAIN", 3, "[a part that isn't available]"), "R9": ("UNDIVIDED", 0, "[a part that isn't available]")}
    for guid, (to, part, _) in cases.items():
        reply(guid, to, part)
    out = export_all(alex, tmp_path)
    assert {g: out.json[g]["reply_to"]["text"] for g in cases} == {g: c[2] for g, c in cases.items()}
    assert {g: out.csv[g]["reply_to"] for g in cases} == {g: c[2] for g, c in cases.items()}
    assert out.csv["R1"]["note"] == "Replying to a part of a message that was unsent"
    assert "isn't available" in out.csv["R3"]["note"] and not out.csv["R5"]["note"]
    assert "Replying to Alex Kim: [a part that was unsent]" in pdf_words(out)


# ---- text --------------------------------------------------------------------------------------


def test_every_kind_of_content_is_in_every_format(alex, tmp_path):
    first = alex.add(alex.c, "FULL", "BODY-WORDS", handle=alex.h, subject="SUBJECT-WORDS",
                     expressive_send_style_id="com.apple.messages.effect.CKConfettiEffect",
                     balloon_bundle_id="com.example:EXTENSIONNAME", info=_versions("OLDER-WORDS", "BODY-WORDS"),
                     date_edited=ns(T + 90))
    alex.attach(first, "FILENAME.bin", b"\1\2", "application/octet-stream")
    alex.add(alex.c, "SUBJECT", None, handle=alex.h, subject="ONLY-SUBJECT")
    alex.add(alex.c, "REPLY", "ANSWER-WORDS", thread_originator_guid="FULL", thread_originator_part="0:0:3")
    alex.add(alex.c, "REACT", "Reacted", associated_message_guid="p:0/FULL", associated_message_type=2006,
             associated_message_emoji="QQ")
    alex.add(alex.c, "NAMED", None, item_type=2, group_title="GROUP-TITLE")
    out = export_all(alex, tmp_path, title="GROUP-TITLE")
    rows = {g: " ".join(r.values()) for g, r in out.csv.items()}
    formats = {"json": json.dumps(list(out.json.values())), "csv": " ".join(rows.values()), "html": json.dumps(out.html),
               "pdf": pdf_words(out)}
    for name, text in formats.items():
        for words in ("BODY-WORDS", "SUBJECT-WORDS", "ONLY-SUBJECT", "OLDER-WORDS", "FILENAME.bin", "ANSWER-WORDS",
                      "Confetti", "EXTENSIONNAME", "QQ", "GROUP-TITLE"):
            assert words in text, (name, words)
    assert out.csv["SUBJECT"]["subject"] == "ONLY-SUBJECT"


def test_replacement_characters_somebody_received_are_kept(alex, tmp_path):
    alex.add(alex.c, "GARBLED", "I\ufffdm here, it\ufffds fine", handle=alex.h)
    alex.add(alex.c, "ONLY", "\ufffd", handle=alex.h)
    alex.add(alex.c, "APP", "\ufffd", handle=alex.h, balloon_bundle_id="com.example:Game")
    bad = attributed_body("cafe X").replace(b"cafe X", b"caf\xe9 X")
    alex.add(alex.c, "EDITED", "cafe Y", handle=alex.h, date_edited=ns(T + 90), info=_versions(bad, "cafe Y"))
    out = export_all(alex, tmp_path)
    for g, text in (("GARBLED", "I\ufffdm here, it\ufffds fine"), ("ONLY", "\ufffd")):
        assert out.json[g]["text"] == out.csv[g]["text"] == text and any(m.get("x") == text for m in out.html)
    assert out.json["APP"]["text"] is None and out.json["APP"]["app"] == "Game"
    first, last = out.json["EDITED"]["edits"]
    assert first["text"] == "caf\ufffd X" and first["damaged"] and "damaged" not in last
    assert "caf\ufffd X" in out.csv["EDITED"]["edit_history"] and "damaged" in out.csv["EDITED"]["note"]
    assert "Wordings of edited messages with damaged characters: 1" in out.report
    assert re.search("I.m here, it.s fine", pdf_words(out))  # PDF readers have their own sign for U+FFFD


# ---- people ------------------------------------------------------------------------------------


def test_two_people_with_one_name_stay_apart(phone, tmp_path):
    one, two, sam = (phone.handle(a) for a in ("+13125550131", "+13125550132", "+13125550133"))
    phone.contacts += [("1", "Alex Kim", ["+13125550131"]), ("2", "Alex Kim", ["+13125550132"]), ("3", "Sam", ["+13125550133"])]
    c = phone.chat([one, two, sam], name="Team")
    phone.add(c, "A1", "from alex one", handle=one)
    phone.add(c, "A2", "from alex two", handle=two)
    phone.add(c, "S", "from sam", handle=sam, thread_originator_guid="A2", thread_originator_part="0:0:3")
    phone.add(c, "L", "Loved", handle=two, associated_message_guid="p:0/S", associated_message_type=2000)
    phone.add(c, "LEFT", None, handle=two, item_type=3)
    out = export_all(phone, tmp_path)
    first, second = "Alex Kim (+13125550131)", "Alex Kim (+13125550132)"
    assert (out.csv["A1"]["sender"], out.csv["A2"]["sender"], out.csv["S"]["sender"]) == (first, second, "Sam")
    assert second in out.csv["S"]["reactions"] and out.csv["LEFT"]["text"] == f"{second} left the conversation"
    assert (out.json["A1"]["sender"], out.json["A1"]["sender_label"]) == ("Alex Kim", first)
    assert [m["s"] for m in out.html[:3]] == [first, second, "Sam"] and out.html[0]["i"] != out.html[1]["i"]
    assert out.html[2]["r"]["s"] == second and out.html[2]["re"][0]["s"] == second
    text = pdf_words(out)
    assert text.count(first) == 1 and f"Replying to {second}" in text and f"❤\ufe0f {second}" in text


def test_text_sender_names_with_the_same_digits_are_different_senders(phone, tmp_path):
    for name in ("BANK24", "SHOP24"):
        h = phone.handle(name, "SMS")
        phone.add(phone.chat([h]), name, f"{name} says hi", handle=h)
    out = export_all(phone, tmp_path, formats=["csv"], title="BANK24")
    assert {t["title"] for t in out.archive.threads()} == {"BANK24", "SHOP24"}
    assert out.csv["SHOP24"]["sender"] == "SHOP24"


def test_addresses_are_matched_without_guessing():
    pytest.importorskip("phonenumbers")
    from unbubble.contacts import ContactBook
    from unbubble.util import address_key

    same = ["+13125550111", "(312) 555-0111", "1-312-555-0111", "+1 312.555.0111", "\u202a+1 (312) 555\u20110111\u202c",
            "+13125550111(smsfp)"]
    assert {address_key(a) for a in same} == {"+13125550111"}
    assert address_key("+443125550111") != address_key("+13125550111")  # the last ten digits agree
    assert address_key("Bank24") == address_key("BANK24") != address_key("24")
    assert address_key("+44 (0)7700 900123") == address_key("+447700900123")

    book = ContactBook()
    book.add("1", "Maya", ["(415) 555-0142"])
    book.add("2", "Nils", ["+46 70 123 45 67"])
    book.add("3", "Shop", ["BANK24"])
    book.add("4", "Ana", ["020 7946 0958"])
    book.add("5", "Ben", ["1 207 946 0958"])
    book.add("6", "Cy", ["+1 212 555 0199"])
    assert book.lookup("+14155550142").name == "Maya"
    assert book.lookup("+46701234567").name == "Nils" and book.lookup("bank24").name == "Shop"
    assert book.lookup("SHOP24") is None and book.lookup("24") is None
    assert book.lookup("+442079460958") is None  # Ana's or Ben's: both end alike
    assert book.lookup("+442125550199") is None  # another country than the saved number
    assert len(book) == 6


# ---- attachments -------------------------------------------------------------------------------


def test_contacts_that_cant_be_opened_are_explained_without_the_folder(tmp_path, monkeypatch):
    """The remark goes into the evidence record, which can be asked to leave folders out."""
    from unbubble import provenance
    from unbubble.contacts import ContactBook

    path = tmp_path / "AddressBook.sqlitedb"
    path.write_bytes(b"x")

    def refuse(db, role):
        raise PermissionError(13, "Permission denied", str(db))

    monkeypatch.setattr(provenance, "database", refuse)
    note = ContactBook.from_ios(path).sources[0].note
    assert note == "It couldn't be read, so its names are missing: Permission denied"


def _images(path: Path) -> int:
    return len(re.findall(rb"/Subtype\s*/Image", path.read_bytes()))


def test_photos_left_out_stay_out_of_the_pdf(alex, tmp_path, monkeypatch):
    from unbubble import exporters

    alex.attach(alex.add(alex.c, "PHOTO", None, handle=alex.h), "IMG_1.jpeg")
    out = export_all(alex, tmp_path / "a", formats=["pdf"], include_attachments=False)
    pdf = out.root / "PDF/Alex Kim.pdf"
    assert _images(pdf) == 0 and "1 left out of this export by choice" in out.report
    assert _images(export_all(alex, tmp_path / "b", formats=["pdf"]).root / "PDF/Alex Kim.pdf") == 1

    def fail(*a, **kw):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(exporters.shutil, "copy2", fail)
    failed = export_all(alex, tmp_path / "c", formats=["pdf"])
    assert _images(failed.root / "PDF/Alex Kim.pdf") == 1
    assert "[IMG_1.jpeg — left out of this export by choice]" in pdf_words(out)
    assert "couldn't be copied" in pdf_words(failed)


def test_paths_with_special_characters_are_valid_links(phone, tmp_path):
    from urllib.parse import unquote, urlsplit

    a, b = phone.handle("+13125550111"), phone.handle("+13125550112")
    c = phone.chat([a, b], name="50% off #1? & more")
    row = phone.add(c, "PHOTOS", None, handle=a)
    for name in ("Photo #1.jpg", "50%25.jpg", "what?.jpg", "ok é.jpg", "x.heic"):
        phone.attach(row, name, mime="image/heic" if name.endswith("heic") else "image/jpeg")
    out = export_all(phone, tmp_path, formats=["html"], title="50% off #1? & more")
    links = [a[k] for m in out.html for a in m["a"] for k in ("f", "p") if a.get(k)]
    assert len(links) == 6  # the .heic has a preview as well
    for link in links:
        parts = urlsplit(link)
        assert not parts.fragment and not parts.query and not parts.scheme and (out.root / unquote(parts.path)).is_file(), link


ACTIVE = [("Invoice.html", "text/html", b"<script>1</script>"), ("logo.svg", "image/svg+xml", b"<svg xmlns='x'/>"),
          ("page.MHT", None, b"MIME-Version: 1.0"), ("feed.xml", "text/xml", b"<a/>"), ("photo.jpeg", "text/html", b"x"),
          ("noext", None, b"\xef\xbb\xbf \n<!DOCTYPE html><html>"), ("data.weird", None, "\ufeff<html>".encode("utf-16-le")),
          ("n" * 150 + ".html", None, b"x")]


def test_files_a_browser_would_run_are_made_inert(alex, tmp_path):
    row = alex.add(alex.c, "FILES", None, handle=alex.h)
    for name, mime, data in ACTIVE:
        alex.attach(row, name, data, mime)
    plain = [("a.txt", "text/plain", b"<html>"), ("b.pdf", "application/pdf", b"%PDF-1"), ("c.jpeg", "image/jpeg", JPEG),
             ("d.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", b"PK\3\4"),
             ("long " * 40 + ".pdf", None, b"%PDF-1")]
    for name, mime, data in plain:
        alex.attach(row, name, data, mime)
    out = export_all(alex, tmp_path)
    files = [p for p in (out.root / "Attachments").rglob("*") if p.is_file()]
    assert len(files) == len(ACTIVE) + len(plain)
    assert sorted({p.suffix for p in files}) == [".docx", ".jpeg", ".pdf", ".txt"]
    by_name = {a["name"]: a for a in out.json["FILES"]["attachments"]}
    for name, _, data in ACTIVE:
        a = by_name[name]
        assert a["saved_as_text"] and a["file"].endswith(".txt") and (out.root / a["file"]).read_bytes() == data, name
    assert not any(by_name[n]["saved_as_text"] for n, _, _ in plain)
    shown = {a["n"]: a for a in out.html[0]["a"]}
    assert all("f" not in shown[n] and "saved as text" in shown[n]["lb"] for n, _, _ in ACTIVE)
    assert all(shown[n]["f"] for n, _, _ in plain)
    assert f"{len(ACTIVE)} of the copied files are web pages" in out.report
    assert "Content-Security-Policy" in (out.root / "Open Messages.html").read_text(encoding="utf-8")


# ---- damaged message bodies --------------------------------------------------------------------


def _circular_class() -> bytes:
    """A body in which NSObject's superclass is NSObject itself."""
    body = attributed_body("cycle ok 20")
    at = body.index(b"NSObject") + len(b"NSObject") + 1
    assert body[at] == 0x85
    # The object table then holds: the root, NSAttributedString, NSObject.
    return body[:at] + bytes([0x92 + 2]) + body[at + 1:]


def _nested_arrays(n: int, count: int = 1) -> bytes:
    kind = (f"[{count}" * n + "i" + "]" * n).encode()
    return b"\x04\x0bstreamtyped\x81\xe8\x03\x84\x81" + struct.pack("<H", len(kind)) + kind + b"\1" * 50


def test_one_damaged_body_never_stops_the_import(alex, tmp_path):
    bodies = {"CYCLE": _circular_class(), "DEEP": _nested_arrays(3000), "WIDE": _nested_arrays(8, 40),
              "HUGE": b"\x04\x0bstreamtyped\x81\xe8\x03\x84\x10[4000000000{}]xx"}
    for guid, body in bodies.items():
        alex.add(alex.c, guid, f"text of {guid}", handle=alex.h, attributedBody=body)
        alex.add(alex.c, guid + "-ONLY", None, handle=alex.h, attributedBody=body)
    m = {x["guid"]: x for x in alex.read().iter_thread(1)}
    assert len(m) == 2 * len(bodies) and all(m[g]["text"] == f"text of {g}" for g in bodies)
    assert m["DEEP-ONLY"]["notice"] == "undecodable" and m["CYCLE-ONLY"]["text"] == "cycle ok 20"


def test_absurd_lengths_are_refused_at_the_first():
    """In a process of its own, because a product of that many numbers can't be interrupted."""
    code = "from unbubble.typedstream_text import _library_text; assert _library_text(b'[999999999999' * 400_000) is None"
    subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).parent.parent, timeout=30, check=True)


def test_random_damage_to_bodies_ends_quickly():
    """Runs in its own process, so that a hang fails this test instead of stopping the suite."""
    code = (
        "import random, sys\n"
        f"sys.path.insert(0, {str(Path(__file__).parent)!r})\n"
        "from make_fixture import attributed_body, attributed_parts\n"
        "from unbubble.typedstream_text import decode_parts, read_message_text\n"
        "r = random.Random(20261224)\n"
        "good = [attributed_body('hello there'), attributed_parts([(0, 'one', None), (1, '\\ufffc', 'ATT'), (2, 'two', None)])]\n"
        "for n in range(20000):\n"
        "    b = bytearray(r.choice(good))\n"
        "    for _ in range(r.randint(1, 3)):\n"
        "        at = r.randrange(16, len(b))\n"
        "        b[at] = r.choice([r.randrange(256), r.randrange(0x80, 0xa8)])\n"
        "    decode_parts(bytes(b)); read_message_text(None, bytes(b))\n"
        "print('done')\n")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120,
                          cwd=Path(__file__).resolve().parents[1])
    assert done.stdout.strip() == "done", done.stderr[-2000:]


# ---- right-to-left and other writing in the PDF ------------------------------------------------


@pytest.mark.parametrize("text, drawn", [
    ("שלום", "םולש"),
    ("hi שלום you", "hi םולש you"),
    ("שלום 123 abc", "abc 123 םולש"),
    ("מחיר: 45.50 (מבצע)!", "!(עצבמ) 45.50 :ריחמ"),
    ("a (שלום) b", "a (םולש) b"),
    ("call שלום, מחר", "call רחמ ,םולש"),
    (f"{ISOLATE}שלום{END_ISOLATE}: {ISOLATE}מחר{END_ISOLATE}", "םולש: רחמ"),
])
def test_bidi_order(text, drawn):
    """`levels` was also compared with Chrome on 3,000 random strings; these are the plain cases."""
    from unbubble.exporters import bidi

    base = 0 if bidi.ISOLATE in text else bidi.base_level(text)
    levels = bidi.levels(text, base)
    out = [bidi.mirrored(text[i]) if levels[i] % 2 else text[i] for i in bidi.visual_order(levels, len(text), base)]
    assert "".join(c for c in out if c not in (bidi.ISOLATE, bidi.END_ISOLATE)) == drawn


def test_arabic_letters_are_joined():
    from unbubble.exporters.bidi import arabic_forms

    def shaped(text):
        forms, out, i = arabic_forms(text), "", 0
        while i < len(text):
            drawn, count = forms.get(i, (text[i], 1))
            out, i = out + drawn, i + count
        return out

    assert shaped("مرحبا") == "\ufee3\ufeae\ufea3\ufe92\ufe8e"  # initial, final, initial, medial, final
    assert shaped("سلام") == "\ufeb3\ufefc\ufee1"  # lam and alef as one
    assert shaped("بَب") == "\ufe91\u064e\ufe90"  # a vowel mark doesn't break the join
    assert shaped("ب\u200cب") == "\ufe8f\u200c\ufe8f"  # a zero-width non-joiner does


def test_right_to_left_text_in_the_pdf(alex, tmp_path):
    from unbubble.exporters.pdf_text import Fonts

    fonts = Fonts()
    if not fonts._has("א\ufee3"):
        pytest.skip("no font for Hebrew and Arabic on this computer")

    def drawn(text, width=None):
        lines = [line for line in fonts._drawn_lines(text, 10, None, fonts.regular, width)]
        return [fonts.original(line) for line in lines]

    assert drawn("שלום abc") == ["abc םולש"] and drawn("مرحبا") == ["ابحرم"]
    assert drawn("\u05e9\u05b8\u05dc") == ["\u05dc\u05e9\u05b8"]  # a point stays with its letter
    long = " ".join(["אבגד", "הוזח"] * 20)
    lines = drawn(long, 100)
    assert len(lines) > 3 and "".join(line[::-1] for line in lines) == long  # first words on the first line
    for text in ("שלום 👨\u200d👩\u200d👧 (abc) 12:30", "سلام\u200f، ok", "e\u0301 שָׁלוֹם\tx"):
        assert sorted("".join(drawn(text)).replace("\u00a0", " ")) == sorted(text.replace("\u00a0", " "))

    alex.add(alex.c, "HE", "שלום עולם", handle=alex.h)
    alex.add(alex.c, "LONG", long * 10, handle=alex.h)
    out = export_all(alex, tmp_path, formats=["pdf"])
    assert not out.result.problems and not out.result.limits


def test_writing_this_pdf_cannot_show_right_is_named(alex, tmp_path, monkeypatch):
    from unbubble.exporters import pdf_text

    monkeypatch.setattr(pdf_text.Fonts, "_instance", None)
    monkeypatch.setattr(pdf_text, "_FALLBACK_CANDIDATES", pdf_text._FALLBACK_CANDIDATES[:2])  # only the bundled ones
    alex.add(alex.c, "HI", "नमस्ते", handle=alex.h)
    alex.add(alex.c, "KO", "안녕 안녕", handle=alex.h)
    try:
        out = export_all(alex, tmp_path, formats=["html", "pdf"])
    finally:
        for name in ("GMFallback0", "GMFallback1"):
            assert name in pdf_text.pdfmetrics.getRegisteredFontNames()
    limit, = out.result.limits
    assert "Devanagari" in limit.reason and "4 characters (2 different)" in limit.reason and limit.what == "Alex Kim"
    assert not out.result.problems and "Written, but not as the phone shows it" in out.report
    assert "“Alex Kim” (PDF): The Devanagari writing" in out.report and "The HTML copy" in out.report
    assert "Please note: The Devanagari writing" in pdf_words(out)


def test_windows_fonts_for_every_common_script_are_tried():
    from unbubble.exporters.pdf_text import _FALLBACK_CANDIDATES

    names = {p.name for p in _FALLBACK_CANDIDATES}
    assert {"segoeui.ttf", "arial.ttf", "malgun.ttf", "msyh.ttc", "msjh.ttc", "leelawui.ttf", "nirmala.ttf", "nirmala.ttc"} <= names


def test_fonts_in_a_collection_can_be_used(tmp_path):
    """Windows has its Chinese and newer Indic fonts as .ttc files."""
    from unbubble.exporters.pdf_text import FONT_DIR, UnicodeFont

    font = (FONT_DIR / "NotoSans-Regular.ttf").read_bytes()
    shift = 16
    count = struct.unpack(">H", font[4:6])[0]
    moved = bytearray(font)
    for i in range(count):
        at = 12 + 16 * i + 8
        moved[at:at + 4] = struct.pack(">I", struct.unpack(">I", font[at:at + 4])[0] + shift)
    path = tmp_path / "collection.ttc"
    path.write_bytes(b"ttcf" + struct.pack(">III", 0x00010000, 1, shift) + moved)
    one, other = UnicodeFont("T1", str(path)), UnicodeFont("T2", str(FONT_DIR / "NotoSans-Regular.ttf"))
    glyph = one.face.charToGlyph[ord("m")]
    assert one.coverage == other.coverage and one.glyph_width(glyph) == other.glyph_width(glyph)
    assert one.glyph_middle(glyph) == other.glyph_middle(glyph) > 0


def test_archives_of_format_2_still_open_and_export(alex, tmp_path):
    from unbubble.archive import Archive

    alex.add(alex.c, "IN", "first words", handle=alex.h)
    alex.add(alex.c, "OUT", "second words", thread_originator_guid="IN", thread_originator_part="0:0:3")
    made = alex.read()
    for column in ("item", "sent_to", "send_state", "send", "edited_ts", "edit_record", "lost_attachments", "hidden_attachments"):
        made.con.execute(f"ALTER TABLE messages DROP COLUMN {column}")
    made.con.execute("PRAGMA user_version = 2")
    made.con.commit()
    made.close()

    from unbubble.exporters import export

    old = Archive(made.id)
    assert old.format_version == 2 and old.summary()["per_year"]
    result = export(old, tmp_path / "out", make_fixture.options(ALL))
    assert not result.problems
    m = _json(result.root, "Alex Kim")
    assert m["OUT"]["send_state"] is None and m["OUT"]["reply_to"]["text"] == "first words" and not m["IN"]["edited"]


def test_csv_header_only_grows():
    from unbubble.exporters.jsoncsv import MESSAGE_COLUMNS

    assert MESSAGE_COLUMNS[:14] == ["thread_id", "thread", "time_utc", "sender", "from_me", "service", "kind", "text",
                                    "reply_to", "reactions", "edited", "unsent", "effect", "attachments"]
    assert MESSAGE_COLUMNS[26:] == ["subject", "sent_to", "send_state", "edited_utc", "event", "time_local", "time_zone", "message_id",
                                    "unsent_utc", "reactions_utc"]
