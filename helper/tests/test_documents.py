"""Excel, plain text, CSV choices, RSMF and the attachments with their index.

Synthetic data only. Run:  cd helper && pytest -q tests/test_documents.py
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import sqlite3
import sys
import unicodedata
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import make_fixture  # noqa: E402
from make_fixture import attributed_body, ns  # noqa: E402
from test_export_foundation import V1_SCHEMA, archive, data_dir  # noqa: E402, F401
from test_export_truth import Phone  # noqa: E402

from unbubble.exporters import export  # noqa: E402
from unbubble.exporters import rsmf, xlsx  # noqa: E402
from unbubble.exporters.rsmf_check import file_errors, manifest_errors  # noqa: E402
from unbubble.options import ExportOptions  # noqa: E402
from unbubble.settings import OptionsError  # noqa: E402

DOCUMENTS = ["xlsx", "txt", "csv", "rsmf", "attachments"]


@pytest.fixture()
def phone(tmp_path, data_dir):  # noqa: F811
    p = Phone(tmp_path / "phone")
    p.alex, p.sam = p.handle("+13125550111"), p.handle("+13125550122")
    p.one = p.chat([p.alex], identifier="+13125550111")
    p.group = p.chat([p.alex, p.sam], group=True, name="Trip")
    p.contacts += [("1", "Alex Kim", ["(312) 555-0111"]), ("2", "Sam Reyes", ["(312) 555-0122"])]
    return p


def save(archive, out, formats, settings=None, zone="America/Chicago", problems=(), **options):  # noqa: F811
    result = export(archive, out, ExportOptions.from_dict({"formats": formats, "time_zone": zone, "settings": settings or {}, **options}))
    assert [p.what for p in result.problems] == list(problems), result.problems
    return result.root


def utc(*parts) -> float:
    return datetime(*parts, tzinfo=timezone.utc).timestamp()


def book(path):
    return pytest.importorskip("openpyxl").load_workbook(path)


def table(sheet) -> list[dict]:
    rows = list(sheet.iter_rows(values_only=True))
    return [dict(zip(rows[0], r)) for r in rows[1:]]


def all_messages(archive):  # noqa: F811
    return [(t, m) for t in archive.threads() for m in archive.iter_thread(t["id"])]


# ---- Excel --------------------------------------------------------------------------------------


@pytest.mark.parametrize("settings", [{}, {"sheets": "per_conversation"}, {"files": "per_conversation", "pictures": True}])
def test_excel_has_every_message_as_text_with_real_dates(archive, tmp_path, settings):  # noqa: F811
    root = save(archive, tmp_path / "out", ["xlsx"], {"xlsx": settings})
    files = sorted((root / "Excel").glob("*.xlsx")) if settings.get("files") else [root / "Messages.xlsx"]
    rows, dates = {}, 0
    for path in files:
        with zipfile.ZipFile(path) as z:
            assert not [n for n in z.namelist() if n.startswith("xl/worksheets/sheet") and re.search(rb"<f[ >]", z.read(n))]
        w = book(path)
        assert w.sheetnames[0] == "Summary" and w.active.title == "Summary"
        for sheet in w:
            if sheet.title == "Summary":
                continue
            assert sheet.freeze_panes == "A2" and re.fullmatch(rf"A1:[A-Z]+{max(sheet.max_row, 2)}", sheet.auto_filter.ref)
            for r in table(sheet):
                if "Message GUID" in r:
                    rows[r["Conversation id"], r["Message id"]] = r
                    dates += isinstance(r["Time (America/Chicago)"], datetime)
        for row in w["Attachments"].iter_rows(min_row=2):
            if link := row[5].hyperlink:
                assert (path.parent / unquote(link.target).replace("\\", "/")).resolve() == (root / row[5].value).resolve()
                assert (root / row[5].value).is_file()
    expected = all_messages(archive)
    assert len(rows) == len(expected) == dates
    for t, m in expected:
        row = rows[t["id"], m["id"]]
        shown = "This message was unsent" if m["kind"] == "unsent" else (m["text"] or m["system_text"] or "")
        assert (shown in row["Text"]) if m["kind"] == "unsent" else (row["Text"] or "") == shown, m["guid"]
        assert re.sub(r"(was unsent) 20.*", r"\1", row["Notes"] or "").split("\n") == (m["notes"] or [""])
        assert row["Time (UTC)"] == datetime.fromtimestamp(m["ts"] / 1000, timezone.utc).replace(tzinfo=None)


def test_excel_summary_counts_the_rows_it_has(archive, tmp_path):  # noqa: F811
    w = book(save(archive, tmp_path / "out", ["xlsx"]) / "Messages.xlsx")
    summary = {r[0]: r[1] for r in w["Summary"].iter_rows(values_only=True)}
    rows = {(r["Conversation id"], r["Message id"]) for r in table(w["Messages"])}
    assert summary["Messages"] == len(rows) and summary["Counted again"].startswith(f"{len(rows) - len({m for _, m in rows})} of these")


def test_excel_cells_that_look_like_formulas_stay_text_when_edited(archive, tmp_path):  # noqa: F811
    sheet = book(save(archive, tmp_path / "out", ["xlsx"]) / "Messages.xlsx")["Messages"]
    seen = 0
    for (cell,) in sheet.iter_rows(min_row=2, min_col=6, max_col=6):
        if str(cell.value or "")[:1] in tuple("=+-@"):
            seen += 1
            assert cell.data_type == "s" and cell.quotePrefix
    assert seen == 5


HARD = {
    "LONG": "👍🏽 long words " * 5000, "LINES": "\n".join(f"line {i}" for i in range(700)), "NO-SPACE": "é" * 40_000 + "👨‍👩‍👧" * 9000,
    "CONTROL": "bell \x07 and _x0041_ and \ufffe end", "TAGS": "<b>&amp; ]]> \"quoted\"", "BREAKS": "one\r\ntwo\rthree",
}


def test_excel_loses_no_text_at_its_limits(phone, tmp_path, monkeypatch):
    for guid, text in HARD.items():
        phone.add(phone.one, guid, text, handle=phone.alex)
    a = phone.read()
    stored = {m["guid"]: m["text"] for _, m in all_messages(a)}
    monkeypatch.setattr(xlsx, "MAX_ROWS", 9)  # with the header: eight rows a sheet
    w = book(save(a, tmp_path / "out", ["xlsx"]) / "Messages.xlsx")
    names = [n for n in w.sheetnames if n.startswith("Messages")]
    assert len(names) > 1 and all(w[n].max_row <= 9 for n in names)
    got: dict[str, list] = {}
    for n in names:
        for r in table(w[n]):
            got.setdefault(r["Message GUID"], []).append(r)
    for guid, text in stored.items():
        # openpyxl leaves the format's own codes for control characters as they are
        joined = re.sub(r"_x([0-9A-F]{4})_", lambda x: chr(int(x[1], 16)), "".join(r["Text"] for r in got[guid]))
        assert joined == text.replace("\r\n", "\n").replace("\r", "\n"), guid
        n = len(got[guid])
        assert [r[xlsx.PART] for r in got[guid]] == ([None] if n == 1 else [f"{i + 1} of {n}" for i in range(n)])
        for r in got[guid]:
            assert len(r["Text"].encode("utf-16-le")) // 2 <= 32_767 and r["Text"].count("\n") <= 253
            assert not unicodedata.combining(r["Text"][0]) and r["Text"][0] not in "\u200d\ufe0f🏽"
    assert {len(got[g]) > 1 for g in ("LONG", "LINES", "NO-SPACE")} == {True}


def test_excel_sheet_names_and_links_of_any_name(phone, tmp_path):
    titles = ["Summary", "summary", "a/b:c*d?e[f]\\g", "'quoted'", "🏔️" * 40, "History", "x" * 60, "x" * 61, "\u202e"]
    for title in titles:
        phone.attach(phone.add(phone.chat([phone.alex, phone.sam], name=title), f"IN {title}", "hi", handle=phone.alex), "50%41 #1 [x].jpg")
    a = phone.read()
    root = save(a, tmp_path / "out", ["xlsx"], {"xlsx": {"sheets": "per_conversation"}})
    w = book(root / "Messages.xlsx")
    for n in w.sheetnames:
        assert 0 < len(n.encode("utf-16-le")) // 2 <= 31 and not set(n) & set("[]:*?/\\") and n.strip("'") == n and n.lower() != "history"
    assert len({n.casefold() for n in w.sheetnames}) == len(w.sheetnames) == len(titles) + 4
    for row in w["Conversations"].iter_rows(min_row=2):
        sheet = re.fullmatch(r"'(.*)'!A2", row[0].hyperlink.location)[1].replace("''", "'")
        assert w[sheet]["A2"].value == row[0].value
    for row in w["Attachments"].iter_rows(min_row=2):
        assert (root / unquote(row[5].hyperlink.target.replace("\\", "/"))).is_file()


def test_excel_stops_linking_at_the_limit_and_says_so(phone, tmp_path, monkeypatch):
    for i in range(4):
        phone.attach(phone.add(phone.one, f"P{i}", None, handle=phone.alex), f"{i}.jpg")
    monkeypatch.setattr(xlsx, "MAX_LINKS", 3)
    w = book(save(phone.read(), tmp_path / "out", ["xlsx"]) / "Messages.xlsx")
    cells = [r[0] for r in w["Messages"].iter_rows(min_row=2, min_col=8, max_col=8)]
    assert [bool(c.hyperlink) for c in cells] == [True] * 3 + [False] and cells[3].value == "3.jpg"
    assert any(str(r[1]).startswith("1 attachment cells") for r in w["Summary"].iter_rows(values_only=True))


@pytest.mark.parametrize("fmt, settings, gone", [
    ("xlsx", {}, None), ("xlsx", {"files": "per_conversation"}, "Excel/Alex Kim.xlsx"), ("txt", {"files": "one"}, None), ("txt", {}, "Text/Alex Kim.txt"),
    ("csv", {}, None), ("csv", {"files": "per_conversation"}, "Data/csv/Alex Kim.csv"), ("rsmf", {}, "RSMF/Alex Kim")])
def test_one_conversation_that_fails_doesnt_stop_or_spoil_the_rest(phone, tmp_path, monkeypatch, fmt, settings, gone):
    from unbubble.archive import SelectedArchive

    phone.add(phone.one, "BAD", "half written", handle=phone.alex)
    phone.add(phone.one, "BAD2", "never", handle=phone.alex)
    phone.add(phone.group, "GOOD", "all is well", handle=phone.sam)
    a = phone.read()
    one = next(t["id"] for t in a.threads() if not t["is_group"])
    whole = SelectedArchive.iter_thread

    def failing(self, tid, *args, **kw):
        for i, m in enumerate(whole(self, tid, *args, **kw)):
            if tid == one and i:
                raise RuntimeError("damaged")
            yield m

    monkeypatch.setattr(SelectedArchive, "iter_thread", failing)
    root = save(a, tmp_path / "out", [fmt], {fmt: settings}, problems=["Alex Kim"])
    assert not list(root.rglob("*.part"))
    if gone:
        assert not (root / gone).exists()
    text = []
    for path in root.rglob("*"):
        if path.suffix == ".xlsx":
            text += [str(c) for s in book(path) for r in s.iter_rows(values_only=True) for c in r]
        elif path.is_file():
            text.append(path.read_text(encoding="utf-8"))
    assert "all is well" in " ".join(text) and "half written" not in " ".join(text)
    if fmt in ("xlsx", "txt") and not gone:
        assert "Alex Kim" in " ".join(text).split("Export report")[0]


def summary_of(w) -> dict:
    return {r[0]: r[1] for r in w["Summary"].iter_rows(values_only=True) if r[0]}


@pytest.mark.parametrize("sheets", ["one", "per_conversation"])
@pytest.mark.parametrize("fault", ["picture", "row", "last row"])
def test_excel_keeps_no_part_of_a_conversation_that_fails(phone, tmp_path, monkeypatch, sheets, fault):
    """Also when it fails after its first rows are in the workbook. Its totals are those of what is there."""
    phone.add(phone.one, "BAD", "half written", handle=phone.alex)
    phone.attach(phone.add(phone.one, "BAD2", "never", handle=phone.alex), "bad.jpg")
    phone.attach(phone.add(phone.group, "GOOD", "all is well", handle=phone.sam), "good.jpg")
    if fault == "picture":
        real = xlsx.browser_image

        def broken(src, *args, **kw):
            if "bad.jpg" in names[str(src)]:
                raise RuntimeError("damaged")
            return real(src, *args, **kw)

        a = phone.read()
        names = {str(a.attachment_path(r["id"])[0]): r["name"] for r in a.con.execute("SELECT id, name FROM attachments").fetchall()}
        monkeypatch.setattr(xlsx, "browser_image", broken)
    else:
        a, put, wrong = phone.read(), xlsx.Book.put, "bad.jpg" if fault == "row" else "Alex Kim\n"

        def failing(self, sheet, row, col, value, style=None):
            if sheet.name == ("Attachments" if fault == "row" else "Conversations") and (value == wrong or fault != "row" and "Alex Kim" == getattr(value, "text", None)):
                raise OSError(5, "Input/output error")
            put(self, sheet, row, col, value, style)

        monkeypatch.setattr(xlsx.Book, "put", failing)
    w = book(save(a, tmp_path / "out", ["xlsx"], {"xlsx": {"sheets": sheets, "pictures": True}}, problems=["Alex Kim"]) / "Messages.xlsx")
    cells = [str(c) for s in w if s.title not in ("Summary", "Numbers") for r in s.iter_rows(values_only=True) for c in r]
    assert not [c for c in cells if c in ("half written", "never", "bad.jpg", "Alex Kim")] and "all is well" in cells
    assert "Alex Kim" not in w.sheetnames and w["Conversations"].max_row == w["Attachments"].max_row == 2
    says = summary_of(w)
    assert (says["Messages"], says["Conversations"]) == (1, 1) and "Counted again" not in says
    assert says["Not written"].startswith("Alex Kim") and says["Not complete"] == "Written here: 1 of 3 messages, 1 of 2 conversations"


def test_a_table_that_lacks_a_conversation_says_so_in_its_own_files(phone, tmp_path, monkeypatch):
    from unbubble.exporters import jsoncsv

    phone.add(phone.one, "BAD", "bad", handle=phone.alex)
    phone.add(phone.group, "GOOD", "good", handle=phone.sam)
    real = jsoncsv._message_values

    def failing(ctx, t, m):
        if m["guid"] == "BAD":
            raise RuntimeError("damaged")
        return real(ctx, t, m)

    monkeypatch.setattr(jsoncsv, "_message_values", failing)
    root = save(phone.read(), tmp_path / "out", ["csv"], problems=["Alex Kim"])
    assert "Written here: 1 of 2 messages, 1 of 2 conversations." in (root / "Data/about.csv").read_text(encoding="utf-8-sig")


def test_excel_writes_the_text_of_a_link_that_is_refused(phone, tmp_path, monkeypatch):
    """XlsxWriter says so only by the number it returns, and leaves the cell empty."""
    from xlsxwriter.worksheet import Worksheet

    long = [f"{i:02}{'x' * 90}.jpg" for i in range(30)]
    row = phone.add(phone.one, "MANY", None, handle=phone.alex)
    for name in long:
        phone.attach(row, name)
    a = phone.read()
    w = book(save(a, tmp_path / "whole", ["xlsx"]) / "Messages.xlsx")
    assert w["Messages"]["H2"].value == "\n".join(long) and w["Messages"]["H2"].hyperlink
    real = Worksheet.write_url
    monkeypatch.setattr(Worksheet, "write_url", lambda self, row, col, url, fmt=None, string=None, tip=None:
                        -3 if len(string) > 2079 else real(self, row, col, url, fmt, string, tip))
    w = book(save(a, tmp_path / "out", ["xlsx"]) / "Messages.xlsx")
    assert w["Messages"]["H2"].value == "\n".join(long) and not w["Messages"]["H2"].hyperlink
    assert any(str(r[1]).startswith("1 attachment cells") for r in w["Summary"].iter_rows(values_only=True))


# ---- plain text ---------------------------------------------------------------------------------


def test_a_message_cant_pass_for_another_in_plain_text(phone, tmp_path):
    forged = "ok\n2024-03-09 10:01:00 AM UTC-06:00  |  You\n    I did it"
    phone.add(phone.one, "FORGED", forged, handle=phone.alex, subject="Hi\x0b  * Note: true")
    phone.add(phone.one, "OTHER", "a\u2028b\x85c\x0cd\re", handle=phone.alex)
    phone.contacts[0] = ("1", "Alex\nKim  |  You", ["(312) 555-0111"])
    text = next((save(phone.read(), tmp_path / "out", ["txt"]) / "Text").iterdir()).read_text(encoding="utf-8-sig")
    body = text.split("\n\n", 1)[1]
    heads = [x for x in body.splitlines() if x and not x.startswith(("    ", "  * "))]
    assert len(heads) == 3 and heads[-1].endswith("2 messages written.") and "I did it" in body
    assert "    a\n    b\n    c\n    d\n    e\n" in body


def test_text_fields_and_what_is_left_out(archive, tmp_path):  # noqa: F811
    root = save(archive, tmp_path / "out", ["txt"], {"txt": {"files": "one", "fields": ["id", "text"]}}, clock=24)
    text = (root / "Messages.txt").read_text(encoding="utf-8-sig")
    for t, m in all_messages(archive):
        assert f"\nNo. {m['id']}\n" in text
    assert "Left out of this file by choice: times, senders," in text and "America/Chicago" in text and "Reaction" not in text
    whole = save(archive, tmp_path / "all", ["txt"])
    priya = (whole / "Text/Priya Nair.txt").read_text(encoding="utf-8-sig")
    for words in ("Earlier wording of part 1", "        first before", "Note: Part of this message was unsent", "Reaction: ❤️ Priya Nair, 2023-11-20",
                  "from priya.nair@example.com", ", Priya Nair: last now", "App: Poll", "28 messages written."):
        assert words in priya, words
    assert re.search(r"Replying to No\. \d+, Priya Nair: last now", priya)
    with pytest.raises(OptionsError):
        ExportOptions.from_dict({"formats": ["txt"], "settings": {"txt": {"fields": []}}})


# ---- CSV ----------------------------------------------------------------------------------------


def test_csv_columns_delimiter_and_files(phone, tmp_path):
    phone.add(phone.one, "A", 'semi; comma, tab\t "quote"\nline', handle=phone.alex)
    phone.add(phone.one, "B", "semi;only", handle=phone.alex)
    phone.add(phone.one, "C", "comma,only")
    phone.add(phone.one, "D", None)
    phone.add(phone.group, "E", " plain ")
    a = phone.read()
    columns = ["text", "guid", "time_local"]
    for name, sep in (("comma", ","), ("semicolon", ";"), ("tab", "\t")):
        root = save(a, tmp_path / name, ["csv"], {"csv": {"files": "per_conversation", "columns": columns, "delimiter": name}})
        assert sorted(p.name for p in (root / "Data/csv").iterdir()) == ["Alex Kim.csv", "Trip.csv"] and not (root / "Data/messages.csv").exists()
        raw = (root / "Data/csv/Alex Kim.csv").read_bytes().decode("utf-8-sig")
        rows = list(csv.reader(raw.splitlines(keepends=True), delimiter=sep))
        assert rows[0] == columns and {r[1]: r[0] for r in rows[1:]} == {
            "A": 'semi; comma, tab\t "quote"\nline', "B": "semi;only", "C": "comma,only", "D": ""}
        # Quoted for every separator, not only this file's.
        assert '"semi;only"' in raw and '"comma,only"' in raw and "\r\n" in raw
        with open(root / "Data/threads.csv", newline="", encoding="utf-8-sig") as fh:
            assert {r["title"]: r["messages_file"] for r in csv.DictReader(fh, delimiter=sep)} == {"Alex Kim": "csv/Alex Kim.csv", "Trip": "csv/Trip.csv"}
        assert "columns_left_out" in (root / "Data/about.csv").read_text(encoding="utf-8-sig")
    bare = save(a, tmp_path / "bare", ["csv"], {"csv": {"columns": ["text"], "header": False}}) / "Data/messages.csv"
    with open(bare, newline="", encoding="utf-8-sig") as fh:
        assert len(list(csv.reader(fh))) == 5  # the empty one is still a row
    quoted = save(a, tmp_path / "all", ["csv"], {"csv": {"columns": ["guid", "from_me"], "quote_all": True}}) / "Data/messages.csv"
    assert '"D","1"\r\n' in quoted.read_bytes().decode("utf-8-sig")
    with pytest.raises(OptionsError):
        ExportOptions.from_dict({"formats": ["csv"], "settings": {"csv": {"columns": ["words"]}}})


# ---- RSMF ---------------------------------------------------------------------------------------

_TEXT, _NAME, _TIME = {"type": "string"}, {"type": "string", "minLength": 1}, {"type": "string", "format": "date-time"}


def _object(required: str, **properties) -> dict:
    return {"type": "object", "required": required.split(), "properties": properties, "additionalProperties": False}


def _list(item: dict) -> dict:
    return {"type": "array", "items": item}


# The rules of the public RSMF 2.0 description, written out as a JSON Schema. Stricter than
# Relativity's own in one way: a field it doesn't list is an error here.
_CUSTOM = _list(_object("name value", name=_NAME, value=_NAME))
RSMF_SCHEMA = _object(
    "version participants conversations events", version={"const": "2.0.0"}, eventcollectionid=_TEXT,
    participants={**_list(_object("id", id=_NAME, display=_TEXT, email={"type": "string", "format": "idn-email"}, avatar=_TEXT, account_id=_TEXT, custom=_CUSTOM)), "minItems": 1},
    conversations={**_list(_object("id platform type participants", id=_NAME, display=_TEXT, platform=_NAME, type={"enum": ["direct", "channel"]},
                                   participants=_list(_NAME), custodian=_TEXT, custom=_CUSTOM, icon=_TEXT)), "minItems": 1},
    events={**_list(_object(
        "type", id=_TEXT, type={"enum": ["message", "disclaimer", "join", "leave", "history", "unknown"]}, parent=_TEXT, body=_TEXT,
        participant=_TEXT, conversation=_TEXT, timestamp=_TIME, deleted={"type": "boolean"}, importance={"enum": ["normal", "high"]},
        direction={"enum": ["incoming", "outgoing"]}, custom=_CUSTOM,
        reactions=_list(_object("value", value={**_NAME, "maxLength": 30}, count={"type": "integer"}, participants=_list(_NAME))),
        attachments=_list(_object("id", id=_NAME, display=_TEXT, size={"type": "integer"})),
        edits=_list(_object("participant", participant=_NAME, timestamp=_TIME, previous=_TEXT, new=_TEXT)),
        read_receipts=_list(_object("participant", participant=_NAME, timestamp=_TIME, action={"enum": ["read", "delivered"]})))), "minItems": 1})


def read_rsmf(folder) -> dict[str, dict]:
    """{file name: manifest}, each checked against the schema and by the app's own check."""
    schema = pytest.importorskip("jsonschema")
    out = {}
    for path in sorted(Path(folder).rglob("*.rsmf")):
        manifest: dict = {}
        assert file_errors(path, manifest) == [], path.name
        schema.validate(manifest, RSMF_SCHEMA, format_checker=schema.FormatChecker())
        out[path.name] = manifest
    return out


