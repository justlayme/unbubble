"""What the export screen relies on: purposes, live counts, the page preview, stopping, an honest
result, and one way of saying things in every format.

Synthetic data only. Run:  cd helper && pytest -q tests/test_interface.py
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_documents import book, phone, save  # noqa: E402, F401
from test_export_foundation import _csv, _pdf_text, _viewer, data_dir  # noqa: E402, F401
from test_export_truth import T  # noqa: E402

from unbubble import exporters as ex  # noqa: E402
from unbubble.clock import Clock  # noqa: E402
from unbubble.exporters import export, plan, preview_pdf  # noqa: E402
from unbubble.exporters.registry import exporters  # noqa: E402
from unbubble.options import PURPOSES, ExportOptions, describe_options  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


def talk(p, n=6):  # noqa: F811
    """`n` messages with Alex, the last a reply to the first, and one in the group."""
    for i in range(n):
        p.add(p.one, f"m{i}", f"line {i} of the talk", handle=p.alex if i % 2 else None,
              **({"thread_originator_guid": "m0", "thread_originator_part": "0:0:18"} if i == n - 1 else {}))
    p.add(p.group, "g0", "hello all", handle=p.sam)
    return p.read()


def options(**given):
    return ExportOptions.from_dict({"formats": ["pdf"], "time_zone": "America/Chicago", **given})


# ---- the same facts in every format -------------------------------------------------------------


def test_every_format_gives_a_message_the_same_number_time_and_zone(phone, tmp_path):  # noqa: F811
    a = talk(phone)
    thread = next(t["id"] for t in a.threads() if not t["is_group"])
    chosen = {"threads": [thread], "start": "2024-03-01"}
    root = save(a, tmp_path / "out", ["html", "pdf", "txt", "csv", "json", "xlsx", "rsmf"],
                {"pdf": {"preset": "court"}}, selection=chosen)
    messages = [m for m in a.iter_thread(thread)]
    clock = Clock("America/Chicago")
    first, reply = messages[0], messages[-1]
    texts = {"pdf": re.sub(r"\s+", " ", _pdf_text(next((root / "PDF").glob("*.pdf")))),
             "txt": next((root / "Text").glob("*.txt")).read_text(encoding="utf-8-sig")}
    answer = f"Replying to No. {first['id']}, You: line 0 of the talk"
    for name, text in texts.items():
        assert answer in text and clock.stamp(first["ts"]) in text, name
        assert "Times are in the time zone America/Chicago" in text, name
    assert f"No. {reply['id']}" in texts["txt"]
    rows = _csv(root)
    assert {int(r["message_id"]) for r in rows.values()} == {m["id"] for m in messages}
    data = json.loads(next((root / "Data/json").glob("*.json")).read_text(encoding="utf-8"))
    assert [m["id"] for m in data["messages"]] == [m["id"] for m in messages]
    _, chunks = _viewer(root)
    assert [m["n"] for c in chunks.values() for m in c] == [m["id"] for m in messages]
    sheet = book(root / "Messages.xlsx")["Messages"]
    assert answer in {c.value for row in sheet.iter_rows() for c in row}
    report = (root / "Export report.txt").read_text(encoding="utf-8")
    assert "Times are in the time zone America/Chicago" in report and "the same in every format" in report
    dates = "Dates: from 2024-03-01 on, in the time zone America/Chicago"
    assert all(dates in t for t in (*texts.values(), report))


# ---- purposes -----------------------------------------------------------------------------------


def test_purposes_are_complete_options_and_promise_nothing(phone, tmp_path):  # noqa: F811
    a = talk(phone)
    described = describe_options()["purposes"]
    assert [p["name"] for p in described] == ["court", "keep", "spreadsheet", "ediscovery"] == [p.name for p in PURPOSES]
    for p in described:
        json.dumps(p)
        result = export(a, tmp_path / p["name"], ExportOptions.from_dict({"time_zone": "UTC", **p["options"]}))
        assert not result.problems
        assert not re.search(r"certif|admissib|tamper|guarantee", (p["label"] + p["detail"]).lower())
    assert ExportOptions.from_dict(described[0]["options"]).settings["pdf"].layout == "transcript"


def test_the_command_line_knows_the_purposes(phone, tmp_path, capsys):  # noqa: F811
    from unbubble.__main__ import main

    a = talk(phone)
    argv = ["export", a.id, "--for", "court", "--set", "pdf.page_size=a4", "--dry-run", "--json"]
    with pytest.raises(SystemExit) as code:
        main(argv)
    assert not code.value.code
    made = json.loads(capsys.readouterr().out)["options"]
    assert made["formats"] == ["pdf", "attachments", "evidence"]
    assert made["settings"]["pdf"]["layout"] == "transcript" and made["settings"]["pdf"]["page_size"] == "a4"


def test_the_screen_has_words_for_every_setting():
    """A new setting must get a label in the interface; it would otherwise show its internal name."""
    copy = ROOT / "web/src/exportCopy.ts"
    if not copy.exists():
        pytest.skip("the interface isn't here")
    text = copy.read_text(encoding="utf-8")
    known = set(re.findall(r'^\s*"([a-z]+\.[a-z0-9_]+)":', text, re.M))
    wanted = {f"{x.name}.{s['name']}" for x in exporters().values() for s in x.settings.describe()}
    assert wanted == known


# ---- the preview --------------------------------------------------------------------------------


def test_the_preview_is_the_start_of_the_real_pdf(phone, tmp_path):  # noqa: F811
    a = talk(phone, 400)
    chosen = options(settings={"pdf": {"preset": "court", "exhibit": "Exhibit A"}}, selection={"people": ["me"]})
    (tmp_path / "t").mkdir()
    found = preview_pdf(a, chosen, pages=3)
    assert found["pages"] == 3 and found["more"] and found["conversation"] == "Alex Kim"
    path = tmp_path / "preview.pdf"
    path.write_bytes(found["pdf"])
    assert found["pdf"].startswith(b"%PDF")
    real = export(a, tmp_path / "out", chosen).root / "PDF/Alex Kim.pdf"
    fitz = pytest.importorskip("pymupdf")
    with fitz.open(path) as shown, fitz.open(real) as whole:
        assert len(shown) == 3 < len(whole)
        same = [re.sub(r"on \w+ \d+, \d+ at [\d:]+ [AP]M|Page (\d+) of \S+", r"\1", d[i].get_text()) for i in range(3) for d in (shown, whole)]
        assert same[0::2] == same[1::2]
        # The number of pages isn't known yet, and it must not pretend that it is.
        assert "Page 1 of …" in shown[0].get_text() and f"Page 1 of {len(whole)}" in whole[0].get_text()


def test_a_short_preview_is_whole(phone):  # noqa: F811
    a = talk(phone)
    alex = next(t["id"] for t in a.threads() if not t["is_group"])
    assert preview_pdf(a, options(), thread=alex)["conversation"] == "Alex Kim" and preview_pdf(a, options())["conversation"] == "Trip"
    for files in ("per_conversation", "combined"):
        found = preview_pdf(a, options(settings={"pdf": {"files": files}}), pages=5)
        assert not found["more"] and found["pages"] == (1 if files == "per_conversation" else 3)


@pytest.mark.parametrize("settings", [
    {"files": "combined", "front": "page"}, {"photos": "appendix", "bates": True}, {"by_month": True}, {"max_pages": 5}, {"max_mb": 1.0},
    {"columns": 2, "colors": "black_and_white", "orientation": "landscape"}])
def test_any_setting_can_be_previewed(phone, settings):  # noqa: F811
    r = phone.add(phone.one, "pic", "look", handle=phone.alex)
    phone.attach(r, "beach.jpg")
    a = talk(phone, 300)
    before = {p for p in a.dir.rglob("*")}
    alex = next(t["id"] for t in a.threads() if not t["is_group"])
    found = preview_pdf(a, options(settings={"pdf": settings}), pages=2, thread=alex)
    assert found["pages"] == 2 and found["more"]
    assert not [p for p in a.dir.rglob("*") if p not in before and p.suffix == ".pdf"]  # nothing is left behind


def test_a_preview_shows_where_a_photo_would_be_saved(phone, tmp_path):  # noqa: F811
    r = phone.add(phone.one, "pic", "look", handle=phone.alex)
    phone.attach(r, "notes.txt", b"x", "text/plain")
    a = phone.read()
    found = preview_pdf(a, options(), pages=2)
    path = tmp_path / "p.pdf"
    path.write_bytes(found["pdf"])
    real = export(a, tmp_path / "out", options()).root
    saved = next(p for p in (real / "Attachments").rglob("*") if p.is_file()).relative_to(real).as_posix()
    assert saved in re.sub(r"\s+", " ", _pdf_text(path))


# ---- stopping, failing, and saying so -----------------------------------------------------------


def test_stopping_leaves_nothing_behind(phone, tmp_path):  # noqa: F811
    a = talk(phone)
    calls = []

    def stop():
        calls.append(1)
        return len(calls) > 3

    with pytest.raises(ex.Stopped):
        export(a, tmp_path / "out", options(formats=["html", "json", "csv", "pdf"]), stop=stop)
    assert list((tmp_path / "out").iterdir()) == []


def test_what_failed_as_a_whole_is_not_called_an_export(phone, tmp_path, monkeypatch):  # noqa: F811
    import errno

    from unbubble.exporters import pdf

    def full(*a, **kw):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(pdf, "_write_thread_pdf", full)
    with pytest.raises(ex.ExportFailed) as failed:
        export(talk(phone), tmp_path / "out", options(formats=["json", "pdf"]))
    (left,) = (tmp_path / "out").iterdir()
    assert left.name.endswith("(not complete)") and failed.value.left == left
    assert isinstance(failed.value, OSError) and failed.value.errno == errno.ENOSPC and "No space left" in str(failed.value)


# ---- over RPC -----------------------------------------------------------------------------------


def rpc_calls(scenario):
    from unbubble.rpc import HUB, Rpc

    replies = []

    async def run():
        async def send(msg):
            replies.append(msg)

        HUB.ended_exports = []  # those of other tests
        rpc = Rpc(send, "direct")
        n = 0

        async def call(method, **params):
            nonlocal n
            n += 1
            mine = n  # another call can be made while this one waits
            await rpc.handle({"id": mine, "method": method, "params": params})
            await asyncio.sleep(0.05)
            return next(r for r in replies if r.get("id") == mine)

        try:
            await scenario(call, HUB, replies)
        finally:
            rpc.close()

    asyncio.run(run())
    json.dumps(replies)
    return replies


def test_rpc_preview_result_and_folder(phone, tmp_path):  # noqa: F811
    a = talk(phone)

    async def scenario(call, hub, replies):
        chosen = {"formats": ["pdf"], "settings": {"pdf": {"preset": "court"}}}
        shown = (await call("export.preview_pages", archive_id=a.id, options=chosen, pages=2))["result"]
        assert base64.b64decode(shown["pdf"]).startswith(b"%PDF") and shown["pages"] >= 1
        bad = await call("export.preview_pages", archive_id=a.id, options={"settings": {"pdf": {"margin": 9}}})
        assert bad["error"]["code"] == "bad_options" and bad["error"]["where"] == "settings.pdf.margin"
        folder = (await call("export.check_folder", path=str(tmp_path / "not" / "yet")))["result"]
        assert folder["free"] > 0 and not folder["exists"]
        await call("export.start", archive_id=a.id, destination=str(tmp_path / "out"), options=chosen)
        await hub.job
        await asyncio.sleep(0.05)
        saved = next(r["data"] for r in replies if r.get("event") == "export.saved")
        assert saved["messages"] == 7 and saved["conversations"] == 2 and saved["limits"] == [] and saved["formats"] == ["pdf"]
        assert (await call("hello"))["result"]["job"] is None

    rpc_calls(scenario)


def test_rpc_says_what_cannot_be_drawn(phone, tmp_path):  # noqa: F811
    phone.add(phone.one, "hi", "नमस्ते", handle=phone.alex)
    a = phone.read()

    async def scenario(call, hub, replies):
        await call("export.start", archive_id=a.id, destination=str(tmp_path / "out"), options={"formats": ["pdf"]})
        await hub.job
        await asyncio.sleep(0.05)
        saved = next(r["data"] for r in replies if r.get("event") == "export.saved")
        assert saved["limits"][0]["what"] == "Alex Kim" and saved["limit_count"] == 1 and saved["problem_count"] == 0

    rpc_calls(scenario)


def test_rpc_cancel_waits_until_the_files_are_gone(phone, tmp_path, monkeypatch):  # noqa: F811
    import threading

    a = talk(phone)
    writing, go_on = threading.Event(), threading.Event()
    real = ex.copy_attachments

    def slow(ctx, *args, **kw):
        writing.set()
        go_on.wait(5)
        real(ctx, *args, **kw)

    monkeypatch.setattr(ex, "copy_attachments", slow)

    async def scenario(call, hub, replies):
        await call("export.start", archive_id=a.id, destination=str(tmp_path / "out"), options={"formats": ["json"]})
        await asyncio.to_thread(writing.wait, 5)
        assert (await call("job.cancel"))["result"]["cancelled"]
        assert not [r for r in replies if r.get("event") == "export.cancelled"]  # it hasn't stopped yet
        busy = await call("export.start", archive_id=a.id, destination=str(tmp_path / "out"), options={"formats": ["json"]})
        assert busy["error"]["code"] == "busy"
        go_on.set()
        while not hub.job.done():
            await asyncio.sleep(0.01)
        await asyncio.sleep(0.05)
        assert [r for r in replies if r.get("event") == "export.cancelled"]
        assert list((tmp_path / "out").iterdir()) == []

    rpc_calls(scenario)


def test_counts_follow_the_choices(phone):  # noqa: F811
    a = talk(phone)
    found = plan(a, options(selection={"people": ["me"], "start": "2024-03-09"}))
    assert found["messages"] == 3 and found["left_out"] == 4 and T


# ---- several requests at once --------------------------------------------------------------------

_AT_ONCE = """
import sys, threading
from unbubble.archive import Archive
from unbubble.clock import Clock
from unbubble.selection import Selection
a = Archive(sys.argv[1])
clock = Clock("UTC")
work = [a.facets, a.counts, a.threads, a.summary, a.numbers, lambda: a.find(Selection(search="hello"), clock),
        lambda: a.find(Selection(attachments=("photo",)), clock)]
