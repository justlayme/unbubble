"""What an export leaves out, changes or can't show is said and counted, in every format.

Synthetic data only. Run:  cd helper && pytest -q tests/test_nothing_hidden.py
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import sys
import zipfile
from datetime import datetime, timezone
from email import message_from_bytes, policy
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import make_fixture  # noqa: E402
from test_documents import book, phone, save, table  # noqa: E402, F401
from test_export_foundation import _csv, _json, _pdf_text, _viewer, data_dir  # noqa: E402, F401

from unbubble import exporters as ex  # noqa: E402
from unbubble import record  # noqa: E402
from unbubble.archive import Archive  # noqa: E402
from unbubble.exporters import export, plan  # noqa: E402
from unbubble.options import ExportOptions  # noqa: E402

ALL = ["html", "pdf", "txt", "csv", "json", "xlsx", "rsmf"]
COURT = {"pdf": {"preset": "court"}}


def options(formats, **given):
    return ExportOptions.from_dict({"formats": formats, "time_zone": "America/Chicago", **given})


def utc(*parts) -> float:
    return datetime(*parts, tzinfo=timezone.utc).timestamp()


def report(root: Path) -> str:
    return (root / "Export report.txt").read_text(encoding="utf-8")


def rsmf_events(root: Path) -> dict[str, list[dict]]:
    out = {}
    for path in sorted((root / "RSMF").rglob("*.rsmf")):
        mail = message_from_bytes(path.read_bytes(), policy=policy.default)
        with zipfile.ZipFile(io.BytesIO(next(mail.iter_attachments()).get_payload(decode=True))) as z:
            out[path.name] = json.loads(z.read("rsmf_manifest.json"))["events"]
    return out


def pdf(root: Path) -> str:
    return re.sub(r"\s+", " ", " ".join(_pdf_text(p) for p in sorted((root / "PDF").rglob("*.pdf"))))


# ---- a day that comes back ------------------------------------------------------------------------


@pytest.mark.parametrize("split", ["day", "week", "month"])
def test_rsmf_keeps_every_message_when_clocks_go_back_over_midnight(phone, tmp_path, split):  # noqa: F811
    """In St John's, 7 November 2010 began, and a minute later it was the 6th again."""
    # 02:31 UTC is 00:01 there (UTC-02:30), when clocks went back to 23:01 (UTC-03:30).
    times = {"A": utc(2010, 11, 7, 2, 20), "B": utc(2010, 11, 7, 2, 30, 30), "C": utc(2010, 11, 7, 3, 0), "D": utc(2010, 11, 7, 15, 0)}
    if split != "day":  # the end of a week and of a month: Goose Bay changed at the same minute, on 1 November 2009 too
        times = {k: v - 6 * 86400 for k, v in times.items()}
    for guid, at in times.items():
        phone.add(phone.one, guid, f"message {guid}", handle=phone.alex, at=at)
    zone = "America/St_Johns"
    root = save(phone.read(), tmp_path / "out", ["rsmf"], {"rsmf": {"split": split}}, zone=zone)
    found = rsmf_events(root)
    assert sorted(e["id"] for events in found.values() for e in events) == ["A", "B", "C", "D"]
    if split == "day":
        assert {n: [e["id"] for e in events] for n, events in found.items()} == {
            "Alex Kim 2010-11-06.rsmf": ["A"], "Alex Kim 2010-11-06 (part 002).rsmf": ["C"], "Alex Kim 2010-11-07.rsmf": ["B"],
            "Alex Kim 2010-11-07 (part 002).rsmf": ["D"]}


def test_rsmf_counts_the_events_on_the_disk(phone, tmp_path, monkeypatch):  # noqa: F811
    from unbubble.exporters import rsmf

    phone.add(phone.one, "A", "a", handle=phone.alex)
    phone.add(phone.group, "B", "b", handle=phone.sam)
    a = phone.read()
    real = rsmf._events_in
    with monkeypatch.context() as mp:
        mp.setattr(rsmf, "_events_in", lambda path: real(path) - ("Trip" in str(path)))
        result = export(a, tmp_path / "out", options(["rsmf"]))
    assert [(p.what, p.reason) for p in result.problems] == [("Trip", "ValueError: the files hold 0 of 1 messages")]
    lost = ex.ExportContext.place

    def loses(ctx, partial, final):
        lost(ctx, partial, final)
        next(final.glob("*.rsmf")).unlink()

    monkeypatch.setattr(ex.ExportContext, "place", loses)
    assert "2 files were written but 0 are in the folder" in export(a, tmp_path / "out", options(["rsmf"])).problems[0].reason


# ---- words of others on lines of ours --------------------------------------------------------------