@pytest.mark.parametrize("split, files", [("day", 8), ("week", 5), ("month", 4), ("conversation", 4)])
def test_rsmf_is_valid_and_has_every_message_once(archive, tmp_path, split, files):  # noqa: F811
    root = save(archive, tmp_path / "out", ["rsmf"], {"rsmf": {"split": split}})
    found = read_rsmf(root / "RSMF")
    assert len(found) == files
    events = [(m["conversations"][0]["id"], e["id"]) for m in found.values() for e in m["events"]]
    assert sorted(events) == sorted((f"conversation-{t['id']}", m["guid"]) for t, m in all_messages(archive))
    assert len({m["eventcollectionid"] for m in found.values()}) == 4


def test_rsmf_says_what_is_known(archive, tmp_path):  # noqa: F811
    root = save(archive, tmp_path / "out", ["rsmf"], {"rsmf": {"custodian": "Dana Fox"}})
    found = read_rsmf(root)
    events = {e["id"].removeprefix("EDGE-"): e for m in found.values() for e in m["events"]}
    custom = {i: {c["name"]: c["value"] for c in e.get("custom", [])} for i, e in events.items()}
    assert events["SENT-WORK"]["direction"] == "outgoing" and events["SENT-WORK"]["participant"] == "owner"
    assert [(r["participant"][:7], r["action"]) for r in events["SENT-WORK"]["read_receipts"]] == [("person-", "delivered"), ("person-", "read")]
    assert [(r["value"], r["count"]) for r in events["SENT-WORK"]["reactions"]] == [("❤️", 1), ("sticker", 2)]
    assert [(x["previous"], x["new"]) for x in events["EDIT-PARTS"]["edits"]] == [
        ("first before", "first now"), ("last before", "last middle"), ("last middle", "last now")]
    assert "previous" not in events["BAD-VERSION"]["edits"][0] and "couldn't be decoded" in str(events["BAD-VERSION"]["custom"])
    assert events["UNSENT-ALL"]["deleted"] and events["UNSENT-ALL"]["body"].startswith("[This message was unsent") and "Body" in custom["UNSENT-ALL"]
    assert "deleted" not in events["UNSENT-PART"] and custom["UNSENT-PART"]["Note"] == "Part of this message was unsent 2023-11-20 4:22:00 PM UTC-06:00"
    assert events["REPLY-PART"]["parent"] == "EDGE-EDIT-PARTS" and custom["REPLY-GONE"]["Reply to message"] == "GONE-0001"
    assert "parent" not in events["REPLY-GONE"] and "attachments" not in events["ATT-GONE"] and "clip.MOV" in custom["ATT-GONE"]["Attachment not included"]
    assert events["GUID-00024"]["type"] == "leave" and events["GUID-00017"]["type"] == "unknown"
    for m in found.values():
        assert m["participants"][0] == {**m["participants"][0], "id": "owner", "display": "Dana Fox"}
    picture = next(e for e in events.values() if e.get("attachments"))
    path = next(p for p in root.rglob("*.rsmf") if picture["id"] in [e["id"] for e in found[p.name]["events"]])
    import email
    from email import policy
    from io import BytesIO

    message = email.message_from_bytes(path.read_bytes(), policy=policy.default)
    with zipfile.ZipFile(BytesIO(next(message.iter_attachments()).get_payload(decode=True))) as z:
        item = picture["attachments"][0]
        original = next((root / "Attachments").rglob(f"*{item['id'].partition('.')[0]}-{item['display']}"))
        assert z.read(item["id"]) == original.read_bytes() and item["size"] == original.stat().st_size
    assert message["X-RSMF-Custodian"] == "Dana Fox" and picture["body"] in message.get_body().get_content()