failed = []
def run(f):
    try:
        for _ in range(60):
            f()
    except BaseException as e:
        failed.append(repr(e))
threads = [threading.Thread(target=run, args=(f,), daemon=True) for f in work * 2]
[t.start() for t in threads]
[t.join() for t in threads]
print(failed or "done")
"""


def test_requests_at_the_same_time_dont_block_each_other(phone):  # noqa: F811
    """The page asks for the counts, the filters and a search at once. In a process of its own,
    because what this guards against is a deadlock that no thread gets out of."""
    for n in range(40):
        phone.attach(phone.add(phone.one, f"pic{n}", "hello there", handle=phone.alex), f"p{n}.jpg")
    a = talk(phone, 400)
    done = subprocess.run([sys.executable, "-c", _AT_ONCE, a.id], capture_output=True, text=True, timeout=90, cwd=Path(__file__).parents[1])
    assert done.stdout.strip() == "done", done.stdout + done.stderr


# ---- stopping, coming back, and folders that can't be used ----------------------------------------


@pytest.fixture()
def held(monkeypatch):
    """An export that waits in the middle until it is told to go on."""
    import threading

    writing, go_on = threading.Event(), threading.Event()
    real = ex.copy_attachments

    def slow(ctx, *args, **kw):
        writing.set()
        go_on.wait(5)
        real(ctx, *args, **kw)

    monkeypatch.setattr(ex, "copy_attachments", slow)
    return writing, go_on


async def _ended(hub):
    while not hub.job.done():
        await asyncio.sleep(0.01)
    await asyncio.sleep(0.05)


def test_asking_twice_to_stop_doesnt_break_off_the_clearing_up(phone, tmp_path, held):  # noqa: F811
    a, out = talk(phone), tmp_path / "out"
    writing, go_on = held

    async def scenario(call, hub, replies):
        await call("export.start", archive_id=a.id, destination=str(out), options={"formats": ["json"]})
        await asyncio.to_thread(writing.wait, 5)
        for _ in range(3):
            assert (await call("job.cancel"))["result"]["cancelled"]
        assert (await call("hello"))["result"]["job"]["stopping"] is True
        assert hub.running and len(list(out.iterdir())) == 1 and not [r for r in replies if r.get("event") == "export.cancelled"]
        go_on.set()
        await _ended(hub)
        assert len([r for r in replies if r.get("event") == "export.cancelled"]) == 1 and list(out.iterdir()) == []

    rpc_calls(scenario)


def test_stopping_an_export_that_is_complete_reports_it(phone, tmp_path, monkeypatch):  # noqa: F811
    """What is asked in the moment after the last file was written comes too late."""
    import threading

    a = talk(phone)
    written, go_on = threading.Event(), threading.Event()
    real = ex.export

    def slow_end(*args, **kw):
        result = real(*args, **kw)
        written.set()
        go_on.wait(5)
        return result

    monkeypatch.setattr(ex, "export", slow_end)

    async def scenario(call, hub, replies):
        await call("export.start", archive_id=a.id, destination=str(tmp_path / "out"), options={"formats": ["json"]})
        await asyncio.to_thread(written.wait, 5)
        await call("job.cancel")
        go_on.set()
        await _ended(hub)
        events = [r["event"] for r in replies if "event" in r]
        assert "export.saved" in events and "export.cancelled" not in events

    rpc_calls(scenario)


def test_how_an_export_ended_waits_for_the_person(phone, tmp_path):  # noqa: F811
    from unbubble.rpc import Rpc

    a = talk(phone)

    async def scenario(call, hub, replies):
        await call("export.start", archive_id=a.id, destination=str(tmp_path / "out"), options={"formats": ["json"]})
        await _ended(hub)
        later = []

        async def send(msg):
            later.append(msg)

        page = Rpc(send, "direct")  # the page was closed, and is opened again
        await page.handle({"id": 1, "method": "hello", "params": {}})
        await asyncio.sleep(0.05)
        page.close()
        last = later[0]["result"]["last_export"]
        assert last["event"] == "export.saved" and Path(last["data"]["path"]).is_dir() and last["data"]["archive_id"] == a.id
        assert last["id"] == next(r["data"]["export_id"] for r in replies if r.get("event") == "export.saved")
        await call("export.acknowledge", export_id="another")
        assert (await call("hello"))["result"]["last_export"]
        await call("export.acknowledge", export_id=last["id"])
        assert (await call("hello"))["result"]["last_export"] is None

    rpc_calls(scenario)


def test_messages_being_exported_cant_be_deleted(phone, tmp_path, held):  # noqa: F811
    a = talk(phone)
    writing, go_on = held

    async def scenario(call, hub, replies):
        await call("export.start", archive_id=a.id, destination=str(tmp_path / "out"), options={"formats": ["json"]})
        await asyncio.to_thread(writing.wait, 5)
        assert (await call("archive.delete", archive_id=a.id))["error"]["code"] == "archive_in_use" and a.dir.is_dir()
        go_on.set()
        await _ended(hub)
        assert (await call("archive.delete", archive_id=a.id))["result"]["deleted"] and not a.dir.exists()

    rpc_calls(scenario)


def test_a_folder_that_cant_be_used_is_refused_before_the_export(phone, tmp_path):  # noqa: F811
    a = talk(phone)
    (tmp_path / "file").write_text("x")
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0o500)
    wanted = {"exports": "whole path", str(tmp_path / "file"): "in the way", str(tmp_path / "file/below"): "in the way"}
    if sys.platform != "win32":
        wanted[str(locked)] = "doesn't allow"

    async def scenario(call, hub, replies):
        for path, says in wanted.items():
            reply = await call("export.start", archive_id=a.id, destination=path, options={"formats": ["json"]})
            assert reply["error"]["code"] == "bad_destination" and says in reply["error"]["message"], path
        assert not hub.running

    rpc_calls(scenario)
    locked.chmod(0o700)


def test_which_folders_are_copied_to_a_server():
    from pathlib import PurePosixPath, PureWindowsPath

    from unbubble.windows_support import _in_cloud

    for path in (r"C:\Users\Jo\OneDrive\Exports", r"C:\Users\Jo\OneDrive - Contoso Ltd\x", r"G:\My Drive\x", r"C:\Users\Jo\Dropbox (Personal)", r"C:\Users\Jo\iCloudDrive"):
        assert _in_cloud(PureWindowsPath(path).parts), path
    for path in ("/Users/jo/Library/Mobile Documents/com~apple~CloudDocs/x", "/Users/jo/Library/CloudStorage/GoogleDrive-jo@example.com/My Drive",
                 "/Users/jo/Dropbox/x", "/Users/jo/Google Drive"):
        assert _in_cloud(PurePosixPath(path).parts), path
    for path in (r"C:\Users\Jo\OneDriveBackup\x", r"D:\Exports", r"C:\Users\Jo\Documents\My Drive notes"):
        assert not _in_cloud(PureWindowsPath(path).parts), path
    assert not _in_cloud(PurePosixPath("/Users/jo/Documents/Unbubble Exports").parts)


def test_file_names_have_nothing_unseen():
    from unbubble.util import safe_filename

    assert safe_filename("invoice\u202egpj.exe") == "invoicegpj.exe"
    assert safe_filename("a\u200fb\u2067c\x7fd\x9be\u0085f\u2028g") == "abcde f g"
    assert safe_filename("👩\u200d💻 Ana") == "👩\u200d💻 Ana"  # what joins an emoji stays


def test_a_setting_with_half_a_character_is_refused(phone):  # noqa: F811
    from unbubble.settings import OptionsError

    with pytest.raises(OptionsError) as e:
        options(formats=["pdf"], settings={"pdf": {"header": "a\ud83d"}})
    assert e.value.where == "settings.pdf.header"


# ---- what the app itself shows --------------------------------------------------------------------


def test_the_app_knows_what_the_helper_says():
    """The two are written in different languages, so a name that changes in one is looked up in the other."""
    from unbubble import describe
    from unbubble.record import Verification

    wire = (ROOT / "web" / "src/connect/protocol.ts").read_text(encoding="utf-8")
    told = wire[wire.index("export interface Verification "):]
    told = told[:told.index("\n}")]
    assert [k for k in Verification("x").to_dict() if f"  {k}: " not in told] == []
    shown = (ROOT / "web" / "src/components/Verify.tsx").read_text(encoding="utf-8")
    assert all(part in shown for part in ("f.headline", "f.about_hash", "f.path", "system_files"))
    assert f'"{describe.PART_UNSENT}"' in (ROOT / "web" / "src/components/Conversation.tsx").read_text(encoding="utf-8")
    says = (ROOT / "web" / "src/copy.ts").read_text(encoding="utf-8")
    assert [c for c in ("archive_too_new", "archive_damaged", "archive_in_use", "bad_destination") if f'case "{c}"' not in says] == []


def test_a_damaged_archive_is_called_that(phone):  # noqa: F811
    a = talk(phone)
    a.close()
    (a.dir / "archive.db").write_bytes(b"not a database " * 1000)

    async def scenario(call, hub, replies):
        for method in ("archive.summary", "archive.threads", "archive.counts"):
            assert (await call(method, archive_id=a.id))["error"]["code"] == "archive_damaged", method

    rpc_calls(scenario)


def test_a_check_of_an_export_can_be_stopped(phone, tmp_path, monkeypatch):  # noqa: F811
    import threading

    from unbubble import record

    root = export(talk(phone), tmp_path / "out", ExportOptions.from_dict({"formats": ["json", "evidence"]})).root
    reading, go_on = threading.Event(), threading.Event()
    real = record.hash_stream

    def slow(fh, check_stop=lambda: None, *more):
        reading.set()
        go_on.wait(5)
        return real(fh, check_stop, *more)

    monkeypatch.setattr(record, "hash_stream", slow)

    async def scenario(call, hub, replies):
        check = asyncio.create_task(call("export.verify", path=str(root)))
        await asyncio.to_thread(reading.wait, 5)
        await call("export.verify_cancel")
        go_on.set()
        assert (await check)["error"]["code"] == "cancelled"
        assert (await call("export.verify", path=str(root)))["result"]["ok"]

    rpc_calls(scenario)


def test_a_stopped_check_says_nothing_more_about_how_far_it_is(phone, tmp_path, monkeypatch):  # noqa: F811
    """The page shows one check at a time, and would take that for the progress of the next one."""
    import threading

    from unbubble import record

    root = export(talk(phone), tmp_path / "out", ExportOptions.from_dict({"formats": ["json", "evidence"]})).root
    reading, go_on = threading.Event(), threading.Event()
    real = record.verify

    def stubborn(path, expect, progress, check_stop):
        progress(0.1, "before")
        reading.set()
        go_on.wait(5)
        progress(0.9, "after")
        return real(path, expect, lambda f, m: None, check_stop)

    monkeypatch.setattr(record, "verify", stubborn)

    async def scenario(call, hub, replies):
        check = asyncio.create_task(call("export.verify", path=str(root)))
        await asyncio.to_thread(reading.wait, 5)
        await call("export.verify_cancel")
        go_on.set()
        assert (await check)["error"]["code"] == "cancelled"
        assert [r["data"]["message"] for r in replies if r.get("event") == "verify.progress"] == ["before"]

    rpc_calls(scenario)


@pytest.mark.parametrize("files, says", [
    ([{"path": None, "sha256": "0" * 64}], "1 item that can't be used"), ([{"path": "a", "sha256": 1}, "x"], "2 items that can't be used"),
    ({"a": 1}, "can't be read"), (None, "can't be read")])
def test_a_second_list_that_makes_no_sense_is_a_finding_and_no_failure(phone, tmp_path, files, says):  # noqa: F811
    from unbubble import record

    root = export(talk(phone), tmp_path / "out", ExportOptions.from_dict({"formats": ["json", "evidence"]})).root
    path = root / record.MANIFEST
    path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), "files": files}), encoding="utf-8")
    found = record.verify(root)
    assert not found.ok and [c["path"] for c in found.changed] == [record.MANIFEST]
    assert any(says in p for p in found.record_problems)


def test_stopping_doesnt_wait_until_large_files_are_read(tmp_path):
    """Each worker asks as well: otherwise whoever stops waits for the videos that four of them are reading."""
    from unbubble import record

    class Enough(Exception):
        pass

    size, asked = 8, 0
    for n in range(4):
        (tmp_path / f"{n}.mov").write_bytes(bytes(size << 20))

    def stop() -> None:
        nonlocal asked
        asked += 1
        if asked > 4:
            raise Enough

    with pytest.raises(Enough):
        record.hash_files(tmp_path, [f"{n}.mov" for n in range(4)], check_stop=stop)
    assert asked < 4 * size


def test_a_correction_waits_for_the_index_that_is_being_made(data_dir, monkeypatch):  # noqa: F811
    """The index keeps the archive open, and Windows doesn't replace a file that is open."""
    from unbubble import recording, search_index
    from unbubble.archive import Archive

    d = Archive.create("screen_recording", "Sam (screen recording)")
    data = {"title": "Sam", "is_group": False, "recorded_at": "2026-01-02T03:04", "messages": [{"text": "helo", "from_me": False, "sender": "Sam", "header": None}]}
    (d / recording.SIDECAR).write_text(json.dumps(data), encoding="utf-8")
    Archive.finalize(d, **recording._write_db(d, data))
    real, indexing = recording.update_archive, []

    def update(directory, **kw):
        indexing.append(search_index.lock(directory).locked())
        return real(directory, **kw)

    monkeypatch.setattr(recording, "update_archive", update)

    async def scenario(call, hub, replies):
        with search_index.lock(d):  # as `search_index.ensure` holds it
            correct = asyncio.create_task(call("recording.update", archive_id=d.name, edits={"0": "hello"}))
            await asyncio.sleep(0.3)
            assert indexing == []
        assert "result" in await correct and indexing == [True]
        assert [h["id"] for h in (await call("archive.search", archive_id=d.name, query="hello"))["result"]] == [1]

    rpc_calls(scenario)