@pytest.mark.parametrize("end", ["\n", "\r", "\u2028", "\u0085", "\u202e", "\x0b"])
def test_no_name_can_write_a_line_of_the_report_or_the_record(phone, tmp_path, monkeypatch, end):  # noqa: F811
    forged = f"Trip{end}  Nothing failed.{end}6. HASHES"
    phone.add(phone.group, "A", "a", handle=phone.sam)
    phone.con.execute("UPDATE chat SET display_name = ? WHERE ROWID = ?", (forged, phone.group))
    row = phone.add(phone.one, "B", "b", handle=phone.alex)
    phone.attach(row, f"x{end}  Nothing failed.jpg")
    a = phone.read()
    (phone.files / "0").unlink()
    from unbubble.exporters import txt

    real = txt._conversation
    monkeypatch.setattr(txt, "_conversation", lambda ctx, t, s, fh: 1 / 0 if t["is_group"] else real(ctx, t, s, fh))
    given = {"note": f"Checked{end}  Nothing failed.", "prepared_by": f"Jo{end}2. THE PHONE", "reference": f"7{end}x", "package": False}
    result = export(a, tmp_path / "out", options(["txt", "evidence"], settings={"evidence": given}))
    assert len(result.problems) == 2
    shown = f"⟨U+{ord(end):04X}⟩"
    for path in (result.root / "Export report.txt", result.root / "Evidence/Acquisition and export log.txt", result.root / "Evidence/Device information.txt"):
        text = path.read_text(encoding="utf-8")
        lines = re.split("[\n\r\u2028\u0085\x0b]", text)
        assert "\u202e" not in text and not [x for x in lines if x.strip() == "Nothing failed."]
        assert sum(x.startswith("6. HASHES") for x in lines) <= 1 and sum(x.startswith("2. THE PHONE") for x in lines) <= 1
        if "Device" not in path.name:
            assert f"“Trip{shown}  Nothing failed.{shown}6. HASHES”" in text
    assert f"“Checked{shown}  Nothing failed.”" in text or f"“Checked{shown}  Nothing failed.”" in (
        result.root / "Evidence/Acquisition and export log.txt").read_text(encoding="utf-8")
    draft = (result.root / "Evidence/Declaration (draft for a lawyer).rtf").read_text()
    assert "\\line" not in draft and "\\u8238" not in draft


# ---- what a filter can't judge --------------------------------------------------------------------


@pytest.fixture()
def unsure(phone):  # noqa: F811
    """Messages that lack what a filter goes by, one of each kind, and one that lacks nothing."""
    p = phone
    p.add(p.one, "PLAIN", "a cat", handle=p.alex, destination_caller_id="+13125550199")
    p.add(p.one, "UNDATED", "a cat", handle=p.alex, destination_caller_id="+13125550199")
    p.con.execute("UPDATE message SET date = 0 WHERE guid = 'UNDATED'")
    p.add(p.group, "NOBODY", "a cat", handle=99)
    p.add(p.one, "NO-SERVICE", "a cat", handle=p.alex, service=None)
    p.add(p.one, "UNREADABLE", None, handle=p.alex, attributedBody=b"\x04\x0bstreamtyped nothing that can be read")
    row = p.add(p.one, "LOST", "look", handle=p.alex)
    p.con.execute("INSERT INTO message_attachment_join VALUES (?, 4242)", (row,))
    return p


@pytest.mark.parametrize("chosen, kind, says", [
    ({"start": "2024-01-01"}, "dates", "1 of those left out has no date stored, so it isn't known whether it belongs to these dates."),
    ({"people": ["Alex"]}, "people", "1 of those left out has no sender stored, so it isn't known whether it was from one of these people."),
    ({"services": ["SMS"]}, "services", "1 of those left out has no service stored, so it isn't known whether it belongs to one of these."),
    ({"attachments": ["photo"]}, "attachments",
     "1 of those left out has an attachment whose record is missing from Messages, so it isn't known whether it had one of these types."),
    ({"search": "cat", "search_in": ["text"]}, "search",
     "1 of those left out has text or an attachment name that couldn't be read, so it isn't known whether the search would find it."),
    ({"lines": ["+13125550199"]}, "lines",
     "4 of those left out have no number or address of yours stored, so it isn't known whether they were sent from or received on one of these."),
])
def test_what_a_filter_cant_judge_is_counted_and_said(unsure, tmp_path, chosen, kind, says):
    unsure.add(unsure.one, "SMS", "a photo", handle=unsure.alex, service="SMS", destination_caller_id="+13125550100")
    unsure.attach(unsure.add(unsure.one, "PHOTO", "one", handle=unsure.alex, destination_caller_id="+13125550100"), "a.jpg")
    a = unsure.read()
    if "people" in chosen:
        chosen = {"people": [next(p for p, x in a.people().items() if x["name"] == "Alex Kim")]}
    made = options(["json", "evidence"], selection=chosen, settings={"evidence": {"package": False}})
    expected = plan(a, made)
    assert list(expected["unjudged"]) == [kind] and expected["unjudged_lines"] == [says]
    root = export(a, tmp_path / "out", made).root
    assert says in report(root) and says in (root / "Evidence/Acquisition and export log.txt").read_text(encoding="utf-8")
    assert json.loads((root / "Evidence/manifest.json").read_text(encoding="utf-8"))["export"]["messages_not_judged"] == expected["unjudged"]


def test_only_messages_that_nothing_else_leaves_out_are_undecided(unsure):
    """Sam's undated message isn't one of Alex's, whatever its date was."""
    unsure.add(unsure.group, "SAMS", "undated too", handle=unsure.sam)
    unsure.add(unsure.group, "NEITHER", "no date and no sender", handle=99)
    unsure.con.execute("UPDATE message SET date = 0 WHERE guid IN ('SAMS', 'NEITHER')")
    a = unsure.read()
    alex = next(p for p, x in a.people().items() if x["name"] == "Alex Kim")
    assert plan(a, options(["json"], selection={"start": "2024-01-01"}))["unjudged"] == {"dates": 3}
    # Alex's own, and the one of which neither is known, which counts for both.
    found = plan(a, options(["json"], selection={"start": "2024-01-01", "people": [alex]}))
    assert found["unjudged"] == {"dates": 2, "people": 2} and found["undated_left_out"] == 2


