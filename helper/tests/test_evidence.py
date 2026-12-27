"""The evidence record: hashes of sources and exports, the log, signing, the ZIP and `verify`.

Synthetic data only. Run:  cd helper && pytest -q tests/test_evidence.py
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import plistlib
import re
import shutil
import sqlite3
import subprocess
import sys
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import make_fixture  # noqa: E402
from test_export_foundation import V1_SCHEMA, data_dir  # noqa: E402, F401
from test_export_truth import Phone  # noqa: E402

from unbubble import device_store, provenance, record  # noqa: E402
from unbubble.archive import Archive  # noqa: E402
from unbubble.contacts import ContactBook  # noqa: E402
from unbubble.exporters import evidence, export  # noqa: E402
from unbubble.normalize import normalize  # noqa: E402
from unbubble.options import ExportOptions  # noqa: E402
from unbubble.settings import OptionsError  # noqa: E402

SERIAL, UDID, NUMBER, IMEI = "F2LTESTSERIAL", "00008140-000A1B2C3D4E5F60", "+1 (312) 555-0100", "350000000000017"
IPHONE = {"method": "iphone_usb", "encrypted_backup": True, "device": provenance.device_info(
    {"DeviceName": "Test iPhone", "ProductType": "iPhone18,1", "ProductVersion": "26.0.1", "BuildVersion": "23A355", "SerialNumber": SERIAL,
     "PhoneNumber": NUMBER, "InternationalMobileEquipmentIdentity": IMEI}, {"TotalDiskCapacity": 256_000_000_000}, model="iPhone 17 Pro", udid=UDID)}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture()
def phone(tmp_path, data_dir):  # noqa: F811
    """Alex with a photo, and Sam with another one."""
    p = Phone(tmp_path / "phone")
    for n, (name, number) in enumerate((("Alex Kim", "+13125550111"), ("Sam Reyes", "+13125550122"))):
        h = p.handle(number)
        chat = p.chat([h])
        p.contacts.append((str(n), name, [number]))
        p.add(chat, f"M{n}a", f"hello from {name}", handle=h)
        p.attach(p.add(chat, f"M{n}b", "a photo", handle=h), f"{name.split()[0]}.jpg", data=make_fixture._jpeg_bytes((n * 90, 20, 20)))
    return p


def read(p: Phone, acquisition=None, **kw) -> Archive:
    p.con.commit()
    book = ContactBook()
    for contact in p.contacts:
        book.add(*contact)
    d = Archive.create("iphone", "test", {"device_name": "Test iPhone", "model": "iPhone 17 Pro", "ios": "26.0.1", "udid": UDID})
    normalize(p.db, d / "archive.db", book, lambda f: p.files / f, source_label="iphone", acquisition=acquisition or IPHONE, **kw)
    Archive.finalize(d)
    return Archive(d.name)


def save(archive, out: Path, formats=("json", "html"), selection=None, **settings):
    settings = {"package": False, **settings}
    return export(archive, out, ExportOptions.from_dict({
        "formats": [*formats, "evidence"], "selection": selection or {}, "time_zone": "America/Chicago", "settings": {"evidence": settings}}))


@pytest.fixture()
def saved(phone, tmp_path):
    return save(read(phone), tmp_path / "out", package=True)


def manifest(root: Path) -> dict:
    return json.loads((root / record.MANIFEST).read_text(encoding="utf-8"))


def log(root: Path) -> str:
    return (root / evidence.LOG).read_text(encoding="utf-8")


# ---- what was read ------------------------------------------------------------------------------


def test_the_archive_has_the_hash_of_every_file_it_was_made_from(tmp_path, data_dir):  # noqa: F811
    fx = tmp_path / "fixture"
    make_fixture.build(fx)
    db, book = fx / "HomeDomain/Library/SMS/sms.db", fx / "HomeDomain/Library/AddressBook/AddressBook.sqlitedb"
    before = {f: (sha(f), f.stat().st_mtime_ns) for f in (db, book)}
    listing = sorted(str(p) for p in fx.rglob("*"))
    d = Archive.create("import", "x")
    normalize(db, d / "archive.db", ContactBook.from_ios(book), lambda f: fx / "MediaDomain" / f.removeprefix("~/"), source_label="x")
    Archive.finalize(d)
    a = Archive(d.name)
    found = {f.name: f for f in a.sources()}
    assert found["HomeDomain/Library/SMS/sms.db"].sha256 == sha(db)
    assert found["HomeDomain/Library/AddressBook/AddressBook.sqlitedb"].sha256 == sha(book)
    stored = [r["src_path"] for r in a.con.execute("SELECT src_path FROM attachments WHERE NOT missing")]
    assert stored and {found[provenance.source_name(Path(p))].sha256 for p in stored} == {sha(Path(p)) for p in stored}
    # Nothing next to the source was touched, and no copy of it stays behind.
    assert before == {f: (sha(f), f.stat().st_mtime_ns) for f in (db, book)} and listing == sorted(str(p) for p in fx.rglob("*"))
    assert not list((data_dir / "tmp").iterdir())
    assert a.manifest["archive_sha256"] == sha(a.dir / "archive.db")


def test_changes_still_in_the_write_ahead_log_are_read_and_hashed(phone):
    phone.con.commit()
    phone.con.execute("PRAGMA journal_mode = WAL")
    phone.add(1, "LATE", "only in the log", handle=1)
    phone.con.commit()
    wal = phone.db.with_name("sms.db-wal")
    assert wal.stat().st_size
    expected = {"messages_database": sha(phone.db), "messages_database_log": sha(wal)}
    a = read(phone)
    assert {f.role: f.sha256 for f in a.sources() if f.role != "attachment"} == expected
    assert a.con.execute("SELECT text FROM messages WHERE guid = 'LATE'").fetchone()[0] == "only in the log"


def test_a_database_that_keeps_changing_has_no_hash_but_is_read_whole(phone, monkeypatch):
    ticks = iter(range(1000))
    monkeypatch.setattr(provenance, "_state", lambda files: [(1, next(ticks), 1) if f == phone.db else None for f in files])
    monkeypatch.setattr(provenance.time, "sleep", lambda s: None)
    a = read(phone)
    db = next(f for f in a.sources() if f.role == "messages_database")
    assert db.sha256 is None and "isn't known" in db.note and re.search(r"[0-9a-f]{64}", db.note)
    assert a.con.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 4


def test_photos_that_did_not_change_are_not_read_again(phone, tmp_path, monkeypatch):
    kept = tmp_path / "hashes.db"
    first = {f.name: f for f in read(phone, remember_hashes=kept).sources() if f.role == "attachment"}
    changed = phone.files / "1"
    changed.write_bytes(b"another photo")
    reads = []
    real = provenance.read_file
    monkeypatch.setattr(provenance, "read_file", lambda path, role, **kw: reads.append(path.name) or real(path, role, **kw))
    again = {f.name: f for f in read(phone, remember_hashes=kept).sources() if f.role == "attachment"}
    assert reads == ["1"]
    for name, f in again.items():
        if name.endswith("/1"):
            assert f.sha256 == sha(changed) != first[name].sha256
        else:
            assert (f.sha256, f.hashed) == (first[name].sha256, first[name].hashed)


def test_contacts_that_cannot_be_read_are_reported_and_cost_only_names(phone, tmp_path):
    broken = tmp_path / "AddressBook.sqlitedb"
    broken.write_bytes(b"not a database" * 100)
    book = ContactBook.from_ios(broken)
    assert len(book) == 0 and book.sources[0].sha256 == sha(broken) and "names may be missing" in book.sources[0].note


def test_when_the_phone_last_changed_the_database_comes_from_its_index():
    blob = plistlib.dumps({"$objects": ["$null", {"LastModified": 1_700_000_000, "Size": 5}, "Library/SMS/sms.db"]}, fmt=plistlib.FMT_BINARY)
    assert device_store._modified_on_phone(blob) == 1_700_000_000_000
    assert device_store._modified_on_phone(b"junk") is device_store._modified_on_phone(None) is None


def test_the_files_of_a_backup_are_hashed_as_they_arrived(data_dir, monkeypatch):  # noqa: F811
    """What a capture hands on: the index as the phone sent it, and the database's own date."""
    import pyiosbackup

    root = device_store.device_dir(UDID)
    (root / "ab").mkdir(parents=True)
    (root / "ab/abcd").write_bytes(b"messages")
    (root / "Manifest.plist").write_bytes(b"plist")
    con = sqlite3.connect(root / "Manifest.db")
    con.execute("CREATE TABLE Files (fileID TEXT, domain TEXT, relativePath TEXT, flags INTEGER, file BLOB)")
    con.execute("INSERT INTO Files VALUES ('abcd', 'HomeDomain', 'Library/SMS/sms.db', 1, ?)", (plistlib.dumps({"$objects": [{"LastModified": 1_700_000_000}]}),))
    con.commit()
    con.close()
    expected = {name: sha(root / name) for name in ("Manifest.db", "Manifest.plist")}
    fake = type("B", (), {"keybag": None, "_manifest_db": type("M", (), {"path": str(root / "Manifest.db")})})
    monkeypatch.setattr(pyiosbackup.Backup, "from_path", lambda *a: fake)
    found = device_store.unpack_new_files(UDID, "")
    assert found["files"] == 1 and {f.name: f.sha256 for f in found["index"]} == expected and found["database_modified"] == 1_700_000_000_000


