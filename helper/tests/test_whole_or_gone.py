"""What was finished stays, what wasn't is gone, and what is checked or copied is what is there.

Synthetic data only. Run:  cd helper && pytest -q tests/test_whole_or_gone.py
"""

from __future__ import annotations

import asyncio
import csv
import errno
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unicodedata
from datetime import datetime, timezone
from html import unescape
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_documents import phone, save  # noqa: E402, F401
from test_evidence import run  # noqa: E402
from test_export_foundation import _pdf_text, data_dir  # noqa: E402, F401
from test_interface import _ended, rpc_calls, talk  # noqa: E402
from test_nothing_hidden import recording  # noqa: E402, F401

from unbubble import exporters as ex  # noqa: E402
from unbubble import provenance, record  # noqa: E402
from unbubble.archive import Archive  # noqa: E402
from unbubble.clock import Clock  # noqa: E402
from unbubble.exporters import bidi, evidence_text, export, pdf, rsmf  # noqa: E402
from unbubble.exporters.pdf_text import Fonts  # noqa: E402
from unbubble.options import ExportOptions, Selection  # noqa: E402
from unbubble.util import DiskNames, safe_filename  # noqa: E402

UTC = Clock("UTC")


def titled(phone, *titles, messages=1):  # noqa: F811
    """One conversation for each title, with a message in every month."""
    for n, title in enumerate(titles):
        a, b = phone.handle(f"+1312555{n:04d}"), phone.handle(f"+1313555{n:04d}")
        chat = phone.chat([a, b], name=title)
        for i in range(messages):
            phone.add(chat, f"M{n}-{i}", f"words of number {n}, {i}.", handle=a, at=datetime(2023 + i // 12, i % 12 + 1, 3, n, tzinfo=timezone.utc).timestamp())
    return phone.read()


def options(formats, **given):
    return ExportOptions.from_dict({"formats": formats, "time_zone": "UTC", **given})


# ---- one conversation never touches the files of another ------------------------------------------


@pytest.mark.parametrize("titles", [("A.part", "A"), ("A", "A.part")])
def test_a_conversation_that_fails_deletes_only_its_own_files(phone, tmp_path, monkeypatch, titles):  # noqa: F811
    archive, write = titled(phone, *titles), rsmf._Conversation.write

    def fail(self):
        if self.t["title"] == "A":
            raise ValueError("made up")
        return write(self)

    monkeypatch.setattr(rsmf._Conversation, "write", fail)
    root = save(archive, tmp_path / "out", ["rsmf"], problems=["A"])
    assert [p.name for p in (root / "RSMF").iterdir() if p.is_dir()] == ["A.part"]
    assert list((root / "RSMF/A.part").glob("*.rsmf")) and not list(root.glob("*.part"))


@pytest.mark.parametrize("fmt, settings", [
    ("rsmf", {}), ("pdf", {}), ("pdf", {"pdf": {"by_month": True}}), ("txt", {}), ("json", {}), ("csv", {}), ("xlsx", {}), ("html", {})])
def test_titles_that_look_like_unfinished_files_are_all_saved(phone, tmp_path, fmt, settings):  # noqa: F811
    titles = ["A", "A.part", "1.part", "2.part", "A.pdf", "A.pdf.part", "A.txt", "rsmf.part", "pdf.part", "Index of PDF files.csv"]
    archive = titled(phone, *titles, messages=2)
    root = save(archive, tmp_path / "out", [fmt], settings=settings)
    assert not list(root.glob("*.part"))
    if fmt == "pdf":
        files = [p for p in (root / "PDF").rglob("*.pdf") if p.is_file()]
        assert len(files) == len(titles) * (2 if settings else 1)
        text = {p: _pdf_text(p) for p in files}
        for n in range(len(titles)):
            assert sum(len(re.findall(rf"words\s+of\s+number\s+{n},", t)) for t in text.values()) == 2
    if fmt == "rsmf":
        assert len([p for p in (root / "RSMF").iterdir() if p.is_dir()]) == len(titles)


def test_a_pdf_in_several_files_that_has_no_folder_yet_deletes_none(phone, tmp_path, monkeypatch):  # noqa: F811
    """Something else can be at the name that the folder gets."""
    archive, place = titled(phone, "A", messages=2), pdf._Work.put_in_place

    def taken(self):
        (self.out_dir / self.base).mkdir()
        (self.out_dir / self.base / "other.txt").write_text("not ours")
        return place(self)

    monkeypatch.setattr(pdf._Work, "put_in_place", taken)
    root = save(archive, tmp_path / "out", ["pdf"], settings={"pdf": {"by_month": True}}, problems=["A"])
    assert (root / "PDF/A/other.txt").read_text() == "not ours"


# ---- names that a disk refuses ---------------------------------------------------------------------

NEWER = "\U0001fbff"  # no character yet, so no macOS that knows it either
EVERY = ["pdf", "txt", "rsmf", "json", "html", "csv", "xlsx", "attachments", "evidence"]


def files_of(root, folder):
    return sorted(p.name for p in (root / folder).iterdir())


@pytest.fixture()
def refuses(monkeypatch):
    """A disk that refuses these characters, like that of a Mac whose macOS doesn't know them yet."""
    make = tempfile.NamedTemporaryFile

    def refuse(characters):
        def file(*args, prefix=None, **kw):
            if set(prefix or "") & set(characters):
                raise OSError(errno.EILSEQ, "Illegal byte sequence")
            return make(*args, prefix=prefix, **kw)
        monkeypatch.setattr(tempfile, "NamedTemporaryFile", file)
    return refuse


@pytest.mark.parametrize("settings", [{}, {"pdf": {"by_month": True}}])
def test_a_title_the_disk_refuses_is_saved_under_another_name(phone, tmp_path, refuses, settings):  # noqa: F811
    refuses(NEWER)
    titles = [f"Family {NEWER}", "Family _", "\ufdd0x", "x", "\U0010ffff", "Zoë 👩\u200d💻"]
    root = save(titled(phone, *titles, messages=2), tmp_path / "out", EVERY, settings=settings)
    names = ["Family _", "Family _ (2)", "Untitled", "Zoë 👩\u200d💻", "x", "x (2)"]
    for folder, suffix in (("PDF", "" if settings else ".pdf"), ("Text", ".txt"), ("Data/json", ".json"), ("RSMF", "")):
        found = [unicodedata.normalize("NFC", n) for n in files_of(root, folder) if n != ex.PDF_INDEX]
        assert found == sorted(n + suffix for n in names), folder
    kept = {json.loads(p.read_text(encoding="utf-8"))["thread"]["title"] for p in (root / "Data/json").iterdir()}
    assert kept == set(titles)
    assert files_of(tmp_path, "out") == sorted([root.name, f"{root.name}.zip", f"{root.name}.zip.sha256"])  # nothing of the asking is left


def test_an_attachment_and_a_device_the_disk_refuses(phone, tmp_path, refuses):  # noqa: F811
    refuses(NEWER)
    a, b = phone.handle("+13145550001"), phone.handle("+13155550001")
    phone.contacts.append(("ana", f"Ana {NEWER}", ["+13145550001"]))
    row = phone.add(phone.chat([a, b], name="Work"), "M", "words", handle=a)
    names = ["a\ufdd0.jpg", f"{NEWER}.jpg", f"b.{NEWER}"]
    for name in names:
        phone.attach(row, name)
    archive = phone.read()
    about = archive.dir / "manifest.json"
    about.write_text(json.dumps({**archive.manifest, "device_name": f"My {NEWER} phone"}), encoding="utf-8")
    result = export(archive, tmp_path / "out", options(EVERY))
    assert not result.problems and not result.incomplete
    assert result.root.name.startswith("My _ phone — ")
    files = files_of(result.root, "Attachments/Work")
    assert [re.sub(r".* Ana _ \d+-", "", f) for f in files] == ["a.jpg", "_.jpg", "b._"]
    with open(result.root / "Attachments index.csv", encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert [r["original_name"] for r in rows] == names and {r["state"] for r in rows} == {"copied"}
    assert NEWER in (result.root / "Export report.txt").read_text(encoding="utf-8")
    assert ex.preview_pdf(archive, options(["pdf"]))["pages"]


def test_the_disk_is_asked_and_not_the_tables_of_python(tmp_path, refuses):
    """An older macOS than Python: 🫨 is a character here, and there it isn't."""
    refuses("🫨")
    on_disk = DiskNames(tmp_path)
    assert on_disk("Zoë 🫨 你好") == "Zoë _ 你好" and on_disk("🫨") == "_"
    assert DiskNames(tmp_path / "isn't there")("Zoë 🫨") == "Zoë _"
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("name", [f"Family {NEWER}", "\u0378", "\ufdd0x\ufffe", "\U0010ffff.jpg", "half \ud83d", "👩\u200d💻 Zoë"])
def test_this_disk_takes_the_names_that_are_made_for_it(tmp_path, name):
    """The real answer of whatever disk the tests run on."""
    made = DiskNames(tmp_path)(safe_filename(name))
    (tmp_path / made).write_text("x")
    assert len(list(tmp_path.iterdir())) == 1
    assert made == name or "👩" not in name


# ---- what a person is told to run ------------------------------------------------------------------


@pytest.mark.parametrize("name", ["$(touch x)", "`touch x`", "'; touch x; '", '"; touch x; "', "%PATH%", "& calc", "Ana’s iPhone", "-rf"])
def test_no_command_has_a_name_in_it(phone, tmp_path, monkeypatch, name):  # noqa: F811
    """No way of quoting is right for sh, PowerShell and cmd at once, so there is nothing to quote."""
    seen, write = [], evidence_text.how_to_check
    monkeypatch.setattr(evidence_text, "how_to_check", lambda facts: seen.append(write({**facts, "export": {**facts["export"], "folder": name}})) or seen[-1])
    export(talk(phone), tmp_path / "out", options(["json", "evidence"]))
    commands = [unescape(c) for c in re.findall(r"<pre>(.*?)</pre>", seen[0], re.S)]
    assert "unbubble verify . --expect THE-HASH-YOU-NOTED" in commands
    assert not [c for c in commands if name in c]


def test_the_command_to_check_works_in_the_folder(phone, tmp_path, monkeypatch, capsys):  # noqa: F811
    result = export(talk(phone), tmp_path / "it's $(here) & 100%", options(["json", "evidence"]))
    monkeypatch.chdir(result.root)
    assert run(capsys, "verify", ".", "--expect", result.record["sha256"])[0] == 0


# ---- a check is of one file, from the beginning to the end -----------------------------------------


@pytest.mark.skipif(os.name == "nt", reason="Windows doesn't replace a file that is open")
@pytest.mark.parametrize("how", ["another ZIP", "in place", "deleted", "the same again"])
def test_a_zip_that_changes_during_the_check_gets_no_result(phone, tmp_path, monkeypatch, how):  # noqa: F811
    a = talk(phone)
    first, second = (Path(export(a, tmp_path / d, options([f, "evidence"])).record["package"]) for d, f in (("one", "json"), ("two", "csv")))
    opened = record.zipfile.ZipFile

    def meanwhile(*args, **kw):
        if how == "another ZIP":
            os.replace(second, first)
        elif how == "in place":
            with open(first, "r+b") as fh:
                fh.write(b"PK")
                fh.seek(0, 2)
                fh.write(b"\0")
        elif how == "deleted":
            first.unlink()
        else:
            shutil.copyfile(first, second)
            os.replace(second, first)
        return opened(*args, **kw)

    monkeypatch.setattr(record.zipfile, "ZipFile", meanwhile)
    if how == "the same again":
        assert record.verify(first).ok
    else:
        with pytest.raises(record.ChangedMeanwhile, match="while it was being checked"):
            record.verify(first)


def test_the_second_list_is_read_once(phone, tmp_path, monkeypatch):  # noqa: F811
    root = export(talk(phone), tmp_path / "out", options(["json", "evidence"])).root
    times, opened = [], record._Folder.open
    monkeypatch.setattr(record._Folder, "open", lambda self, name: times.append(name) or opened(self, name))
    assert record.verify(root).ok and times.count(record.MANIFEST) == 1


# ---- options that were printed can be used -----------------------------------------------------------


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16"])  # the last is what Windows PowerShell saves
def test_options_that_a_dry_run_prints_are_read_back(phone, tmp_path, capsys, encoding):  # noqa: F811
    a, saved = talk(phone), tmp_path / "saved.json"
    chosen = ("export", a.id, "--formats", "pdf,csv", "--conversation", "Trip", "--time-zone", "Europe/London", "--set", "pdf.page_size=a4")
    code, printed = run(capsys, *chosen, "--dry-run", "--json")
    assert code == 0
    saved.write_text(printed, encoding=encoding)
    code, again = run(capsys, "export", a.id, "--options", saved, "--dry-run", "--json")
    assert code == 0 and json.loads(again)["options"] == json.loads(printed)["options"]
    code, done = run(capsys, "export", a.id, "--options", saved, "--out", tmp_path / "out", "--json")
    assert code == 0 and (Path(json.loads(done)["path"]) / "PDF/Trip.pdf").is_file()
    wrong = json.loads(printed)
    wrong["options"].setdefault("settings", {})["evidence"] = {"sign_password": "open-sesame"}
    saved.write_text(json.dumps(wrong))
    code, out = run(capsys, "export", a.id, "--options", saved, "--json")
    assert code == 2 and "UNBUBBLE_EVIDENCE_SIGN_PASSWORD" in out and "open-sesame" not in out


# ---- an archive is whole before it is hashed ---------------------------------------------------------


@pytest.mark.skipif(os.name == "nt", reason="needs a second reader of a file that is deleted at the end")
def test_an_archive_that_isnt_all_in_its_file_is_never_ready(phone, tmp_path, monkeypatch):  # noqa: F811
    readers, whole = [], provenance.into_one_file

    def read_by_another(con):
        con.execute("PRAGMA busy_timeout = 0")
        path = con.execute("PRAGMA database_list").fetchone()[2]
        readers.append(sqlite3.connect(path))
        readers[0].execute("BEGIN")
        readers[0].execute("SELECT COUNT(*) FROM messages").fetchone()
        con.execute("CREATE TABLE later (x)")
        con.commit()
        return whole(con)

    monkeypatch.setattr(provenance, "into_one_file", read_by_another)
    phone.add(phone.one, "A", "a", handle=phone.alex)
    with pytest.raises(OSError, match="written completely"):
        phone.read()
    readers[0].close()


# ---- searching in a selection ------------------------------------------------------------------------


def test_a_search_in_a_selection_finds_only_what_is_in_it(phone):  # noqa: F811
    archive = talk(phone)
    chosen = archive.select(Selection(messages=(1, 2)), UTC)
    page = chosen.find(Selection(), UTC)
    assert page["total"] == 2 and sorted(h["id"] for h in page["hits"]) == [1, 2]
    assert sorted(h["id"] for h in chosen.search("talk")) == [1, 2]
    assert not chosen.locate(1, 3)["messages"] and chosen.locate(1, 2)["messages"]
    chosen.close()


# ---- times and text as they are ------------------------------------------------------------------------


def test_an_offset_with_seconds_is_whole():
    old = datetime(1900, 1, 1, tzinfo=timezone.utc).timestamp() * 1000
    assert Clock("Asia/Kolkata").offset(int(old)) == "UTC+05:21:10"
    assert Clock("Asia/Kolkata").offset(1_700_000_000_000) == "UTC+05:30" and UTC.offset(1_700_000_000_000) == "UTC+00:00"


def drawn(text):
    """What copying a line out of the PDF gives."""
    fonts = Fonts.get()
    return "".join(fonts.original(line.runs) for line in fonts.wrap(text, 10, 500))


def test_a_character_reserved_for_programs_is_drawn_and_counted():
    fonts = Fonts.get()
    for text in ("a\ufdd0b\ufdd1c", "a\ufdd0b \ufdd1ש"):
        fonts.start_document()
        fonts.note(text)
        assert drawn(text) == text and set(fonts.undrawn) == {"\ufdd0", "\ufdd1"}
    fonts.start_document()
    marked = bidi.isolated("שלום\nplain")  # the marks of our own are neither
    fonts.note(marked)
    assert drawn(marked) == "םולשplain" and not fonts.undrawn and not fonts.substituted


def test_marks_on_a_letter_are_copied_in_the_order_they_were_written():
    for marks in ("\u0300\u0301", "\u0301\u0300", "\u0323\u0301\u0300", "\u0301\u200d\u0300"):
        assert drawn(f"x{marks}y") == f"x{marks}y"
    assert drawn("a\u0300\u0301 ש") == "a\u0300\u0301 ש"


def test_a_long_text_without_a_change_of_font_can_be_stopped():
    fonts, asked = Fonts.get(), []
    was, fonts.check_stop = fonts.check_stop, lambda: asked.append(1)
    try:
        fonts.runs("é" * 60_000)
    finally:
        fonts.check_stop = was
    assert len(asked) >= 5


# ---- stopping leaves nothing, or says what it leaves ------------------------------------------------------


def stopped(archive, out, monkeypatch, formats=("json",)):  # noqa: F811
    """An export that is stopped when its first format is written."""
    stop, finish = [], ex.copy_attachments
    monkeypatch.setattr(ex, "copy_attachments", lambda *a, **kw: (finish(*a, **kw), stop.append(1)))
    export(archive, out, options(list(formats)), stop=lambda: bool(stop))


def test_files_that_cant_be_deleted_are_named(phone, tmp_path, monkeypatch):  # noqa: F811
    def in_use(path, *a, **kw):
        raise PermissionError(13, "in use")

    archive = talk(phone)
    monkeypatch.setattr("time.sleep", lambda s: None)
    monkeypatch.setattr(shutil, "rmtree", in_use)
    with pytest.raises(ex.ExportFailed) as e:
        stopped(archive, tmp_path / "out", monkeypatch)
    left = next((tmp_path / "out").iterdir())
    assert left == e.value.left and "was stopped" in str(e.value) and f"couldn't be deleted. Another program may have one open. Delete this yourself: {left}" in str(e.value)


def test_the_page_isnt_told_that_files_are_gone_when_they_arent(phone, tmp_path, monkeypatch):  # noqa: F811
    a = talk(phone)

    def cant(archive, dest, options, *args, **kw):
        raise ex.NotRemoved(PermissionError(13, "in use"), [tmp_path / "out/left"])

    monkeypatch.setattr(ex, "export", cant)

    async def scenario(call, hub, replies):
        await call("export.start", archive_id=a.id, destination=str(tmp_path / "out"), options={"formats": ["json"]})
        await call("job.cancel")
        await _ended(hub)
        last = [r for r in replies if "event" in r][-1]
        assert last["event"] == "export.failed" and "couldn't be deleted" in last["data"]["message"] and "left" in last["data"]["message"]

    rpc_calls(scenario)


def test_an_unfinished_zip_is_deleted_on_the_second_try(phone, tmp_path, monkeypatch):  # noqa: F811
    stop, real = [], record.remove
    opened = record.zipfile.ZipFile.open

    def in_the_middle(self, name, mode="r", **kw):
        if mode == "w":
            stop.append(1)
        return opened(self, name, mode, **kw)

    def in_use(path, *a):
        monkeypatch.setattr(record, "remove", real)
        raise PermissionError(13, "in use")

    a = talk(phone)
    monkeypatch.setattr(record.zipfile.ZipFile, "open", in_the_middle)
    monkeypatch.setattr(record, "remove", in_use)
    with pytest.raises(ex.Stopped):
        export(a, tmp_path / "out", options(["json", "evidence"]), stop=lambda: bool(stop))
    assert list((tmp_path / "out").iterdir()) == []


def test_stopping_in_the_last_step_of_the_last_format_is_heard(phone, tmp_path, monkeypatch):  # noqa: F811
    stop, write = [], rsmf._Conversation.write
    monkeypatch.setattr(rsmf._Conversation, "write", lambda self: (write(self), stop.append(1))[0])
    phone.add(phone.one, "A", "a", handle=phone.alex)
    with pytest.raises(ex.Stopped):
        export(phone.read(), tmp_path / "out", options(["rsmf"]), stop=lambda: bool(stop))
    assert list((tmp_path / "out").iterdir()) == []


# ---- the last whole copy --------------------------------------------------------------------------------------


def test_a_retry_keeps_the_only_copy_of_the_first_reading(recording, monkeypatch):  # noqa: F811
    from unbubble import recording as rec

    recording.close()
    folder, replace, broken = recording.dir, os.replace, []
    first = (folder / "recording.json").read_bytes()

    def refuse(src, dst):
        if Path(dst).name == "manifest.json" or Path(src).name.startswith("recording.json.old"):
            raise PermissionError(13, "in use")
        replace(src, dst)

    with monkeypatch.context() as patch:
        patch.setattr(rec.os, "replace", refuse)
        for text in ("hello!", "hello again!"):
            with pytest.raises(rec.RecordingError):
                rec.update_archive(folder, edits={"0": text})
            broken.append([p.name for p in folder.glob("recording.json.old*") if p.read_bytes() == first])
    assert all(broken), broken
    rec.update_archive(folder, edits={"0": "hello!"})
    assert not list(folder.glob("*.old*"))
    a = Archive(recording.id)
    assert next(a.iter_thread(1))["text"] == "hello!"
    a.close()


# ---- how exports ended -----------------------------------------------------------------------------------------


def test_a_new_export_doesnt_hide_how_the_last_one_ended(phone, tmp_path):  # noqa: F811
    a = talk(phone)

    async def scenario(call, hub, replies):
        for n in range(2):
            await call("export.start", archive_id=a.id, destination=str(tmp_path / f"out{n}"), options={"formats": ["json"]})
            await _ended(hub)
        hello = (await call("hello"))["result"]
        first, second = hello["ended_exports"]
        assert "out0" in first["data"]["path"] and "out1" in second["data"]["path"] and hello["last_export"] == second
        await call("export.acknowledge", export_id=second["id"])
        assert (await call("hello"))["result"]["ended_exports"] == [first]
        await call("export.acknowledge", export_id=first["id"])
        hello = (await call("hello"))["result"]
        assert hello["ended_exports"] == [] and hello["last_export"] is None

    rpc_calls(scenario)