# ---- a format that has less than the others --------------------------------------------------------


def test_a_format_that_lacks_a_conversation_is_named_everywhere(phone, tmp_path, monkeypatch):  # noqa: F811
    from unbubble.exporters import txt

    for i in range(5):
        phone.add(phone.group, f"G{i}", f"g{i}", handle=phone.sam)
    for i in range(2):
        phone.add(phone.one, f"A{i}", f"a{i}", handle=phone.alex)
    real = txt._conversation
    monkeypatch.setattr(txt, "_conversation", lambda ctx, t, s, fh: 1 / 0 if t["is_group"] else real(ctx, t, s, fh))
    result = export(phone.read(), tmp_path / "out", options(["txt", "json", "evidence"], settings={"evidence": {"package": False}}))
    says = "Plain text: 2 of 7 messages, 1 of 2 conversations"
    assert result.incomplete == [says] and says in report(result.root)
    evidence = result.root / "Evidence"
    assert says in (evidence / "Acquisition and export log.txt").read_text(encoding="utf-8")
    draft = (evidence / "Declaration (draft for a lawyer).rtf").read_text()
    assert says in draft and "The export has 7 messages" not in draft
    data = json.loads((evidence / "manifest.json").read_text(encoding="utf-8"))["export"]
    assert data["written"] == {"json": {"messages": 7, "conversations": 2}, "txt": {"messages": 2, "conversations": 1}}
    monkeypatch.setattr(txt, "_conversation", real)
    whole = export(phone.read(), tmp_path / "out", options(["txt", "json"]))
    assert whole.incomplete == [] and "Not every format" not in report(whole.root)


# ---- screen recordings ----------------------------------------------------------------------------


@pytest.fixture()
def recording(tmp_path, data_dir):  # noqa: F811
    from unbubble.recording import ReadMessage, RecordingResult, update_archive, write_archive

    messages = [ReadMessage("helo", False, "Ana", None, "Today 9:41 AM"), ReadMessage("noise", False, "Ana", None, "Today 9:41 AM"),
                ReadMessage("bye", True, "Me", None, "Today 9:45 AM")]
    archive_id = write_archive(RecordingResult("Ana", False, messages, datetime(2026, 1, 2, 11, 0), 1, 1, 1.0), "screen.mp4")
    update_archive(Archive(archive_id).dir, edits={"0": "hello", "1": None})
    return Archive(archive_id)


def test_a_correction_shows_in_every_format(recording, tmp_path):
    result = export(recording, tmp_path / "out", options(ALL, settings=COURT))
    root = result.root
    assert not result.problems
    note, counts = "Corrected by hand; read as: “helo”", "Messages corrected: 1; messages removed: 1."
    (viewer,) = _viewer(root)[1].values()
    events = [e for x in rsmf_events(root).values() for e in x]
    text = next((root / "Text").glob("*.txt")).read_text(encoding="utf-8-sig")
    rows = list(_csv(root).values())
    sheet = table(book(root / "Messages.xlsx")["Messages"])
    # The numbers are those of the reading: the message that was removed leaves a gap.
    assert [m["n"] for m in viewer] == [int(r["message_id"]) for r in rows] == [r["Message id"] for r in sheet] == [1, 3]
    assert note in viewer[0]["nt"] and note in rows[0]["note"] and note in sheet[0]["Notes"] and note in text and note in pdf(root)
    assert note in [c["value"] for c in events[0]["custom"] if c["name"] == "Note"]
    assert next(iter(_json(root, "Ana").values()))["corrected"] == {"read_as": "helo"}
    about = (root / "Data/about.csv").read_text(encoding="utf-8-sig")
    page = (root / "viewer/index.js").read_text(encoding="utf-8")
    summary = str([[c.value for c in r] for r in book(root / "Messages.xlsx")["Summary"].iter_rows()])
    mail = next((root / "RSMF").rglob("*.rsmf")).read_bytes().replace(b"=\r\n", b"").decode()
    assert all(counts in x for x in (report(root), text, about, pdf(root), page, summary, mail))


def test_a_recording_claims_no_service_and_no_seconds(recording, tmp_path):
    from unbubble.clock import computer_zone

    result = export(recording, tmp_path / "out", options(ALL, settings=COURT, time_zone=computer_zone()))
    root = result.root
    text = next((root / "Text").glob("*.txt")).read_text(encoding="utf-8-sig")
    everything = text + pdf(root) + report(root) + (root / "Data/messages.csv").read_text(encoding="utf-8-sig") + json.dumps(_json(root, "Ana"))
    assert "iMessage" not in everything and not re.search(r"9:4[15]:00", everything)
    assert "Under the heading “Today 9:41 AM”" in text and "Under the heading “Today 9:41 AM”" in pdf(root)
    explained = "The dates were worked out from the headings and the date of the recording, 2026-01-02 11:00"
    assert explained.replace(" ", "") in pdf(root).replace(" ", "") and explained in report(root)
    assert "older Unbubble" not in report(root) and "the messages were read from a video" in report(root)