def test_the_serial_number_never_reaches_the_page_or_the_other_formats(phone, tmp_path):
    a = read(phone)
    assert a.acquisition()["device"]["serial"] == SERIAL
    assert not re.search(f"{SERIAL}|{IMEI}", json.dumps([a.summary(), a.manifest, Archive.list_all()]))
    root = save(a, tmp_path / "out", ("json", "csv", "html", "pdf"), prepared_by="Jo Preparer", reference="24-CV-118").root
    for f in root.rglob("*"):
        if f.is_file() and f.parent.name != "Evidence":
            assert not re.search(rb"%s|%s|Jo Preparer|24-CV-118" % (SERIAL.encode(), IMEI.encode()), f.read_bytes()), f


# ---- the record ---------------------------------------------------------------------------------


def test_every_file_is_in_the_list_and_standard_tools_accept_it(saved):
    root = saved.root
    listed, bad = record.parse_sums((root / record.SUMS).read_text(encoding="utf-8"))
    on_disk = {p.relative_to(root).as_posix(): sha(p) for p in root.rglob("*") if p.is_file()}
    assert not bad and {**listed, record.SUMS: sha(root / record.SUMS)} == on_disk
    assert {f["path"]: f["sha256"] for f in manifest(root)["files"]} == {k: v for k, v in listed.items() if k != record.MANIFEST}
    assert saved.record["sha256"] == sha(root / record.SUMS)
    tool = next((t for t in (["sha256sum", "-c"], ["shasum", "-a", "256", "-c"]) if shutil.which(t[0])), None)
    if tool:
        done = subprocess.run([*tool, record.SUMS], cwd=root, capture_output=True, text=True)
        assert done.returncode == 0 and done.stdout.count(": OK") == len(listed)