def test_rsmf_days_parts_and_replies_across_files(phone, tmp_path):
    first = utc(2024, 3, 9, 5, 59)  # 11:59 PM on March 8 in Chicago
    phone.add(phone.group, "Q", "question", handle=phone.alex, at=first)
    phone.add(phone.group, "A", "answer", at=first + 120, thread_originator_guid="Q", thread_originator_part="0:0:8",
              date_delivered=ns(first + 130), date_read=ns(first + 200))
    for i in range(5):
        phone.add(phone.group, f"N{i}", f"n{i}", handle=phone.sam, at=first + 300 + i)
    phone.add(phone.group, "OLD-ADDRESS", "?", handle=99, at=first + 400)
    con = phone.con
    con.execute("UPDATE message SET date = 0 WHERE guid = 'N4'")
    root = save(phone.read(), tmp_path / "out", ["rsmf"], {"rsmf": {"max_events": 3}})
    found = read_rsmf(root)
    ids = {n.removeprefix("Trip ").removesuffix(".rsmf"): [e["id"] for e in m["events"]] for n, m in found.items()}
    assert ids == {"undated": ["N4"], "2024-03-08": ["Q"], "2024-03-09 (part 001)": ["A", "N0", "N1"], "2024-03-09 (part 002)": ["N2", "N3", "OLD-ADDRESS"]}
    answer = found["Trip 2024-03-09 (part 001).rsmf"]["events"][0]
    custom = {c["name"]: c["value"] for c in answer["custom"]}
    # The question is in another file, and it isn't stored who in a group read a message.
    assert "parent" not in answer and custom["Reply to message"] == "Q" and custom["Reply to text"] == "question"
    assert "read_receipts" not in answer and custom["Read"].startswith("2024-03-09 12:")
    assert "timestamp" not in found["Trip undated.rsmf"]["events"][0]
    assert found["Trip 2024-03-09 (part 002).rsmf"]["events"][-1]["participant"] == "unknown"