def test_correcting_twice_keeps_the_first_reading(recording):
    from unbubble.recording import update_archive

    first = recording.manifest["first_archive_sha256"]
    update_archive(recording.dir, edits={"0": "hello!"})
    a = Archive(recording.id)
    m = next(a.iter_thread(1))
    assert m["corrected"] == {"read_as": "helo"} and a.changed_by_hand()["corrected"] == 1 and a.manifest["first_archive_sha256"] == first
    before = a.manifest["archive_sha256"]
    update_archive(a.dir, edits={"0": "hello!"})  # nothing new, so nothing is written again
    assert Archive(a.id).manifest["archive_sha256"] == before
    a.close()  # as the page's own one is before a correction
    update_archive(a.dir, edits={"0": "helo"})
    a = Archive(recording.id)
    assert "corrected" not in next(a.iter_thread(1)) and a.changed_by_hand()["corrected"] == 0
    side = json.loads((a.dir / "recording.json").read_text(encoding="utf-8"))
    assert [m["text"] for m in side["removed"]] == ["noise"]  # kept with the archive


def contents(folder: Path) -> dict[Path, bytes]:
    return {f: f.read_bytes() for f in sorted(folder.rglob("*")) if f.is_file()}


@pytest.mark.parametrize("fault", ["archive.db in use", "recording.json in use", "manifest.json in use", "full disk", "half a file"])
def test_a_correction_that_cant_be_finished_changes_nothing(recording, monkeypatch, fault):
    from unbubble import recording as rec

    recording.close()
    files = contents(recording.dir)
    replace, write_text = os.replace, Path.write_text

    def refuse(src, dst):
        if Path(dst).name == fault.partition(" ")[0]:
            raise PermissionError(13, "in use")  # what Windows says while an export reads the archive
        replace(src, dst)

    def full(*args):
        raise OSError(28, "No space left on device")

    def half(path, text, **kw):
        if path.name != "recording.json.new":
            return write_text(path, text, **kw)
        write_text(path, text[:20], **kw)
        full()

    in_use = fault.endswith("in use")
    with monkeypatch.context() as patch:
        if in_use:
            patch.setattr(rec.os, "replace", refuse)
        elif fault == "full disk":
            patch.setattr(rec, "_fill_db", full)
        else:
            patch.setattr(Path, "write_text", half)
        with pytest.raises(rec.RecordingError if in_use else OSError) as told:
            rec.update_archive(recording.dir, edits={"0": "hello!"})
    assert not in_use or "nothing was changed" in str(told.value)
    assert contents(recording.dir) == files
    rec.update_archive(recording.dir, edits={"0": "hello!"})  # and it can be tried again
    a = Archive(recording.id)
    assert next(a.iter_thread(1))["text"] == "hello!"
    a.close()


@pytest.mark.skipif(os.name == "nt", reason="Windows doesn't delete the file that this test keeps open")
def test_a_database_that_isnt_all_in_its_file_never_replaces_the_old_one(recording, monkeypatch):
    """What was written last can still be in the file beside it, and only the one file takes the old one's place."""
    import sqlite3

    from unbubble import recording as rec

    recording.close()
    files, fill, readers = contents(recording.dir), rec._fill_db, []

    def read_by_another(con, directory, data):
        meta = fill(con, directory, data)
        con.execute("PRAGMA busy_timeout = 0")
        readers.append(sqlite3.connect(directory / "archive.db.new"))
        readers[0].execute("BEGIN")
        readers[0].execute("SELECT COUNT(*) FROM messages").fetchone()
        return meta

    with monkeypatch.context() as patch:
        patch.setattr(rec, "_fill_db", read_by_another)
        with pytest.raises(OSError, match="nothing was changed"):
            rec.update_archive(recording.dir, edits={"0": "hello!"})
    readers[0].close()
    assert contents(recording.dir) == files


def test_a_correction_that_couldnt_be_put_back_is_finished_by_the_next(recording, monkeypatch):
    """Then the corrected text is beside the old database, so that the text is already right doesn't mean that nothing is to be done."""
    from unbubble import recording as rec

    recording.close()
    replace, again = os.replace, []

    def refuse(src, dst):
        if Path(dst).name == "manifest.json" or Path(src).name == "recording.json.old" and not again:
            raise PermissionError(13, "in use")
        replace(src, dst)

    with monkeypatch.context() as patch:
        patch.setattr(rec.os, "replace", refuse)
        with pytest.raises(rec.RecordingError, match="recording.json.old"):
            rec.update_archive(recording.dir, edits={"0": "hello!"})
        assert "hello!" not in (recording.dir / "recording.json.old").read_text(encoding="utf-8")
        again.append(1)
        with pytest.raises(rec.RecordingError, match="nothing was changed"):  # one more that fails doesn't hide it
            rec.update_archive(recording.dir, edits={"0": "hello!"})
    rec.update_archive(recording.dir, edits={"0": "hello!"})
    a = Archive(recording.id)
    assert next(a.iter_thread(1))["text"] == "hello!"
    a.close()
    assert a.manifest["archive_sha256"] == record.hash_files(a.dir, ["archive.db"])["archive.db"][0]
    assert not list(a.dir.glob("*.old"))


# ---- a reply to a GUID that several messages have ---------------------------------------------------