def test_the_log_says_how_it_was_made_and_what_is_missing(phone, tmp_path):
    phone.con.execute("INSERT INTO message (guid, text, is_from_me, date) VALUES ('LOST', 'in no chat', 1, 0)")
    a = read(phone)
    root = save(a, tmp_path / "out", selection={"threads": [1], "start": "2020-01-01"}, note="Second copy").root
    text = log(root)
    for expected in (SERIAL, UDID, NUMBER, IMEI, "iPhone 17 Pro", "iOS version: 26.0.1", "iOS build: 23A355", "256,000,000,000", "America/Chicago", "UTC-0",
                     sha(phone.db), "not linked to any conversation: 1", "after decryption", "Second copy", "Person who made this export:                  ____",
                     "Messages left out by the filter: 2", "Not known: "):
        assert expected in text, expected
    # Files of messages that the filter left out are counted, and nothing about them is told.
    assert "1 more photos and files belong to messages that aren't in this export" in text
    data = manifest(root)
    assert [f["name"].rpartition("/")[2] for f in data["sources"]["files"] if f["role"] == "attachment"] == ["0"]
    assert "Sam" not in text + json.dumps(data)
    assert data["export"]["messages"] == 2 and data["archive"]["unchanged_since_read"] is True and data["export"]["options"]["selection"]["threads"] == [1]


def test_personal_details_can_be_left_out(phone, tmp_path):
    root = save(read(phone), tmp_path / "out", personal_details=False).root
    everything = b"".join(f.read_bytes() for f in (root / "Evidence").iterdir())
    folder = provenance.source_name(tmp_path)  # as the record writes it: from ~ on, and with / on Windows too
    for private in (SERIAL, UDID, NUMBER, IMEI, folder, str(tmp_path), json.dumps(str(tmp_path))[1:-1], tmp_path.as_posix()):
        assert private.encode() not in everything, private
    assert "Left out by choice: " in log(root) and "iPhone 17 Pro" in log(root)
    assert "device_withheld" in manifest(root) and any(
        f["name"].startswith(folder + "/") for f in manifest(save(read(phone), tmp_path / "out2").root)["sources"]["files"])


@pytest.mark.parametrize("path", [
    "/Users/jo dee/Library/Application Support/x/AddressBook.sqlitedb", "/Users/jo's \"dee/AddressBook.sqlitedb", "C:\\Users\\jo dee\\AddressBook.sqlitedb",
    "\\\\?\\C:\\Users\\jo's\\AddressBook.sqlitedb", "\\\\server\\jo dee\\AddressBook.sqlitedb"])
def test_no_folder_stays_in_a_remark_when_personal_details_are_left_out(phone, tmp_path, path):
    """An archive keeps what the system said when a file couldn't be read."""
    a = read(phone)
    said = PermissionError(13, "Permission denied", path)
    a.con.execute("INSERT INTO sources (role, name, note) VALUES ('contacts_database', 'HomeDomain/Library/AddressBook/AddressBook.sqlitedb', ?)",
                  (f"It couldn't be read, so its names are missing: {said}",))
    a.con.commit()
    root = save(a, tmp_path / "out", personal_details=False).root
    everything = "".join(f.read_text(encoding="utf-8") for f in (root / "Evidence").iterdir())
    assert "Permission denied" in everything and "couldn't be read, so its names are missing" in log(root) and "AddressBook.sqlitedb" in log(root)
    for private in ("jo", "Users", "server", "Application Support"):
        assert not re.search(rf"\b{private}\b", everything), private
    assert "jo" in log(save(a, tmp_path / "all").root).partition("names are missing")[2].partition("\n")[0]