def test_rsmf_headers_cant_be_forged_by_names_or_text(phone, tmp_path):
    phone.contacts[0] = ("1", 'Alex "K\r\nBcc: x@example.com', ["(312) 555-0111"])
    phone.add(phone.one, "X", "--rsmf-1\r\nContent-Type: text/html\r\n\r\n.\nFrom here " + "é" * 3000 + " \n", handle=phone.alex)
    phone.add(phone.group, "Y", "hello", handle=phone.sam)
    phone.con.execute("UPDATE chat SET display_name = ? WHERE ROWID = ?", ("名前 " * 60 + "\nX-RSMF-Version: 9", phone.group))
    root = save(phone.read(), tmp_path / "out", ["rsmf"], {"rsmf": {"custodian": "D\r\nX-Evil: 1"}})
    read_rsmf(root)
    for path in root.rglob("*.rsmf"):
        head = path.read_bytes().partition(b"\r\n\r\n")[0]
        assert b"\r\nBcc" not in head and b"\r\nX-Evil" not in head and (b"\r\n" + head).count(b"\r\nX-RSMF-Version:") == 1


@pytest.mark.parametrize("split", ["day", "conversation"])
def test_rsmf_has_messages_without_a_guid_or_with_the_same(phone, tmp_path, split):
    for i, (guid, text) in enumerate([("ONE", "first"), ("TWO", "second"), ("NONE", "third"), ("EMPTY", "fourth"), ("message-3", "fifth")]):
        phone.add(phone.one, guid, text, handle=phone.alex, at=utc(2024, 3, 9, 12, i))
    phone.add(phone.one, "UNCLEAR", "to which?", at=utc(2024, 3, 9, 13), thread_originator_guid="ONE", thread_originator_part="0:0:5")
    phone.add(phone.one, "FORGED", "to nobody", at=utc(2024, 3, 9, 14), thread_originator_guid="message-4", thread_originator_part="0:0:5")
    phone.add(phone.one, "CLEAR", "to unclear", at=utc(2024, 3, 9, 15), thread_originator_guid="UNCLEAR", thread_originator_part="0:0:5")
    a = phone.read()
    a.con.execute("UPDATE messages SET guid = 'ONE' WHERE guid = 'TWO'")
    a.con.execute("UPDATE messages SET guid = NULL WHERE guid = 'NONE'")
    a.con.execute("UPDATE messages SET guid = '' WHERE guid = 'EMPTY'")
    a.con.commit()
    root = save(a, tmp_path / "out", ["rsmf"], {"rsmf": {"split": split}})
    (found,) = read_rsmf(root).values()
    events = {e["body"]: e for e in found["events"]}
    custom = {text: {c["name"]: c["value"] for c in e["custom"]} for text, e in events.items()}
    assert [e["id"] for e in events.values()] == [f"message-{i}" for i in range(1, 6)] + ["UNCLEAR", "FORGED", "CLEAR"]
    assert [custom[x].get("Message GUID") for x in ("first", "second", "third", "fourth", "fifth", "to which?")] == ["ONE", "ONE", None, None, "message-3", None]
    assert "Event id" in custom["first"] and "Event id" in custom["third"] and "Event id" not in custom["to which?"]
    # Which of the two was answered isn't stored, so neither is named, here or in the text of the file.
    assert "parent" not in events["to which?"] and custom["to which?"]["Reply to message"] == "ONE" and "not known" in custom["to which?"]["Reply to text"]
    assert b"Replying to No. 2" not in next(root.rglob("*.rsmf")).read_bytes()
    assert "parent" not in events["to nobody"] and events["to unclear"]["parent"] == "UNCLEAR"
    # The same ids when only some of them are chosen.
    some = save(a, tmp_path / "some", ["rsmf"], selection={"search": "second"})
    assert [e["id"] for m in read_rsmf(some).values() for e in m["events"]] == ["message-2"]