def test_messages_read_while_a_deletion_waits_dont_keep_the_archive(phone):  # noqa: F811
    from unbubble import search_index

    a = talk(phone)

    async def scenario(call, hub, replies):
        with search_index.lock(a.dir):
            deleting = asyncio.create_task(call("archive.delete", archive_id=a.id))
            await asyncio.sleep(0.3)
            assert (await call("archive.threads", archive_id=a.id))["error"]["code"] == "not_found"
        assert (await deleting)["result"]["deleted"] and not a.dir.exists() and a.id not in hub.archives
        assert a.id not in [x["id"] for x in (await call("archives.list"))["result"]]

    rpc_calls(scenario)


def test_a_deletion_that_windows_refuses_deletes_nothing_and_says_so(phone, monkeypatch):  # noqa: F811
    from unbubble import archive

    a = talk(phone)
    before = {p: p.read_bytes() for p in a.dir.rglob("*") if p.is_file()}
    remove = archive.remove

    def refuse(path):
        raise PermissionError(13, "The process cannot access the file because it is being used by another process", str(path))

    async def scenario(call, hub, replies):
        monkeypatch.setattr(archive, "remove", refuse)
        error = (await call("archive.delete", archive_id=a.id))["error"]
        assert error["code"] == "not_deleted" and "nothing was deleted" in error["message"]
        assert {p: p.read_bytes() for p in before} == before
        assert (await call("archive.threads", archive_id=a.id))["result"]  # and it can still be read
        monkeypatch.setattr(archive, "remove", remove)
        assert (await call("archive.delete", archive_id=a.id))["result"]["deleted"] and not a.dir.exists()

    rpc_calls(scenario)