def test_a_conversation_that_fails_doesnt_tell_the_folder(phone, tmp_path, monkeypatch):
    from unbubble.exporters import jsoncsv

    def failing(*_):
        raise PermissionError(13, "Permission denied", "C:\\Users\\jo dee\\Desktop\\Alex.csv.part")

    a = read(phone)
    monkeypatch.setattr(jsoncsv, "_message_values", failing)
    result = save(a, tmp_path / "out", ["csv"], personal_details=False)
    assert "Permission denied: 'Alex.csv.part'" in result.problems[0].reason
    written = [log(result.root), json.dumps(manifest(result.root)), (result.root / "Export report.txt").read_text(encoding="utf-8")]
    assert all("Alex.csv.part" in x and "jo dee" not in x for x in written)


@pytest.mark.parametrize("folder", ["/Users/jo dee/Desktop/", "C:\\Users\\jo dee\\Desktop\\", "/Users/jo dee/" + "long folder/" * 30])
def test_a_pdf_that_couldnt_be_signed_doesnt_tell_the_folder(phone, tmp_path, monkeypatch, certificate, folder):
    def failing(path, _):
        raise PermissionError(13, "Permission denied", f"{folder}{path.name}.part")

    monkeypatch.setattr(evidence.signing, "sign_pdf", failing)
    result = save(read(phone), tmp_path / "out", ["pdf"], personal_details=False, sign_certificate=str(certificate), sign_password="open-sesame")
    assert "Permission denied: 'Alex Kim.pdf.part'" in result.problems[0].reason
    written = [log(result.root), json.dumps(manifest(result.root)), (result.root / "Export report.txt").read_text(encoding="utf-8")]
    assert all("Alex Kim.pdf.part" in x and "jo dee" not in x for x in written)


@pytest.mark.parametrize("name", ["[[", "[[[ and ] more", "a ] b [ c", "[x [y] z]", "\\{[{"])
def test_brackets_in_a_name_never_end_the_declaration_early(phone, tmp_path, name):
    root = save(read(phone), tmp_path / "out", prepared_by=name).root
    text = (root / evidence.DECLARATION).read_text(encoding="utf-8")
    depth, ends = 0, []
    for m in re.finditer(r"\\.|[{}]", text, re.S):
        depth += {"{": 1, "}": -1}.get(m[0], 0)
        if m[0] == "}" and depth == 0:
            ends.append(m.end())
    assert depth == 0 and ends == [len(text.rstrip())]


def test_an_archive_from_before_says_what_is_not_known(tmp_path, data_dir):  # noqa: F811
    d = Archive.create("import", "old", {"device_name": "Old"})
    con = sqlite3.connect(d / "archive.db")
    con.executescript(V1_SCHEMA)
    con.commit()
    con.execute("INSERT INTO people VALUES (1, 'k', 'Ana', '[\"+15550001\"]', 1)")
    con.execute("INSERT INTO threads VALUES (1, 'p:k', 'Ana', 0, '[\"SMS\"]', '[1]', 1, 0, 1000, 1000, 'x', 0)")
    con.execute("INSERT INTO messages VALUES (1,1,'A',1000,0,1,'hello',NULL,'SMS','message',NULL,NULL,NULL,NULL,NULL,0,0,NULL,NULL,0)")
    con.commit()
    con.close()
    before = sha(d / "archive.db")
    path = d / "manifest.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), "status": "ready", "format_version": 1}))
    a = Archive(d.name)
    assert a.sources() is None and a.acquisition() == {}
    root = save(a, tmp_path / "out").root
    assert "didn't record the hashes of the files it read" in log(root) and manifest(root)["sources"] == {
        "recorded": False, "files": [], "attachments_not_in_this_export": 0}
    assert manifest(root)["archive"]["unchanged_since_read"] is None and sha(d / "archive.db") == before
    assert record.verify(root).ok


def test_a_photo_changed_after_reading_is_reported(phone, tmp_path):
    a = read(phone)
    (phone.files / "0").write_bytes(b"\xff\xd8 something else")
    result = save(a, tmp_path / "out")
    assert [p.kind for p in result.problems] == ["attachment"] and "isn't the same any more" in result.problems[0].reason
    assert "isn't the same any more" in (result.root / "Export report.txt").read_text(encoding="utf-8") and "no longer the same" in log(result.root)
    assert record.verify(result.root).ok


def test_the_words_promise_nothing(saved):
    words = " ".join(p.read_text(encoding="utf-8") for p in [saved.root / evidence.HOW_TO, *(saved.root / "Evidence").iterdir()]).lower()
    assert "certified" not in words and "tamper" not in words and "admissible" not in words and "guarantee" not in words
    draft = (saved.root / evidence.DECLARATION).read_text()
    assert "DRAFT" in draft and "lawyer" in draft and "____" in draft and draft.isascii()
    assert draft.count("{") - draft.count("\\{") == draft.count("}") - draft.count("\\}")