@pytest.mark.parametrize("chosen", ["all", "without one of them"])
def test_no_format_names_one_of_several_messages_as_the_one_that_was_answered(phone, tmp_path, chosen):  # noqa: F811
    """A damaged or merged database can have several messages with one GUID."""
    phone.add(phone.one, "TWICE", "first wording", handle=phone.alex, at=utc(2024, 3, 9, 10))
    phone.add(phone.one, "SECOND", "second wording", handle=phone.alex, at=utc(2024, 3, 11, 10))
    phone.add(phone.one, "ANSWER", "to which?", at=utc(2024, 3, 11, 11), thread_originator_guid="TWICE", thread_originator_part="0:0:5")
    phone.add(phone.one, "PLAIN", "to one", at=utc(2024, 3, 11, 12), thread_originator_guid="ANSWER", thread_originator_part="0:0:5")
    a = phone.read()
    a.con.execute("UPDATE messages SET guid = 'TWICE' WHERE guid = 'SECOND'")
    a.con.commit()
    note = "Which message this replies to is not known, because several messages have this GUID"
    page = {m["guid"]: m for m in a.messages(1)["messages"]}
    assert page["ANSWER"]["reply_to"] is None and page["ANSWER"]["notes"] == [note]
    result = export(a, tmp_path / "out", options(ALL, settings=COURT, **({} if chosen == "all" else {"selection": {"start": "2024-03-10"}})))
    root = result.root
    assert not result.problems
    data = _json(root, "Alex Kim")["ANSWER"]
    assert data["reply_to"] is None and data["reply_to_guid"] == "TWICE" and data["reply_to_unclear"] is True
    (viewer,) = _viewer(root)[1].values()
    shown = next(m for m in viewer if m.get("x") == "to which?")
    assert "r" not in shown and shown["nt"] == [note]
    row = _csv(root)["ANSWER"]
    assert row["reply_to"] == "" and row["reply_to_guid"] == "TWICE" and row["note"] == note
    sheet = next(r for r in table(book(root / "Messages.xlsx")["Messages"]) if r["Message GUID"] == "ANSWER")
    assert not sheet["Reply to"] and sheet["Notes"] == note
    event = next(e for events in rsmf_events(root).values() for e in events if e["body"] == "to which?")
    custom = {c["name"]: c["value"] for c in event["custom"]}
    assert "parent" not in event and "Reply to text" not in custom and custom["Reply to message"] == "TWICE" and custom["Note"] == note
    text = next((root / "Text").glob("*.txt")).read_text(encoding="utf-8-sig")
    for read_it in (lambda: text, lambda: pdf(root)):  # the text first: the PDF needs a reader, which may not be there
        written = read_it()
        # The one that is clear is still named, and nothing else is.
        assert note in written and re.findall(r"Replying to [^:]*: \S+ \S+", written) == ["Replying to No. 3, You: to which?"]


# ---- stopping -------------------------------------------------------------------------------------


def test_stopping_while_the_zip_is_made_leaves_nothing(phone, tmp_path, monkeypatch):  # noqa: F811
    phone.attach(phone.add(phone.one, "A", "a", handle=phone.alex), "a.jpg")
    a, out = phone.read(), tmp_path / "out"
    stop = []
    real = record.format_line

    def last_step(sha, name):  # the hash of the ZIP is written after everything else
        if name.endswith(".zip"):
            stop.append(1)
        return real(sha, name)

    seen = []
    opened = zipfile.ZipFile.open

    def in_the_middle(self, name, mode="r", **kw):
        if mode == "w":
            seen.append(1)
            stop.append(1)
        return opened(self, name, mode, **kw)

    with monkeypatch.context() as mp:
        mp.setattr(zipfile.ZipFile, "open", in_the_middle)
        with pytest.raises(ex.Stopped):
            export(a, out, options(["json", "evidence"]), stop=lambda: bool(stop))
    assert len(seen) == 1 and list(out.iterdir()) == []
    stop.clear()
    # Asked for when everything is already in place, it comes too late, and the export is whole.
    monkeypatch.setattr(record, "format_line", last_step)
    result = export(a, out, options(["json", "evidence"]), stop=lambda: bool(stop))
    assert record.verify(Path(result.record["package"])).ok and len(list(out.iterdir())) == 3


# ---- messages in full -----------------------------------------------------------------------------


@pytest.fixture()
def full(phone):  # noqa: F811
    """A line about the conversation that has a photo, a reaction and a remark, and messages unsent in whole and in part."""
    p, at = phone, utc(2024, 7, 1, 17, 0)
    ns = make_fixture.ns
    photo = p.add(p.group, "PHOTO-SET", None, handle=p.sam, at=at, item_type=3, group_action_type=1, thread_originator_guid="NOWHERE")
    p.attach(photo, "GroupPhotoImage.jpg", b"not really a picture")
    p.add(p.group, "HEART", None, handle=p.sam, at=at + 95, associated_message_guid="PHOTO-SET", associated_message_type=2000)
    p.add(p.group, "GONE", None, at=at + 200, date_retracted=ns(at + 261), info={"rp": [0]})
    p.add(p.group, "HALF", "what is left", at=at + 300, date_edited=ns(at + 377), info={"rp": [1]})
    p.add(p.group, "EDITED", "new", at=at + 400, date_edited=ns(at + 433),
          info={"ec": {"0": [{"d": ns(at + 400), "t": make_fixture.attributed_body("old")}, {"d": ns(at + 433), "t": make_fixture.attributed_body("new")}]}})
    p.add(p.group, "FAILED", "never arrived", at=at + 500, error=22)
    p.add(p.group, "LATER", "for tomorrow", at=at + 86400, is_sent=0, schedule_type=2, schedule_state=1)
    return p


