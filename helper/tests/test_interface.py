"""What the export screen relies on: purposes, live counts, the page preview, stopping, an honest
result, and one way of saying things in every format.

Synthetic data only. Run:  cd helper && pytest -q tests/test_interface.py
"""

from __future__ import annotations

import asyncio
import base64
import json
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

        rpc = Rpc(send, "direct")
        n = 0

        async def call(method, **params):
            nonlocal n
            n += 1
            await rpc.handle({"id": n, "method": method, "params": params})
            await asyncio.sleep(0.05)
            return next(r for r in replies if r.get("id") == n)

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