def test_a_corrected_recording_says_so(tmp_path, data_dir):  # noqa: F811
    from unbubble.recording import ReadMessage, RecordingResult, update_archive, write_archive

    video = tmp_path / "screen.mp4"
    video.write_bytes(b"a video")
    messages = [ReadMessage(t, False, "Ana", None) for t in ("helo", "bye", "noise")]
    archive_id = write_archive(RecordingResult("Ana", False, messages, datetime(2026, 1, 2, 3, 4), 1, 1, 1.0, ["One part was blurred"]), "screen.mp4", video)
    for edits in ({"0": "hello", "1": "bye"}, {"2": None}):
        update_archive(Archive(archive_id).dir, edits=edits)
    a = Archive(archive_id)
    assert [(f.role, f.name, f.sha256) for f in a.sources()] == [("screen_recording", "screen.mp4", sha(video))]
    root = save(a, tmp_path / "out").root
    text, archive = log(root), manifest(root)["archive"]
    assert "Messages corrected: 1; messages removed: 1." in text and "can make mistakes" in text and "One part was blurred" in text
    assert "The same as when the messages were read: no. Messages, names or dates were corrected by hand in Unbubble" in text
    assert archive["sha256_when_read"] in text and archive["sha256_when_read"] != archive["sha256"] == sha(a.dir / "archive.db")
    assert archive["written_again_after_corrections"] and archive["unchanged_since_written"] and not archive["unchanged_since_read"]


# ---- checking -----------------------------------------------------------------------------------


def test_an_untouched_export_matches_as_folder_and_as_zip(saved):
    package = Path(saved.record["package"])
    assert package.parent == saved.root.parent and sha(package) == saved.record["package_sha256"]
    for path in (saved.root, saved.root / record.SUMS, package):
        r = record.verify(path)
        assert r.ok and r.matching == r.listed == saved.record["files"] and r.record_sha256 == saved.record["sha256"]
    assert record.verify(package, saved.record["package_sha256"].upper()).as_expected and record.verify(package, saved.record["sha256"]).ok
    side = package.with_name(package.name + ".sha256").read_text(encoding="utf-8")
    assert side == f"{sha(package)}  {package.name}\n"
    assert zipfile.ZipFile(package).testzip() is None


VICTIM = "Data/threads.json"