def test_a_line_about_the_conversation_shows_all_that_belongs_to_it(full, tmp_path):
    a = full.read()
    m = next(m for m in a.iter_thread(next(t["id"] for t in a.threads() if t["is_group"])))
    assert m["kind"] == "system" and m["attachments"] and m["reactions"] and m["notes"]
    for preset in ({"layout": "bubbles", "message_time": "exact", "numbers": True}, {"preset": "court"}):
        root = export(a, tmp_path / preset.get("layout", "court"), options(ALL, settings={"pdf": preset})).root
        text = next((root / "Text").glob("*.txt")).read_text(encoding="utf-8-sig")
        lines = " ".join(text.split())
        for shown in (pdf(root), lines):
            assert "GroupPhotoImage.jpg" in shown and m["notes"][0] in shown and "❤" in shown and "2024-07-01 12:01:35 PM UTC-05:00" in shown
        assert f"  * {m['system_text']}" in text and f"    {m['system_text']}" not in text.split("\n")
    (viewer,) = (x for x in _viewer(root)[1].values() if x)
    assert viewer[0]["a"] and viewer[0]["nt"] and viewer[0]["re"][0]["t"] == m["reactions"][0]["ts"]
    row = _csv(root)["PHOTO-SET"]
    assert "GroupPhotoImage.jpg" in row["attachments"] and row["reactions_utc"] == "2024-07-01T17:01:35Z"
    (event,) = (e for events in rsmf_events(root).values() for e in events if e["id"] == "PHOTO-SET")
    assert "GroupPhotoImage.jpg" in json.dumps(event) and event["reactions"]
    assert any("GroupPhotoImage.jpg" in (r["Attachments"] or "") for r in table(book(root / "Messages.xlsx")["Messages"]))


def test_the_time_something_was_unsent_is_in_every_format(full, tmp_path):
    root = export(full.read(), tmp_path / "out", options(ALL, settings=COURT)).root
    gone, half = "This message was unsent 2024-07-01 12:04:21 PM UTC-05:00", "Part of this message was unsent 2024-07-01 12:06:17 PM UTC-05:00"
    text = next((root / "Text").glob("*.txt")).read_text(encoding="utf-8-sig")
    sheet = {r["Message GUID"]: r for r in table(book(root / "Messages.xlsx")["Messages"])}
    events = {e["id"]: json.dumps(e) for x in rsmf_events(root).values() for e in x}
    assert all(gone in x for x in (pdf(root), text, sheet["GONE"]["Text"])) and "2024-07-01 12:04:21 PM UTC-05:00" in events["GONE"]
    assert all(half in x for x in (pdf(root), text, sheet["HALF"]["Notes"], events["HALF"]))
    rows, data = _csv(root), next(iter(p for p in (root / "Data/json").glob("*.json")))
    assert [rows[g]["unsent_utc"] for g in ("GONE", "HALF", "EDITED")] == ["2024-07-01T17:04:21Z", "2024-07-01T17:06:17Z", ""]
    # The date Messages stores for an edit, on a message where nothing was edited, is that of the unsend.
    assert [rows[g]["edited_utc"] for g in ("GONE", "HALF", "EDITED")] == ["", "", "2024-07-01T17:07:13Z"]
    assert rows["EDITED"]["edit_history"].startswith("part 1: old") and rows["PHOTO-SET"]["edit_history"] == ""
    m = {m["guid"]: m for m in json.loads(data.read_text(encoding="utf-8"))["messages"]}
    assert (m["HALF"]["unsent_time"], m["HALF"]["edited_time"]) == ("2024-07-01T17:06:17Z", None)
    viewer = {m["n"]: m for x in _viewer(root)[1].values() for m in x}
    assert "ut" in viewer[int(rows["GONE"]["message_id"])] and "ut" in viewer[int(rows["HALF"]["message_id"])]


def test_what_wasnt_sent_is_never_called_sent(full, tmp_path):
    root = export(full.read(), tmp_path / "out", options(["xlsx", "rsmf"])).root
    sheet = {r["Message GUID"]: r["Direction"] for r in table(book(root / "Messages.xlsx")["Messages"])}
    assert (sheet["FAILED"], sheet["LATER"], sheet["EDITED"], sheet["PHOTO-SET"]) == ("Not delivered", "Scheduled, not sent", "Sent", "Update")
    events = {e["id"]: e for x in rsmf_events(root).values() for e in x}
    assert events["FAILED"]["body"] == "[Not delivered] never arrived" and events["LATER"]["body"] == "[Scheduled, not sent] for tomorrow"
    custom = {c["name"]: c["value"] for c in events["PHOTO-SET"]["custom"]}
    assert custom["Message number"] == str(full.con.execute("SELECT ROWID FROM message WHERE guid = 'PHOTO-SET'").fetchone()[0])
    assert "Unbubble" in custom["Body"]


def test_the_hour_that_came_twice_says_which_it_was(phone, tmp_path):  # noqa: F811
    first, second = utc(2024, 11, 3, 6, 30), utc(2024, 11, 3, 7, 30)  # 1:30 AM twice
    phone.add(phone.one, "SUMMER", "first", handle=phone.alex, at=first)
    phone.add(phone.one, "WINTER", "second", handle=phone.alex, at=second)
    phone.add(phone.one, "NOON", "later", handle=phone.alex, at=second + 36000)
    text = pdf(export(phone.read(), tmp_path / "out", options(["pdf"])).root)
    assert "1:30 AM UTC-05:00" in text and "1:30 AM UTC-06:00" in text and "11:30 AM UTC" not in text