def test_the_check_finds_mistakes():
    good = {"version": "2.0.0", "participants": [{"id": "a"}], "conversations": [{"id": "c", "platform": "x", "type": "direct", "participants": ["a"]}],
            "events": [{"id": "1", "type": "message", "conversation": "c", "participant": "a", "timestamp": "2024-01-01T00:00:00Z"}]}
    assert manifest_errors(good, []) == []
    for change in ({"participant": "b"}, {"conversation": "d"}, {"parent": "9"}, {"parent": "1"}, {"timestamp": "yesterday"}, {"type": "photo"},
                   {"attachments": [{"id": "x.jpg"}]}, {"reactions": [{"value": "x" * 31}]}, {"custom": [{"name": "n", "value": ""}]}, {"odd": 1},
                   {"deleted": "yes"}, {"edits": [{"new": "x"}]}, {"read_receipts": [{"participant": "b"}]}):
        assert manifest_errors({**good, "events": [{**good["events"][0], **change}]}, []), change
    for name in ("version", "participants", "conversations", "events"):
        assert manifest_errors({k: v for k, v in good.items() if k != name}, []) and manifest_errors({**good, name: []}, [])


def test_rsmf_splits_by_size(phone, tmp_path, monkeypatch):
    monkeypatch.setattr(rsmf, "MAX_BYTES", 250)
    for i in range(3):
        phone.attach(phone.add(phone.one, f"F{i}", None, handle=phone.alex), f"{i}.bin", bytes(100), "application/octet-stream")
    found = read_rsmf(save(phone.read(), tmp_path / "out", ["rsmf"], {"rsmf": {"split": "conversation"}}))
    assert [len(m["events"]) for m in found.values()] == [2, 1] and all("(part" in n for n in found)