@pytest.mark.parametrize("what", ["changed", "missing", "added", "renamed", "moved", "case", "linked", "swapped", "emptied"])
def test_verify_catches(saved, what):
    if what == "linked" and os.name == "nt":
        pytest.skip("Windows lets only administrators make links")
    root, f = saved.root, saved.root / VICTIM
    if what == "changed":
        data = bytearray(f.read_bytes())
        data[len(data) // 2] ^= 1  # one bit, same size
        times = f.stat()
        f.write_bytes(data)
        os.utime(f, ns=(times.st_atime_ns, times.st_mtime_ns))
    elif what == "missing":
        f.unlink()
    elif what == "added":
        (root / "PDF").mkdir(exist_ok=True)
        (root / "PDF/extra.pdf").write_bytes(b"new")
    elif what == "renamed":
        f.rename(f.with_name("other.json"))
    elif what == "moved":
        f.rename(root / "threads.json")
    elif what == "case":
        f.rename(f.with_name("Threads.json"))
    elif what == "linked":
        f.rename(root.parent / "elsewhere.json")
        f.symlink_to(root.parent / "elsewhere.json")
    elif what == "swapped":
        a, b = f.read_bytes(), (root / "Open Messages.html").read_bytes()
        f.write_bytes(b)
        (root / "Open Messages.html").write_bytes(a)
    elif what == "emptied":
        f.write_bytes(b"")
    r = record.verify(root)
    assert not r.ok
    found = {"changed": [c["path"] for c in r.changed], "missing": r.missing, "added": r.added, "renamed": [tuple(x.values()) for x in r.renamed]}
    expected = {
        "changed": {"changed": [VICTIM]}, "missing": {"missing": [VICTIM]}, "added": {"added": ["PDF/extra.pdf"]},
        "renamed": {"renamed": [(VICTIM, "Data/other.json")]}, "moved": {"renamed": [(VICTIM, "threads.json")]},
        "case": {"renamed": [(VICTIM, "Data/Threads.json")]}, "linked": {"changed": [VICTIM]}, "swapped": {"changed": [VICTIM, "Open Messages.html"]},
        "emptied": {"changed": [VICTIM]}}[what]
    assert {k: v for k, v in found.items() if v} == expected and not r.record_problems


def test_verify_catches_a_changed_list(saved):
    root, sums, f = saved.root, saved.root / record.SUMS, saved.root / VICTIM
    old = sha(f)
    f.write_text("{}")
    sums.write_text(sums.read_text(encoding="utf-8").replace(old, sha(f)), encoding="utf-8")
    r = record.verify(root)
    assert not r.ok and not r.changed and VICTIM in r.record_problems[0]
    # With the manifest changed to match, only the hash that was noted elsewhere shows it.
    m = root / record.MANIFEST
    before = sha(m)
    m.write_text(m.read_text(encoding="utf-8").replace(old, sha(f)), encoding="utf-8")
    sums.write_text(sums.read_text(encoding="utf-8").replace(before, sha(m)), encoding="utf-8")
    assert record.verify(root).ok
    r = record.verify(root, saved.record["sha256"])
    assert not r.ok and r.files_match and r.fits == "neither"
    assert r.headline.startswith("The files match their list, but the hash you gave isn't the one of this list")


def test_the_hash_of_the_zip_isnt_that_of_the_folder(saved):
    package = Path(saved.record["package"])
    assert [record.verify(p, saved.record[k]).fits for p, k in (
        (package, "package_sha256"), (package, "sha256"), (saved.root, "sha256"))] == ["package", "list", "list"]
    r = record.verify(saved.root, saved.record["package_sha256"])
    assert r.fits == "neither" and r.files_match and not r.changed and "It may be the one of the ZIP" in r.about_hash
    assert "isn't the one of this list or this ZIP" in record.verify(package, "0" * 64).headline
    (saved.root / VICTIM).write_text("{}")
    assert record.verify(saved.root, saved.record["sha256"]).headline.startswith("The files aren't the same as in their list: ")


def test_a_record_without_its_second_list_is_no_whole_record(saved):
    (saved.root / record.MANIFEST).unlink()
    sums = saved.root / record.SUMS
    sums.write_text("".join(x for x in sums.read_text(encoding="utf-8").splitlines(True) if record.MANIFEST not in x), encoding="utf-8")
    r = record.verify(saved.root)
    assert not r.ok and r.files_match and record.MANIFEST in r.record_problems[0] and "wrong with the record itself" in r.headline


def test_verify_reads_a_damaged_or_altered_zip(saved, tmp_path):
    package = Path(saved.record["package"])
    other = tmp_path / "other.zip"
    with zipfile.ZipFile(package) as old, zipfile.ZipFile(other, "w") as new:
        for i in old.infolist():
            if not i.filename.endswith("threads.json"):
                new.writestr(i, old.read(i) + (b" " if i.filename.endswith("index.js") else b""))
        new.writestr("../../outside.txt", "x")
        new.writestr(f"{saved.root.name}/Data/added.txt", "x")
    r = record.verify(other)
    assert [c["path"] for c in r.changed] == ["viewer/index.js"] and r.missing == [VICTIM] and len(r.added) == 2
    assert not (tmp_path.parent / "outside.txt").exists()
    data = bytearray(package.read_bytes())
    data[len(data) // 3] ^= 0xFF
    package.write_bytes(data)
    r = record.verify(package)
    assert not r.ok and r.record_problems  # at least the hash in the file beside it


def test_files_computers_add_are_named_but_no_difference(saved):
    (saved.root / ".DS_Store").write_bytes(b"x")
    (saved.root / "Data/Thumbs.db").write_bytes(b"x")
    double = b"\x00\x05\x16\x07" + b"\x00\x02\x00\x00" + bytes(16)
    (saved.root / "Data/._threads.json").write_bytes(double)
    (saved.root / "._Data").write_bytes(double)
    r = record.verify(saved.root)
    assert r.ok and r.system_files == [".DS_Store", "._Data", "Data/._threads.json", "Data/Thumbs.db"]
    assert r.headline == f"All {r.listed} listed files match; 4 other files are here. The list itself wasn't compared with a noted hash"
    # A name like that of such a file isn't enough.
    (saved.root / "Data/._messages.csv").write_bytes(b"new evidence")
    (saved.root / "Data/._nothing beside it.txt").write_bytes(double)
    r = record.verify(saved.root)
    assert not r.ok and r.added == ["Data/._messages.csv", "Data/._nothing beside it.txt"]


@pytest.mark.skipif(os.name == "nt", reason="Windows has no such files")
def test_a_pipe_in_the_folder_is_never_waited_for(saved):
    os.mkfifo(saved.root / "pipe")
    (saved.root / VICTIM).unlink()
    os.mkfifo(saved.root / VICTIM)
    r = record.verify(saved.root)
    assert r.added == ["pipe"] and [c["path"] for c in r.changed] == [VICTIM]
    with pytest.raises(record.NoRecord, match="neither a folder nor a file"):
        record.verify(saved.root / "pipe")


def test_what_cant_be_checked_is_said_in_plain_words(saved, tmp_path, monkeypatch):
    package = Path(saved.record["package"])
    raw = bytearray(package.read_bytes())
    for mark, flags in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):  # say of every entry that it needs a password
        at = raw.find(mark)
        while at >= 0:
            raw[at + flags] |= 1
            at = raw.find(mark, at + 4)
    locked = tmp_path / "locked.zip"
    locked.write_bytes(raw)
    with pytest.raises(record.NoRecord, match="locked with a password. Unpack it first"):
        record.verify(locked)
    (tmp_path / "no.zip").write_bytes(b"not a zip")
    with pytest.raises(record.NoRecord, match="isn't a ZIP that can be opened"):
        record.verify(tmp_path / "no.zip")
    monkeypatch.setattr(record, "MAX_LIST", 100)
    with pytest.raises(record.NoRecord, match="is larger than"):
        record.verify(package)


def test_a_check_can_be_stopped(saved):
    class Enough(Exception):
        pass

    def stop() -> None:
        raise Enough

    for path in (saved.root, Path(saved.record["package"])):
        with pytest.raises(Enough):
            record.verify(path, check_stop=stop)


def test_names_with_odd_characters_survive_the_list(tmp_path):
    names = ["a b.txt", "back\\slash", "line\nbreak", " leading", "é.txt", "🏔️.txt", "*star"]
    text = "".join(record.format_line("ab" * 32, n) for n in names)
    assert record.parse_sums(text) == (dict.fromkeys(names, "ab" * 32), [])
    assert record.parse_sums(text.replace("  ", " *", 1).replace("\n", "\r\n"))[1] == []
    assert len(record.parse_sums("junk\n" + text + text)[1]) == 1 + len(names)
    if shutil.which("sha256sum") and os.name != "nt":
        for n in names:
            (tmp_path / n).write_bytes(b"x")
        (tmp_path / "S").write_text("".join(record.format_line(sha(tmp_path / n), n) for n in names), encoding="utf-8")
        done = subprocess.run(["sha256sum", "-c", "S"], cwd=tmp_path, capture_output=True, text=True)
        if "GNU" in subprocess.run(["sha256sum", "--version"], capture_output=True, text=True).stdout:
            assert done.returncode == 0, done.stdout + done.stderr


def test_a_folder_without_a_record_is_not_looked_into(tmp_path):
    (tmp_path / "private.txt").write_text("x")
    with pytest.raises(record.NoRecord) as e:
        record.verify(tmp_path)
    assert "private" not in str(e.value)


# ---- the ZIP ------------------------------------------------------------------------------------


def test_no_room_for_the_zip_leaves_the_export_whole(phone, tmp_path, monkeypatch):
    monkeypatch.setattr(evidence.shutil, "disk_usage", lambda p: shutil._ntuple_diskusage(10, 9, 1))
    result = save(read(phone), tmp_path / "out", package=True)
    assert [p.kind for p in result.problems] == ["package"] and "GB free" in result.record["package_error"]
    assert record.verify(result.root).ok and [p.name for p in result.root.parent.iterdir()] == [result.root.name]


def test_a_file_that_changes_while_zipping_is_noticed(saved):
    root = saved.root
    with pytest.raises(OSError, match="changed while"):
        record.write_package(root, {VICTIM: "00" * 32})
    assert not list(root.parent.glob("*.part"))


# ---- signing ------------------------------------------------------------------------------------


@pytest.fixture()
def certificate(tmp_path):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.serialization import pkcs12
    from cryptography.x509.oid import NameOID

    key, now = ec.generate_private_key(ec.SECP256R1()), datetime.now(timezone.utc)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Test Signer")])
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(7)
            .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=9)).sign(key, hashes.SHA256()))
    path = tmp_path / "secret-folder" / "me.p12"
    path.parent.mkdir()
    path.write_bytes(pkcs12.serialize_key_and_certificates(b"me", key, cert, None, serialization.BestAvailableEncryption(b"open-sesame")))
    return path