def test_reactions_that_were_taken_back_are_counted(phone, tmp_path):  # noqa: F811
    phone.add(phone.one, "A", "a", handle=phone.alex)
    for guid, kind in (("ON", 2000), ("OFF", 3000)):
        phone.add(phone.one, guid, None, handle=phone.alex, associated_message_guid="A", associated_message_type=kind)
    for guid, kind in (("LIKE", 2001), ("LAUGH", 2003)):
        phone.add(phone.one, guid, None, associated_message_guid="A", associated_message_type=kind)
    text = report(export(phone.read(), tmp_path / "out", options(["json"])).root)
    assert "Reactions that were taken back again, and aren't shown: 1" in text
    assert "Reactions that the same person replaced with another, and aren't shown: 1" in text


# ---- tables ---------------------------------------------------------------------------------------


NASTY = ["=1+1", "Hi;=1+1", "Hi,=1+1", "Hi\t@SUM(A1)", "a\n=1+1", "a\r+1", 'x;"=1+1"', "x; ＝1+1", "sep=;", "Hi, -1 and +2", '";=1+1', "fine"]


@pytest.mark.parametrize("delimiter", ["comma", "semicolon", "tab"])
@pytest.mark.parametrize("header", [True, False])
def test_no_cell_is_a_formula_whatever_the_separator_is_taken_for(phone, tmp_path, delimiter, header):  # noqa: F811
    phone.con.execute("UPDATE chat SET display_name = ? WHERE ROWID = ?", ("Trip;=2+2", phone.group))
    for i, text in enumerate(NASTY):
        phone.add(phone.group, f"M{i}", text, handle=phone.sam)
    phone.attach(phone.add(phone.group, "F", "file", handle=phone.sam), "a;=1+1.txt")
    made = {"csv": {"delimiter": delimiter, "header": header}, "pdf": {"max_pages": 5}}
    root = export(phone.read(), tmp_path / "out", options(["csv", "pdf", "attachments"], settings=made)).root
    files = sorted(root.rglob("*.csv"))
    assert {p.name for p in files} >= {"messages.csv", "threads.csv", "about.csv", "Index of PDF files.csv", "Attachments index.csv"}
    for path in files:
        raw = path.read_bytes().decode("utf-8-sig")
        assert not raw.lstrip('"').lower().startswith("sep=")
        for taken in ",;\t":
            for row in csv.reader(io.StringIO(raw, newline=""), delimiter=taken):
                for cell in row:
                    assert not cell.strip().strip('"').strip().startswith(tuple("=+-@＝＋－＠")), (path.name, taken, cell)
    if header:
        own = {"comma": ",", "semicolon": ";", "tab": "\t"}[delimiter]
        reader = csv.DictReader(io.StringIO((root / "Data/messages.csv").read_bytes().decode("utf-8-sig"), newline=""), delimiter=own)
        assert [r["text"].replace("'", "") for r in reader][:len(NASTY)] == NASTY
        about = dict(csv.reader(io.StringIO((root / "Data/about.csv").read_text(encoding="utf-8-sig")), delimiter=own))
        assert int(about["cells_changed_by_the_apostrophe"]) >= len(NASTY) - 1
        assert "In Attachments index.csv, " in report(root)


# ---- photos ---------------------------------------------------------------------------------------


def test_a_photo_that_cant_be_drawn_is_counted_and_named(phone, tmp_path):  # noqa: F811
    from PIL import Image

    good = io.BytesIO()
    Image.new("RGB", (40, 30), "red").save(good, "JPEG")
    for name, data in (("good.jpg", good.getvalue()), ("cut.jpg", good.getvalue()[:60]), ("not.heic", b"no picture")):
        phone.attach(phone.add(phone.one, name, None, handle=phone.alex), name, data, "image/heic" if name.endswith("heic") else "image/jpeg")
    a = phone.read()
    for photos in ("inline", "appendix"):
        made = {"pdf": {"photos": photos}, "xlsx": {"pictures": True}}
        result = export(a, tmp_path / photos, options(["pdf", "xlsx", "html"], settings=made))
        assert not result.problems and {(p.format, p.reason.partition(" couldn't")[0]) for p in result.limits} == {
            ("pdf", "2 photos"), ("xlsx", "2 photos"), ("html", "1 photo")}
        text = pdf(result.root)
        assert text.count("It couldn't be drawn here") == 2 and "cut.jpg" in text and "2 photos couldn't be drawn in the PDF" in report(result.root)


def test_a_full_disk_stops_the_export_and_isnt_a_bad_photo(phone, tmp_path, monkeypatch):  # noqa: F811
    import errno

    from PIL import Image

    data = io.BytesIO()
    Image.new("RGB", (40, 30), "red").save(data, "JPEG")
    phone.attach(phone.add(phone.one, "A", None, handle=phone.alex), "good.jpg", data.getvalue())
    a = phone.read()

    def full(*args, **kw):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(Image.Image, "save", full)
    with pytest.raises(OSError, match="No space left"):
        export(a, tmp_path / "out", options(["pdf"]))