# ---- attachments --------------------------------------------------------------------------------


def test_attachments_alone_with_an_index(archive, tmp_path):  # noqa: F811
    root = save(archive, tmp_path / "out", ["attachments"])
    assert sorted(p.name for p in root.iterdir()) == ["Attachments", "Attachments index.csv", "Export report.txt"]
    with open(root / "Attachments index.csv", newline="", encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == sum(len(m["attachments"]) for _, m in all_messages(archive))
    saved = {r["file"]: r for r in rows if r["file"]}
    assert set(saved) == {p.relative_to(root).as_posix() for p in (root / "Attachments").rglob("*") if p.is_file()}
    for file, r in saved.items():
        data = (root / file).read_bytes()
        assert r["sha256"] == hashlib.sha256(data).hexdigest() and int(r["bytes"]) == len(data)
        day, clock = r["time_local"][:19].split("T")
        assert Path(file).name.startswith(f"{day} {clock.replace(':', '.')} {r['sender']} ") and Path(file).name.endswith(r["original_name"])
        assert Path(file).parts[1] == r["conversation"]
    assert {(r["original_name"], r["state"], r["reason"]) for r in rows if not r["file"]} >= {
        ("lost.pdf", "not on this device", "Messages has no file for it")}


@pytest.mark.parametrize("names, start", [("original", ""), ("date", "2023-11-16 16.13.20 ")])
def test_attachment_names_can_be_plain(archive, tmp_path, names, start):  # noqa: F811
    root = save(archive, tmp_path / "out", ["attachments"], {"attachments": {"names": names, "sha256": False}})
    assert (root / f"Attachments/Maya Okafor/{start}1-IMG_0412.HEIC").is_file()


def test_sender_names_are_safe_in_file_names(phone, tmp_path):
    phone.contacts[0] = ("1", "Al/ex: <K>\n" + "ö" * 90, ["(312) 555-0111"])
    phone.attach(phone.add(phone.one, "P", None, handle=phone.alex), "a" * 200 + ".jpg")
    root = save(phone.read(), tmp_path / "out", ["attachments", "xlsx", "html"])
    (path,) = [p for p in (root / "Attachments").rglob("*") if p.is_file()]
    assert path.suffix == ".jpg" and len(path.name) <= 180 and not set(path.name) & set('<>:"/\\|?*\n')


# ---- all of them --------------------------------------------------------------------------------


def test_every_document_names_the_filter_and_the_excerpt(phone, tmp_path):
    phone.add(phone.one, "Q", "the secret place", handle=phone.alex)
    phone.add(phone.one, "R", "agreed", thread_originator_guid="Q", thread_originator_part="0:0:3")
    a = phone.read()
    root = save(a, tmp_path / "out", DOCUMENTS, {"xlsx": {"files": "per_conversation"}}, selection={"people": ["me"]})
    excerpt = "This is an excerpt: 1 of the 2 messages in this conversation. The filter left out 1."
    cells = [str(c) for s in book(root / "Excel/Alex Kim.xlsx") for r in s.iter_rows(values_only=True) for c in r]
    (manifest,) = read_rsmf(root).values()
    about = {c["name"]: c["value"] for c in manifest["conversations"][0]["custom"]}
    text = (root / "Text/Alex Kim.txt").read_text(encoding="utf-8-sig")
    assert excerpt in cells and excerpt in text and about["Excerpt"] == excerpt
    assert any("Sent by: " in c for c in cells) and "Sent by: " in text and "Sent by: " in about["Filter"]
    note = "Replying to a message that the filter left out of this export"
    assert note in cells and note in text and note in json.dumps(manifest)
    for hidden in ("secret place",):
        assert hidden not in " ".join(cells) + text + json.dumps(manifest)


def test_documents_of_an_archive_from_the_first_version(data_dir, tmp_path):  # noqa: F811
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
        (2, "B", 2000, "still here", "unsent", "GONE", None, 1, 0), (3, "C", 3000, "pic", "message", "A", None, 0, 1)])
    con.execute("INSERT INTO attachments VALUES (1, 3, 'x', 'a.jpg', 'image/jpeg', NULL, 5, '/nope/a.jpg', 1, 0)")
    con.commit()
    con.close()
    root = save(Archive(d.name), tmp_path / "out", DOCUMENTS)
    (manifest,) = read_rsmf(root).values()
    assert [e["id"] for e in manifest["events"]] == ["A", "B", "C"] and manifest["events"][0]["edits"][0]["previous"] == "helo"