def test_pdfs_are_signed_with_the_persons_certificate(phone, tmp_path, certificate, capfd):
    from pyhanko.pdf_utils.reader import PdfFileReader
    from pyhanko.sign.validation import validate_pdf_signature
    from pyhanko_certvalidator import ValidationContext

    sent = make_fixture_pdf(tmp_path)
    phone.attach(phone.add(1, "PDF", "a contract", handle=1), "contract.pdf", data=sent, mime="application/pdf")
    result = save(read(phone), tmp_path / "out", ("pdf",), sign_certificate=str(certificate), sign_password="open-sesame", package=True)
    assert not result.problems and capfd.readouterr().err == ""
    for pdf in (result.root / "PDF").iterdir():
        with open(pdf, "rb") as fh:
            signature, = PdfFileReader(fh).embedded_signatures
            status = validate_pdf_signature(signature, ValidationContext(trust_roots=[], allow_fetching=False))
            assert status.intact and status.valid and status.coverage.name == "ENTIRE_FILE", pdf
    # What somebody sent is never touched.
    assert next(result.root.glob("Attachments/*/*contract.pdf")).read_bytes() == sent
    assert record.verify(result.root).ok
    data = manifest(result.root)
    assert {s["path"] for s in data["signatures"]["signed"]} == {f["path"] for f in data["files"] if f.get("signed")} == {"PDF/Alex Kim.pdf", "PDF/Sam Reyes.pdf"}
    assert "Nobody else confirms who this is" in log(result.root)
    # Neither the password nor where the certificate is kept is written anywhere.
    for f in tmp_path.rglob("*"):
        if f.is_file() and f != certificate:
            data = f.read_bytes()
            assert b"open-sesame" not in data and b"secret-folder" not in data, f


def make_fixture_pdf(tmp_path) -> bytes:
    from reportlab.pdfgen.canvas import Canvas

    c = Canvas(str(tmp_path / "x.pdf"))
    c.drawString(72, 72, "contract")
    c.save()
    return (tmp_path / "x.pdf").read_bytes()