def test_a_postscript_file_named_like_a_photo_is_never_run(tmp_path, monkeypatch):
    from PIL import EpsImagePlugin

    from unbubble.media import browser_image

    ran = []
    monkeypatch.setattr(EpsImagePlugin, "Ghostscript", lambda *a, **k: ran.append(a))
    path = tmp_path / "photo.jpg"
    path.write_bytes(b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 10 10\n%%EndComments\nshowpage\n%%EOF\n")
    assert browser_image(path, "image/jpeg", tmp_path / "cache", max_edge=100) is None and not ran


# ---- very long messages ---------------------------------------------------------------------------


@pytest.mark.parametrize("text", ["x" * 200_000, "é" * 200_000, "https://example.com/" + "a1-" * 60_000, "word " * 40_000])
def test_a_very_long_message_is_laid_out_in_one_pass_and_can_be_stopped(text):
    import time

    from unbubble.exporters.pdf_text import Fonts

    fonts = Fonts()
    fonts.start_document()
    start = time.monotonic()
    lines = fonts.wrap(text, 10.5, 330)
    assert time.monotonic() - start < 8  # it took 46 seconds
    assert max(line.width for line in lines) <= 330.01
    if text.isascii():
        assert "".join(chars for line in lines for _, chars in line.runs).replace(" ", "") == text.replace(" ", "")
    asked = []

    def stop() -> None:
        asked.append(time.monotonic())
        if len(asked) > 2:
            raise ex.Stopped

    fonts.check_stop = stop
    with pytest.raises(ex.Stopped):
        fonts.wrap(text, 10.5, 330)


def test_many_brackets_in_right_to_left_text_are_read_in_one_pass():
    from unbubble.exporters import bidi

    copied = 0

    class Watched(list):
        def __getitem__(self, at):
            nonlocal copied
            found = super().__getitem__(at)
            copied += len(found) if isinstance(at, slice) else 0
            return found

    text = "(\u05d0)" * 3000
    classes = [bidi._class(c) for c in text]
    bidi._resolve(text, classes, Watched(range(len(text))), 0, "L", "L")
    assert copied < 10 * len(text)  # it was 27 million
    assert bidi.levels(text, 0) == [0, 1, 0] * 3000 and bidi.levels(text, 1) == [1] * len(text)


@pytest.mark.parametrize("text", ["\t=1+1", " \t @SUM(A1)", "\n+1", "\r\n\t-1", " =1+1", '\t"=1+1'])
def test_a_formula_after_blanks_at_the_start_of_a_cell_is_guarded(text):
    """Import takes blanks off the ends of a message. This is for every other text that a table has."""
    from unbubble.exporters.jsoncsv import _cell

    guarded = _cell(text)
    assert guarded.replace("'", "") == text
    assert not [cell for cell in re.split(r"[;,\t\r\n]", guarded) if cell.strip(' "').startswith(tuple("=+-@"))], guarded


@pytest.mark.parametrize("run", ["\t", ";", '"\t', ", "])
def test_a_long_run_of_separators_is_guarded_in_one_pass(run):
    """In a process of its own, because nothing can interrupt a regular expression."""
    import subprocess

    code = f"from unbubble.exporters.jsoncsv import _cell; t = 'a' + {run!r} * 150_000; assert _cell(t + 'x') == t + 'x' and _cell(t + '=1') == t + \"'=1\""
    subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).parent.parent, timeout=30, check=True)


@pytest.mark.parametrize("text", ["\U0001F3FD\ufe0e", "a \U0001F3FF\ufe0e b", "\U0001F3FD", "\U0001F3FD\ufe0f"])
def test_a_skin_tone_without_an_emoji_is_drawn(phone, tmp_path, text):  # noqa: F811
    from unbubble.exporters.pdf_text import Fonts

    fonts = Fonts()
    fonts.start_document()
    assert fonts.original(fonts.runs(text)) == text
    phone.add(phone.one, "TONE", text, handle=phone.alex)
    assert not export(phone.read(), tmp_path / "out", options(["pdf"])).problems


# ---- Windows' limit for paths ---------------------------------------------------------------------


def test_long_paths_are_always_opened_in_the_long_form(phone, tmp_path, monkeypatch):  # noqa: F811
    """Windows refuses paths of 260 characters unless they start with a mark. Here that mark is a second
    slash, which means nothing on this system, and opening anything long without it fails."""
    import builtins
    import os
    import sys as system

    if system.platform == "win32":
        pytest.skip("Windows has the real limit")
    title = "A very long name for a conversation about nothing at all, really"
    phone.con.execute("UPDATE chat SET display_name = ? WHERE ROWID = ?", (title, phone.group))
    phone.attach(phone.add(phone.group, "A", "a", handle=phone.sam), "a photo with a rather long name as well.jpg")
    a = phone.read()
    out = tmp_path / ("o" * max(1, 175 - len(str(tmp_path))))

    def marked(path) -> str:
        return "/" + str(Path(path).absolute())

    for name, module in list(system.modules.items()):
        if name.startswith("unbubble") and hasattr(module, "longpath"):
            monkeypatch.setattr(module, "longpath", marked)
    refused = []

    def limited(real):
        def call(path, *args, **kw):
            if isinstance(path, (str, Path)) and len(str(path)) >= 260 and not str(path).startswith("//"):
                refused.append(str(path))
                raise FileNotFoundError(path)
            return real(path, *args, **kw)
        return call

    monkeypatch.setattr(builtins, "open", limited(open))
    for name in ("mkdir", "replace", "unlink", "stat"):
        monkeypatch.setattr(os, name, limited(getattr(os, name)))
    result = export(a, out, options(["rsmf", "txt", "json", "csv", "xlsx", "pdf"], settings={
        "rsmf": {"split": "week"}, "csv": {"files": "per_conversation"}, "xlsx": {"files": "per_conversation"}, "pdf": {"by_month": True}}))
    longest = max(len(str(p)) for p in result.root.rglob("*"))
    monkeypatch.undo()
    assert longest >= 260, longest
    assert not result.problems and not refused, refused[:3]