def test_files_left_by_a_deletion_are_named_and_go_at_the_next_start(phone, monkeypatch):  # noqa: F811
    from unbubble import archive

    a = talk(phone)
    held = a.dir / "held by a viewer.jpg"
    held.write_bytes(b"photo")
    real = archive.shutil.rmtree

    async def scenario(call, hub, replies):
        monkeypatch.setattr(archive.shutil, "rmtree", lambda *args, **kwargs: None)
        error = (await call("archive.delete", archive_id=a.id))["error"]
        assert error["code"] == "not_deleted" and "The messages were deleted" in error["message"]
        assert held.exists() and not (a.dir / "archive.db").exists()
        assert a.id not in [x["id"] for x in (await call("archives.list"))["result"]]
        monkeypatch.setattr(archive.shutil, "rmtree", real)
        archive.Archive.discard_incomplete()
        assert not a.dir.exists()

    rpc_calls(scenario)


@pytest.mark.parametrize("opened", ["before the correction", "during it"])
def test_what_the_page_reads_while_a_correction_waits_isnt_kept(data_dir, monkeypatch, opened):  # noqa: F811
    """Otherwise the page and the count in the export dialog keep the old text, while the exports have the new one."""
    from unbubble import recording, search_index
    from unbubble.archive import Archive

    d = Archive.create("screen_recording", "Sam (screen recording)")
    data = {"title": "Sam", "is_group": False, "recorded_at": "2026-01-02T03:04", "messages": [{"text": "helo", "from_me": False, "sender": "Sam", "header": None}]}
    (d / recording.SIDECAR).write_text(json.dumps(data), encoding="utf-8")
    Archive.finalize(d, **recording._write_db(d, data))
    fill = recording._fill_db

    async def scenario(call, hub, replies):
        async def text():
            return (await call("archive.messages", archive_id=d.name, thread_id=1))["result"]["messages"][0]["text"]

        def read_meanwhile(*args):  # by then the correction has the lock, and the old database is still in place
            assert next(hub.archive(d.name).iter_thread(1))["text"] == "helo"
            return fill(*args)

        if opened == "during it":
            if os.name == "nt":
                pytest.skip("Windows doesn't replace a file that is open: the correction says so and changes nothing")
            monkeypatch.setattr(recording, "_fill_db", read_meanwhile)
        with search_index.lock(d):
            correct = asyncio.create_task(call("recording.update", archive_id=d.name, edits={"0": "hello"}))
            await asyncio.sleep(0.3)
            assert await text() == "helo"
        assert "result" in await correct and await text() == "hello"

    rpc_calls(scenario)