@pytest.mark.parametrize(("settings", "where"), [
    ({"sign_certificate": "CERT", "sign_password": "wrong"}, "sign_password"), ({"sign_certificate": "CERT"}, "sign_password"),
    ({"sign_certificate": "/nowhere.p12"}, "sign_certificate"), ({"sign_certificate": "TEXT"}, "sign_certificate"), ({"sign_password": "x"}, "sign_password")])
def test_a_certificate_that_cannot_be_used_stops_before_anything_is_written(phone, tmp_path, certificate, settings, where):
    (tmp_path / "text.p12").write_text("hello")
    settings = {k: {"CERT": str(certificate), "TEXT": str(tmp_path / "text.p12")}.get(v, v) for k, v in settings.items()}
    with pytest.raises(OptionsError) as e:
        save(read(phone), tmp_path / "out", ("pdf",), **settings)
    assert e.value.where == f"settings.evidence.{where}" and "wrong" not in str(e.value) and not (tmp_path / "out").exists()


def test_the_password_is_never_shown_in_an_error_or_a_saved_form():
    with pytest.raises(OptionsError) as e:
        evidence.Settings(sign_certificate="a", sign_password=12345)
    assert "12345" not in str(e.value)
    s = evidence.Settings(sign_certificate="a", sign_password="hunter2")
    assert "hunter2" not in repr(s) + json.dumps(s.to_dict(secrets=False))


# ---- the command line and the page --------------------------------------------------------------


def run(capsys, *args) -> tuple[int, str]:
    from unbubble.__main__ import main

    with pytest.raises(SystemExit) as e:
        main([str(a) for a in args])
    return e.value.code or 0, capsys.readouterr().out


def test_command_line(phone, tmp_path, certificate, capsys, monkeypatch):
    a = read(phone)
    base = ("export", a.id, "--formats", "pdf,evidence", "--out", tmp_path / "out", "--set", f"evidence.sign_certificate={certificate}")
    assert run(capsys, *base, "--set", "evidence.sign_password=open-sesame", "--json")[0] == 2
    (tmp_path / "o.json").write_text(json.dumps({"settings": {"evidence": {"sign_password": "open-sesame"}}}))
    code, out = run(capsys, *base, "--options", tmp_path / "o.json", "--json")
    assert code == 2 and "UNBUBBLE_EVIDENCE_SIGN_PASSWORD" in out and "open-sesame" not in out
    assert run(capsys, *base, "--json", "--dry-run")[0] == 2 and not (tmp_path / "out").exists()
    monkeypatch.setenv("UNBUBBLE_EVIDENCE_SIGN_PASSWORD", "open-sesame")
    code, out = run(capsys, *base, "--json")
    saved = json.loads(out)
    assert code == 0 and "open-sesame" not in out
    root, noted = Path(saved["path"]), saved["record"]["sha256"]
    code, out = run(capsys, "verify", root, "--expect", noted)
    assert code == 0 and "listed files match, and no other file is here" in out and "The hash you gave is the one of this list" in out
    code, out = run(capsys, "verify", saved["record"]["package"], "--json")
    assert code == 0 and json.loads(out)["ok"]
    (root / "new.txt").write_text("x")
    code, out = run(capsys, "verify", root)
    assert code == 6 and "The files aren't the same as in their list" in out and "new.txt" in out
    assert run(capsys, "verify", tmp_path)[0] == 5 and run(capsys, "verify", root, "--expect", "12")[0] == 2


def test_rpc(phone, tmp_path):
    from unbubble.rpc import HUB, Rpc

    a = read(phone)
    replies = []

    async def scenario():
        async def send(msg):
            replies.append(msg)

        rpc = Rpc(send, "direct")

        async def call(method, **params):
            await rpc.handle({"id": method, "method": method, "params": params})
            await asyncio.sleep(0.05)
            return [r for r in replies if r.get("id") == method][-1]

        await call("export.start", archive_id=a.id, destination=str(tmp_path / "out"), options={"formats": ["json", "evidence"]})
        await HUB.job
        await asyncio.sleep(0.05)
        saved = next(r["data"] for r in replies if r.get("event") == "export.saved")
        good = await call("export.verify", path=saved["path"], expect=saved["record"]["sha256"])
        (Path(saved["path"]) / VICTIM).unlink()
        bad = await call("export.verify", path=saved["path"])
        none = await call("export.verify", path=str(tmp_path))
        early = await call("export.start", archive_id=a.id, options={
            "formats": ["json", "evidence"], "settings": {"evidence": {"sign_certificate": "/nowhere"}}})
        rpc.close()
        return saved, good, bad, none, early

    saved, good, bad, none, early = asyncio.run(scenario())
    assert good["result"]["ok"] and bad["result"]["missing"] == [VICTIM] and bad["result"]["counts"]["missing"] == 1
    assert none["error"]["code"] == "no_record" and early["error"]["where"] == "settings.evidence.sign_certificate"
    assert SERIAL not in json.dumps(replies)