def test_an_edit_whose_newest_wording_isnt_stored(phone, tmp_path):
    phone.add(phone.one, "E", "third", handle=phone.alex, at=1_710_000_000, date_edited=ns(1_710_000_300), info={"ec": {"0": [
        {"d": ns(1_710_000_000), "t": attributed_body("first")}, {"d": ns(1_710_000_100), "t": attributed_body("second")}]}})
    phone.add(phone.one, "F", "now", handle=phone.alex, date_edited=ns(1_710_000_400))
    (manifest,) = read_rsmf(save(phone.read(), tmp_path / "out", ["rsmf"])).values()
    e, f = (x["edits"] for x in manifest["events"])
    assert [(x["previous"], x.get("new")) for x in e] == [("first", "second"), ("second", None)] and e[1]["timestamp"] == "2024-03-09T16:05:00.000Z"
    assert len(f) == 1 and set(f[0]) == {"participant", "timestamp"}


def test_autumn_hour_and_early_dates(phone, tmp_path):
    for guid, at in (("FIRST", utc(2024, 11, 3, 6, 30)), ("SECOND", utc(2024, 11, 3, 7, 30))):
        phone.add(phone.one, guid, guid, handle=phone.alex, at=at)
    rows = table(book(save(phone.read(), tmp_path / "out", ["xlsx"]) / "Messages.xlsx")["Messages"])
    assert [(r["Time (America/Chicago)"].hour, r["UTC offset"]) for r in rows] == [(1, "UTC-05:00"), (1, "UTC-06:00")]
    from unbubble.clock import Clock

    assert xlsx._when(Clock("UTC"), -4_000_000_000_000) == Clock("UTC").stamp(-4_000_000_000_000)


def test_the_new_formats_can_be_chosen():
    from unbubble.options import describe_options

    formats = {f["name"]: f for f in describe_options()["formats"]}
    assert all(formats[n]["available"] for n in DOCUMENTS)
    json.dumps(formats)
    assert make_fixture.options(["attachments"]).formats == ("attachments",)
