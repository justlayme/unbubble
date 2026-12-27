"""Choosing messages: options, the filter, search, the conversation list and the command line.

Synthetic data only. Run:  cd helper && pytest -q tests/test_selection.py
"""

from __future__ import annotations

import asyncio
import csv
import hashlib
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import make_fixture  # noqa: E402
from test_export_foundation import V1_SCHEMA, _pdf_text, _viewer, archive, data_dir  # noqa: E402, F401
from test_export_truth import Phone  # noqa: E402

from unbubble import query  # noqa: E402
from unbubble.clock import Clock  # noqa: E402
from unbubble.exporters import NothingSelected, export, plan  # noqa: E402
from unbubble.options import ExportOptions, describe_options  # noqa: E402
from unbubble.selection import Selection, SelectionError, attachment_type  # noqa: E402
from unbubble.settings import OptionsError  # noqa: E402

UTC = Clock("UTC")
CHICAGO = Clock("America/Chicago")


def utc(*parts) -> float:
    return datetime(*parts, tzinfo=timezone.utc).timestamp()


@pytest.fixture()
def phone(tmp_path, data_dir):  # noqa: F811
    """Alex in a chat of two, and a group with Alex and Sam."""
    p = Phone(tmp_path / "phone")
    p.alex, p.sam = p.handle("+13125550111"), p.handle("+13125550122")
    p.one = p.chat([p.alex], identifier="+13125550111")
    p.group = p.chat([p.alex, p.sam], group=True, name="Trip")
    p.contacts += [("1", "Alex Kim", ["(312) 555-0111"]), ("2", "Sam Reyes", ["(312) 555-0122"])]
    return p


def guids(archive, clock=UTC, **selection):  # noqa: F811
    """What a search finds, checked against what an export of the same selection would hold."""
    chosen = Selection(**selection)
    found, after = [], None
    while True:
        page = archive.find(chosen, clock, limit=3, after=after)
        found += [h["id"] for h in page["hits"]]
        after = page["next"]
        if not after:
            break
    assert len(found) == len(set(found)) == page["total"]
    view = archive.select(chosen, clock)
    try:
        exported = {m["id"] for t in view.threads() for m in view.iter_thread(t["id"])}
        assert exported == set(found) and view.totals["messages"] == len(found)
        assert view.totals["messages"] + view.totals["left_out"] == archive.counts()["total"]
        for t in view.threads():
            assert t["message_count"] == len(list(view.iter_thread(t["id"]))) == view.counts(t["id"])["total"]
    finally:
        view.close()
    names = dict(archive.con.execute("SELECT id, guid FROM messages").fetchall())
    return [names[i] for i in found]


# ---- options ------------------------------------------------------------------------------------


def test_options_survive_json():
    made = ExportOptions(formats=["pdf", "csv"], selection=Selection(threads=[3, 1], start="2024-03-01", people=["me", 2], search='"a b" OR c'),
                         time_zone="europe/london", clock=24, settings={"pdf": {"page_size": "a4"}})
    assert made.time_zone == "Europe/London" and made.settings["pdf"].page_size == "a4" and made.settings["csv"].delimiter == "comma"
    again = ExportOptions.from_dict(json.loads(json.dumps(made.to_dict())))
    assert again == made and again.to_dict() == made.to_dict()
    assert set(made.settings) >= {"pdf", "csv", "xlsx", "txt", "rsmf", "evidence"}


@pytest.mark.parametrize("bad, where", [
    ({"formats": []}, "formats"), ({"formats": ["docx"]}, "formats"), ({"formats": "pdf"}, "formats"), ({"format": ["pdf"]}, "format"),
    ({"formats": ["evidence"]}, "formats"),
    ({"clock": 13}, "clock"), ({"clock": True}, "clock"), ({"include_attachments": "no"}, "include_attachments"),
    ({"time_zone": "Mars/Base"}, "time_zone"), ({"time_zone": ""}, "time_zone"),
    ({"settings": {"pdf": {"paper": "a4"}}}, "settings.pdf.paper"), ({"settings": {"pdf": {"page_size": "a9"}}}, "settings.pdf.page_size"),
    ({"settings": {"docx": {}}}, "settings.docx"), ({"settings": []}, "settings"),
    ({"selection": {"thread": [1]}}, "selection.thread"), ({"selection": {"threads": []}}, "selection"),
    ({"selection": {"threads": [True]}}, "selection.threads"), ({"selection": {"threads": 1}}, "selection.threads"),
    ({"selection": {"start": "03/01/2024"}}, "selection.start"), ({"selection": {"end": "2024-02-30"}}, "selection.end"),
    ({"selection": {"start": "2024-03-01T10:00:00Z"}}, "selection.start"),
    ({"selection": {"start": "2024-03-02", "end": "2024-03-01"}}, "selection"), ({"selection": {"people": ["Alex"]}}, "selection.people"),
    ({"selection": {"attachments": ["photos"]}}, "selection.attachments"), ({"selection": {"messages": []}}, "selection"),
    ({"selection": {"search_in": ["files"]}}, "selection.search_in"),
    ({"selection": {"search": "a AND"}}, "selection.search"), ({"selection": {"search": "  "}}, "selection.search"),
])
def test_bad_options_are_errors_that_name_the_option(bad, where):
    with pytest.raises(OptionsError) as e:
        ExportOptions.from_dict(bad)
    assert e.value.where == where, str(e.value)


def test_an_exporter_joins_by_existing(tmp_path, monkeypatch, phone):
    """A new file in exporters/ is all it takes."""
    from dataclasses import dataclass

    from unbubble.exporters import registry
    from unbubble.settings import Block, option

    monkeypatch.setattr(registry, "_REGISTRY", dict(registry._REGISTRY))

    @dataclass(frozen=True)
    class Settings(Block):
        shout: bool = option(False, "Capitals")

    seen = []

    def write(ctx, settings, progress):
        for t in ctx.threads:
            with ctx.conversation(t, "demo"):
                text = "\n".join(m["text"] for m in ctx.archive.iter_thread(t["id"]))
                (ctx.root / f"{ctx.thread_dirs[t['id']]}.demo").write_text(text.upper() if settings.shout else text)

    def last(ctx, settings, progress):
        seen.extend(sorted(p.name for p in ctx.root.iterdir()))

    registry.register(registry.Exporter("demo", "Demo", write, Settings))
    registry.register(registry.Exporter("seal", "Seal", last, needs_others=True, order=0))
    phone.add(phone.one, "A", "hello", handle=phone.alex)
    options = ExportOptions.from_dict({"formats": ["seal", "demo"], "settings": {"demo": {"shout": True}}})
    root = export(phone.read(), tmp_path / "out", options).root
    assert (root / "Alex Kim.demo").read_text() == "HELLO"
    assert "Export report.txt" in seen and "Alex Kim.demo" in seen  # it runs when everything else is there
    assert any(f["name"] == "demo" and f["settings"][0]["name"] == "shout" for f in describe_options()["formats"])


# ---- dates --------------------------------------------------------------------------------------


@pytest.mark.parametrize("start, end, first, last", [
    ("2024-03-01", "2024-03-01", (2024, 3, 1, 6), (2024, 3, 2, 6)),
    ("2024-03-01T09:30", "2024-03-01T09:30", (2024, 3, 1, 15, 30), (2024, 3, 1, 15, 31)),
    ("2024-03-01T09:30:05", "2024-03-01 09:30:05", (2024, 3, 1, 15, 30, 5), (2024, 3, 1, 15, 30, 6)),
    ("2024-03-10", "2024-03-10", (2024, 3, 10, 6), (2024, 3, 11, 5)),  # 23 hours
    ("2024-11-03", "2024-11-03", (2024, 11, 3, 5), (2024, 11, 4, 6)),  # 25 hours
    ("2024-11-03T01:30", "2024-11-03T01:30", (2024, 11, 3, 6, 30), (2024, 11, 3, 7, 31)),  # it was 1:30 twice
    ("2024-11-03T00:59", "2024-11-03T00:59", (2024, 11, 3, 5, 59), (2024, 11, 3, 6, 0)),
    ("2024-03-10T02:30", "2024-03-10T02:30", (2024, 3, 10, 8), (2024, 3, 10, 8)),  # it was never 2:30: nothing
])
def test_dates_include_both_ends_in_the_chosen_zone(start, end, first, last):
    low, high = CHICAGO.bounds(start, end)
    assert (low, high) == (int(utc(*first) * 1000), int(utc(*last) * 1000) - 1)


def test_the_last_day_that_there_is_can_be_an_end(phone):
    phone.add(phone.one, "NOW", "x", handle=phone.alex)
    a = phone.read()
    assert Selection(start="2024-01-01", end="9999-12-31") and guids(a, start="2024-01-01", end="9999-12-31") == ["NOW"]
    with pytest.raises(SelectionError) as e:  # there, that day ends after the last one that can be told
        a.find(Selection(start="2024-01-01", end="9999-12-31"), CHICAGO)
    assert e.value.where == "end"
    with pytest.raises(SelectionError):
        Selection(start="9999-12-31T10:00", end="2024-01-01")
    assert Selection(start="2024-03-01T23:59", end="2024-03-01")


@pytest.mark.parametrize("value", ["nan", "inf", "-inf", "1e999"])
@pytest.mark.parametrize("name", ["margin", "max_mb"])
def test_a_number_that_is_none_is_refused(name, value):
    from unbubble.exporters.registry import exporters

    assert exporters()["pdf"].settings.read_text(name, value) == pytest.approx(float(value), nan_ok=True)  # as `--set` reads it
    with pytest.raises(OptionsError) as e:
        ExportOptions.from_dict({"formats": ["pdf"], "settings": {"pdf": {name: float(value)}}})
    assert e.value.where == f"settings.pdf.{name}"
    with pytest.raises(OptionsError):
        ExportOptions.from_dict({"formats": ["pdf"], "settings": {"pdf": {name: 10 ** 400}}})


def test_a_day_that_starts_at_one_in_the_morning():
    low, _ = Clock("America/Sao_Paulo").bounds("2018-11-04", None)
    assert low == int(utc(2018, 11, 4, 3) * 1000)


def test_messages_at_the_edges_of_a_day(phone):
    for guid, at in {"BEFORE": utc(2024, 3, 1, 5, 59, 59) + 0.999, "FIRST": utc(2024, 3, 1, 6), "LAST": utc(2024, 3, 2, 5, 59, 59) + 0.5,
                     "AFTER": utc(2024, 3, 2, 6)}.items():
        phone.add(phone.one, guid, guid.lower(), handle=phone.alex, at=at)
    phone.add(phone.one, "UNDATED", "no date", handle=phone.alex, date=0)
    a = phone.read()
    assert guids(a, CHICAGO, start="2024-03-01", end="2024-03-01") == ["LAST", "FIRST"]
    assert guids(a, start="2024-03-01", end="2024-03-01") == ["FIRST", "BEFORE"]
    assert plan(a, make_fixture.options(["json"], start="2024-03-01"))["undated_left_out"] == 1


def test_times_name_their_zone():
    ts = int(utc(2024, 11, 3, 6, 5, 9) * 1000)
    assert (CHICAGO.day(ts), CHICAGO.time(ts), CHICAGO.stamp(ts)) == ("Sunday, November 3, 2024", "1:05 AM", "2024-11-03 1:05:09 AM UTC-05:00")
    assert Clock("America/Chicago", 24).stamp(ts + 3_600_000) == "2024-11-03 01:05:09 UTC-06:00"
    assert CHICAGO.time(int(utc(2024, 7, 1, 17) * 1000)) == "12:00 PM" and CHICAGO.time(int(utc(2024, 7, 1, 5) * 1000)) == "12:00 AM"
    assert CHICAGO.day(None) == "Undated" and CHICAGO.day(10**18) == "Date out of range"


# ---- the filter ---------------------------------------------------------------------------------


def _mixed(phone):
    phone.add(phone.one, "Q", "where shall we meet", handle=phone.alex, service="SMS", destination_caller_id="+13125550100")
    phone.add(phone.one, "ANSWER", "the secret place", thread_originator_guid="Q", thread_originator_part="0:0:3", destination_caller_id="+13125550199")
    phone.add(phone.one, "THANKS", "ok", handle=phone.alex, thread_originator_guid="ANSWER", thread_originator_part="0:0:3")
    pic = phone.add(phone.group, "PIC", "look", handle=phone.sam, subject="Sunset")
    phone.attach(pic, "IMG_1.jpg")
    doc = phone.add(phone.group, "DOC", "plan", handle=phone.alex)
    phone.attach(doc, "plan.pdf", b"%PDF", "application/pdf")
    both = phone.add(phone.one, "BOTH", "in two places")
    phone.con.execute("INSERT INTO chat_message_join VALUES (?,?,0)", (phone.group, both))
    return phone.read()


def test_every_filter(phone):
    a = _mixed(phone)
    ids = {t["title"]: t["id"] for t in a.threads()}
    people = {p["name"]: p["id"] for p in a.people().values()}
    message = {g: i for i, g in a.con.execute("SELECT id, guid FROM messages")}
    everything = ["BOTH", "DOC", "PIC", "THANKS", "ANSWER", "Q"]
    assert guids(a) == everything
    assert guids(a, threads=[ids["Trip"]]) == ["BOTH", "DOC", "PIC"]
    assert guids(a, people=[people["Alex Kim"]]) == ["DOC", "THANKS", "Q"]
    assert guids(a, people=["me", people["Sam Reyes"]]) == ["BOTH", "PIC", "ANSWER"]
    assert guids(a, attachments=["any"]) == ["DOC", "PIC"] and guids(a, attachments=["photo"]) == ["PIC"]
    assert guids(a, services=["sms"]) == ["Q"]
    assert guids(a, lines=["(312) 555-0100"]) == ["Q"]
    assert guids(a, messages=[message["Q"], message["PIC"]]) == ["PIC", "Q"]
    assert guids(a, search="secret OR sunset") == ["PIC", "ANSWER"]
    assert guids(a, search="secret OR sunset", search_in=["text"]) == ["ANSWER"]
    assert guids(a, search="plan", threads=[ids["Trip"]], people=[people["Alex Kim"]], attachments=["document"]) == ["DOC"]
    assert guids(a, search="plan", people=["me"]) == []
    for bad in ({"threads": [99]}, {"people": [99]}, {"messages": [10**9]}, {"services": ["RCS"]}, {"lines": ["+15550000000"]}):
        with pytest.raises(SelectionError):
            a.find(Selection(**bad), UTC)


def test_every_format_names_the_filter_and_counts_what_it_leaves_out(phone, tmp_path):
    a = _mixed(phone)
    one = next(t["id"] for t in a.threads() if not t["is_group"])
    options = ExportOptions(formats=["html", "pdf", "json", "csv"], time_zone="America/Chicago", clock=24,
                            selection=Selection(people=[next(p for p, x in a.people().items() if x["name"] == "Alex Kim")]))
    expected = plan(a, options)
    result = export(a, tmp_path / "out", options)
    root = result.root
    assert not result.problems and (expected["messages"], expected["left_out"]) == (result.messages, result.left_out) == (3, 3)
    report = (root / "Export report.txt").read_text(encoding="utf-8")
    excerpt = "This is an excerpt: 2 of the 4 messages in this conversation. The filter left out 2."
    assert "Sent by: Alex Kim (+13125550111)" in report and "The filter left out 3 of the 6 in the archive" in report
    data = json.loads((root / "Data/json/Alex Kim.json").read_text(encoding="utf-8"))
    assert [m["guid"] for m in data["messages"]] == ["Q", "THANKS"] and data["thread"]["message_count"] == 2
    assert data["thread"]["excerpt"] == excerpt and data["export"]["filter"] == expected["filter"]
    assert data["export"]["time_zone"] == "America/Chicago" and data["messages"][0]["time_local"][-6:] in ("-06:00", "-05:00")
    index, threads = _viewer(root)
    assert index["leftOut"] == 3 and index["zone"] == "America/Chicago" and index["filter"] == expected["filter"]
    assert next(t for t in index["threads"] if t["id"] == one)["excerpt"] == excerpt
    with open(root / "Data/about.csv", newline="", encoding="utf-8-sig") as fh:
        about = list(csv.reader(fh))
    assert ["messages_left_out", "3"] in about and ["filter", expected["filter"][0]] in about and ["time_zone", "America/Chicago"] in about
    # The reply isn't quoted, it isn't called missing, and its words are nowhere in the export.
    note = "Replying to a message that the filter left out of this export"
    thanks = data["messages"][1]
    assert thanks["reply_to"] is None and thanks["reply_to_guid"] == "ANSWER" and thanks["notes"] == [note]
    assert any(note in m.get("nt", []) for m in threads["Alex Kim"])
    for path in root.rglob("*"):
        if path.is_file():
            assert b"secret place" not in path.read_bytes(), path
    text = " ".join(_pdf_text(root / "PDF/Alex Kim.pdf").split())
    for words in (excerpt, note, "Sent by: Alex Kim", "time zone America/Chicago", "(excerpt)"):
        assert words in text, words


def test_an_attachment_left_out_by_the_filter_isnt_copied(phone, tmp_path):
    a = _mixed(phone)
    root = export(a, tmp_path / "out", make_fixture.options(["json"], attachments=["photo"])).root
    assert [p.name.partition("-")[2] for p in (root / "Attachments").rglob("*") if p.is_file()] == ["IMG_1.jpg"]


def test_without_a_filter_nothing_is_called_an_excerpt(phone, tmp_path):
    root = export(_mixed(phone), tmp_path / "out", make_fixture.options(["json"])).root
    report = (root / "Export report.txt").read_text(encoding="utf-8")
    assert "None: every message in the archive is included." in report and "excerpt" not in report


def test_nothing_found_writes_nothing(phone, tmp_path):
    a = _mixed(phone)
    with pytest.raises(NothingSelected):
        export(a, tmp_path / "out", make_fixture.options(["json"], search="zebra"))
    assert not (tmp_path / "out").exists()


def test_a_closed_selection_never_shows_everything(phone):
    view = _mixed(phone).select(Selection(search="secret"), UTC)
    view.close()
    with pytest.raises(sqlite3.OperationalError):
        list(view.iter_thread(1))
    view.close()


def test_selected_figures_match_the_stored_ones(archive):  # noqa: F811
    """Counting a selection that holds everything gives what importing stored."""
    ids = [r[0] for r in archive.con.execute("SELECT id FROM messages")]
    view = archive.select(Selection(messages=ids), UTC)
    whole = [{**t, "left_out": 0} for t in archive.threads()]
    assert view.threads() == whole
    view.close()


@pytest.mark.parametrize("mime, uti, name, kind", [
    ("image/heic", None, "a.HEIC", "photo"), (None, None, "a.HEIC", "photo"), ("video/quicktime", None, "a.MOV", "video"),
    (None, "com.apple.coreaudio-format", "Audio Message.caf", "audio"), ("text/vcard", None, "Sam.vcf", "contact"),
    ("text/x-vlocation", None, "CL.loc.vcf", "location"), ("application/pdf", None, "x", "document"), (None, None, None, "other")])
def test_types_of_attachments(mime, uti, name, kind):
    assert attachment_type(mime, uti, name) == kind
    assert attachment_type(mime, uti, name, 1) == "sticker"


# ---- search -------------------------------------------------------------------------------------


@pytest.fixture()
def words(phone):
    for i, (guid, text) in enumerate({
        "DINNER": "Dinner on Friday at eight?", "LUNCH": "lunch friday, dinner never", "APART": "dinner was good, see you all again on friday",
        "ZH": "我们明天去北京大学吃饭", "JA": "明日は東京タワーに行きます", "TH": "พรุ่งนี้ไปกินข้าวกันไหม", "KO": "대학교에서 만나자",
        "CAFE": "Café tomorrow 🔥", "NUMBER": "call 555-0199 at 10:30", "OPERATOR": "this OR that",
    }.items()):
        phone.add(phone.one, guid, text, handle=phone.alex if i % 2 else None)
    phone.add(phone.one, "SUBJECT", "see above", handle=phone.alex, subject="Dinner plans")
    phone.add(phone.one, "EDITED", "at nine", handle=phone.alex, date_edited=make_fixture.ns(phone.clock + 99), info={"ec": {"0": [
        {"d": make_fixture.ns(phone.clock), "t": make_fixture.attributed_body("at midnight")},
        {"d": make_fixture.ns(phone.clock + 99), "t": make_fixture.attributed_body("at nine")}]}})
    phone.attach(phone.add(phone.one, "FILE", "here", handle=phone.alex), "invoice march.pdf", b"%PDF", "application/pdf")
    return phone.read()


@pytest.mark.parametrize("text, found", [
    ("dinner friday", "APART LUNCH DINNER"), ('"dinner on friday"', "DINNER"), ("lunch OR eight", "LUNCH DINNER"),
    ("friday NOT lunch", "APART DINNER"), ("(lunch OR eight) AND never", "LUNCH"), ("dinner NEAR/1 friday", "LUNCH DINNER"),
    ("dinner NEAR/8 friday", "APART LUNCH DINNER"), ("din", ""), ("din*", "SUBJECT APART LUNCH DINNER"), ("^dinner", "SUBJECT APART DINNER"),
    ('"see above"', "SUBJECT"), ("北京", "ZH"), ("大学", "ZH"), ("京北", ""), ("東京タワー", "JA"), ("タワ", "JA"), ("กินข้าว", "TH"),
    ("กันข้าว", ""), ("학교", "KO"), ("cafe", "CAFE"), ("CAFÉ", "CAFE"), ("🔥", "CAFE"), ("10:30", "NUMBER"), ('"555-0199"', "NUMBER"),
    ('"or"', "OPERATOR"), ("midnight", "EDITED"), ("invoice", "FILE"), ('"march plans"', ""),
])
def test_search(words, text, found):
    assert guids(words, search=text) == found.split()


def test_results_say_where_the_words_were(words):
    def hit(text):
        return words.find(Selection(search=text), UTC)["hits"][0]

    assert hit("midnight")["found_in"] == ["earlier"] and hit("invoice")["found_in"] == ["files"]
    assert hit("北京")["snippet"] == "我们明天去\u0002北京\u0003大学吃饭"
    assert hit('"dinner on"')["snippet"] == "\u0002Dinner on\u0003 Friday at eight?"


def test_only_wordings_that_were_replaced_are_earlier_ones(phone):
    ns, body = make_fixture.ns, make_fixture.attributed_body

    def versions(*texts):
        return [{"d": ns(phone.clock + n), "t": body(t)} for n, t in enumerate(texts)]

    two = make_fixture.attributed_parts([(0, "meet at nine ", None), (1, "bring cake", None)])
    phone.add(phone.one, "PARTS", None, handle=phone.alex, attributedBody=two, date_edited=ns(phone.clock + 99),
              info={"ec": {"0": versions("meet at midnight", "meet at nine")}})
    phone.add(phone.one, "BACK", "yes", handle=phone.alex, date_edited=ns(phone.clock + 99), info={"ec": {"0": versions("yes", "never", "yes")}})
    a = phone.read()
    assert guids(a, search="nine") == ["PARTS"] and guids(a, search="nine", search_in=["earlier"]) == []
    assert guids(a, search="midnight", search_in=["earlier"]) == ["PARTS"]
    assert a.find(Selection(search="nine"), UTC)["hits"][0]["found_in"] == ["text"]
    # It said so before it said something else, and that is an earlier wording in every export.
    assert guids(a, search="yes", search_in=["earlier"]) == ["BACK"]
    assert a.find(Selection(search="yes"), UTC)["hits"][0]["found_in"] == ["text", "earlier"]


def test_a_query_reads_back_as_itself():
    for text in ("a b", "a OR b c", "a NOT (b OR c)", 'NEAR(a "b c"*, 3) ^d*', '"smart “quotes"', "a NEAR b NEAR c", '"AND" x'):
        tree = query.parse(text, typing=True)
        assert query.parse(str(tree)).fts() == tree.fts(), text


@pytest.mark.parametrize("text", ["NOT a", "a OR", "OR a", '"open', "w*rd", "*", "?!", ":)", "(a", "()", "a NEAR", "NEAR(a, 5)", "a NEAR/2 b NEAR/3 c",
                                  "NEAR(a", "a NOT -", "^", "a NEAR/99999 b", "(" * 50 + "a", "a " * 500, "x" * 5000])
def test_a_search_that_makes_no_sense_is_explained(text):
    with pytest.raises(query.QueryError) as e:
        query.parse(text)
    assert e.value.message


def test_typing_finds_the_unfinished_word(words):
    from unbubble import rpc

    async def run():
        async def send(_):
            pass

        r = rpc.Rpc(send, "direct")
        try:
            return await r.m_archive_find(words.id, {"search": "lunch frid"}, "UTC", typing=True)
        finally:
            r.close()

    page = asyncio.run(run())
    assert page["total"] == 1 and page["selection"] == {"search": "lunch AND frid*", "search_in": ["text", "subject", "event", "earlier", "files"]}


def test_the_same_time_on_many_messages_doesnt_break_paging(phone):
    for i in range(20):
        phone.add(phone.one, f"M{i}", "same", handle=phone.alex, at=utc(2024, 1, 1) if i < 15 else None, **({"date": 0} if i > 17 else {}))
    a = phone.read()
    assert sorted(guids(a, search="same")) == sorted(f"M{i}" for i in range(20))
    first = a.find(Selection(), UTC, sort="oldest", limit=7)
    second = a.find(Selection(), UTC, sort="oldest", limit=7, after=tuple(first["next"]))
    assert not {h["id"] for h in first["hits"]} & {h["id"] for h in second["hits"]} and first["total"] == second["total"] == 20


def test_an_older_archive_is_indexed_without_touching_it(data_dir):  # noqa: F811
    from unbubble.archive import Archive

    d = data_dir / "archives" / "20260101-000000-abcdef"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps({"id": d.name, "source": "iphone", "label": "Old", "created": 1, "status": "ready"}))
    con = sqlite3.connect(d / "archive.db")
    con.executescript(V1_SCHEMA)
    con.execute("INSERT INTO people VALUES (1, 'k', 'Ana', '[\"+15550001\"]', 1)")
    con.execute("INSERT INTO threads VALUES (1, 'p:k', 'Ana', 0, '[\"SMS\"]', '[1]', 2, 0, 1000, 3000, 'x', 1)")
    con.executemany("INSERT INTO messages VALUES (?,1,?,?,?,?,?,?,'SMS','message',NULL,NULL,NULL,NULL,NULL,0,0,NULL,NULL,0)", [
        (1, "A", 1000, 0, 1, "我们去北京大学", None), (2, "B", 3000, 1, None, "ok", "Weekend")])
    con.execute("INSERT INTO messages_fts(messages_fts) VALUES('rebuild')")
    con.commit()
    con.close()
    before = hashlib.sha256((d / "archive.db").read_bytes()).hexdigest()

    a = Archive(d.name)
    assert guids(a, search="大学") == ["A"] and guids(a, search="weekend") == ["B"] and guids(a, people=["me"]) == ["B"]
    assert a.search("week")[0]["id"] == 2
    assert [(n["address"], n["received"], n["sent"]) for n in a.numbers()] == [("+15550001", 1, 1)]
    with pytest.raises(SelectionError):
        a.find(Selection(lines=["+1555"]), UTC)
    a.close()
    assert hashlib.sha256((d / "archive.db").read_bytes()).hexdigest() == before
    made = next(d.glob("search-*.db"))
    stamp = made.stat().st_mtime_ns
    again = Archive(d.name)
    assert again.search("大学") and made.stat().st_mtime_ns == stamp  # kept, not made again
    again.close()


def test_correcting_a_recording_updates_the_search(data_dir):  # noqa: F811
    from unbubble.archive import Archive
    from unbubble.recording import _write_db

    d = Archive.create("screen_recording", "Sam (screen recording)")
    data = {"title": "Sam", "is_group": False, "recorded_at": "2026-01-02T03:04",
            "messages": [{"text": "helo", "from_me": False, "sender": "Sam", "header": None}]}
    Archive.finalize(d, **_write_db(d, data))
    a = Archive(d.name)
    assert a.search("helo")
    a.close()
    (d / "archive.db").unlink()
    data["messages"][0]["text"] = "hello"
    Archive.finalize(d, **_write_db(d, data))
    a = Archive(d.name)
    assert a.search("hello") and not a.search("helo ")[1:] and guids(a, search="helo") == []
    assert len(list(d.glob("search-*"))) == 1
    a.close()


# ---- the conversation list ----------------------------------------------------------------------


def test_sorting_and_filtering_conversations(archive):  # noqa: F811
    def titles(*a, **kw):
        return [t["title"] for t in archive.threads(*a, **kw)]

    assert titles(sort="name")[0] == "+44 7700 900123" and titles(sort="name")[1:3] == ["Maya Okafor", "Priya Nair"]
    counts = [t["message_count"] for t in archive.threads(sort="messages")]
    assert counts == sorted(counts, reverse=True)
    assert titles(kind="group") == ["Tahoe 2024 🏔️"] and len(titles(kind="one_to_one")) == 3
    assert "Tahoe 2024 🏔️" in titles("sam reyes")  # who has left
    assert titles("7700 900") == ["+44 7700 900123"]
    with pytest.raises(ValueError):
        archive.threads(sort="size")


def test_selected_conversations_are_sorted_by_the_figures_that_are_shown(phone):
    for i in range(5):
        phone.add(phone.one, f"MANY-{i}", "other", handle=phone.alex, at=utc(2024, 1, 1, 12, i))
    phone.attach(phone.add(phone.one, "PHOTO", "other", handle=phone.alex, at=utc(2024, 1, 2)), "a.jpg")
    phone.add(phone.one, "ONE", "word", handle=phone.alex, at=utc(2024, 3, 1))
    phone.add(phone.one, "LAST", "other", handle=phone.alex, at=utc(2024, 9, 1))
    phone.add(phone.group, "TWO-A", "word", handle=phone.sam, at=utc(2024, 2, 1))
    phone.add(phone.group, "TWO-B", "word", handle=phone.sam, at=utc(2024, 4, 1))
    view = phone.read().select(Selection(search="word"), UTC)
    try:
        def shown(**kw):
            return [(t["title"], t["message_count"]) for t in view.threads(**kw)]

        alex, trip = ("Alex Kim", 1), ("Trip", 2)
        assert shown(sort="messages") == shown() == [trip, alex] and shown(sort="oldest") == [trip, alex] and shown(sort="name") == [alex, trip]
        assert shown(with_attachments=True) == []  # its photo isn't selected
    finally:
        view.close()


def test_counts_add_up(phone):
    _ = [phone.add(phone.group, f"S{i}", "x", handle=phone.sam) for i in range(3)]
    phone.add(phone.group, "A", "x", handle=phone.alex)
    phone.add(phone.group, "ME", "x")
    phone.add(phone.group, "FAILED", "x", error=22, is_sent=0)
    phone.add(phone.group, "LEFT", None, handle=phone.sam, item_type=3, group_action_type=0)
    phone.add(phone.one, "TO-ALEX", "x")
    a = phone.read()
    trip = next(t["id"] for t in a.threads() if t["is_group"])
    c = a.counts(trip)
    assert {p["name"]: p["messages"] for p in c["people"]} == {"Sam Reyes": 3, "Alex Kim": 1}
    assert (c["you"], c["not_sent"], c["updates"], c["total"]) == (1, 1, 1, 7)
    for c in (a.counts(trip), a.counts()):
        assert c["total"] == c["you"] + c["not_sent"] + c["updates"] + c["unknown_sender"] + sum(p["messages"] for p in c["people"])
    numbers = {n["address"]: (n["name"], n["received"], n["sent"]) for n in a.numbers()}
    assert numbers == {"+13125550111": ("Alex Kim", 1, 1), "+13125550122": ("Sam Reyes", 3, 0)}


# ---- the command line ---------------------------------------------------------------------------


@pytest.fixture()
def run(capsys):
    from unbubble.__main__ import main

    def go(*args):
        with pytest.raises(SystemExit) as e:
            main([str(a) for a in args])
        out = capsys.readouterr()
        return e.value.code or 0, out.out, out.err

    return go


def test_command_line_export(phone, tmp_path, run):
    a = _mixed(phone)
    args = ("export", a.id, "--formats", "json,csv", "--person", "alex kim", "--time-zone", "UTC", "--set", "csv.delimiter=semicolon", "--json",
            "--out", tmp_path / "out")
    code, out, _ = run(*args, "--dry-run")
    planned = json.loads(out)
    assert code == 0 and planned["messages"] == 3 and planned["left_out"] == 3 and not (tmp_path / "out").exists()
    code, out, _ = run(*args)
    saved = json.loads(out)
    assert code == 0 and saved["messages"] == 3 and saved["options"] == planned["options"]
    assert (Path(saved["path"]) / "Data/messages.csv").read_text(encoding="utf-8-sig").startswith("thread_id;thread;")
    # What a dry run prints can be used again.
    (tmp_path / "o.json").write_text(json.dumps(planned["options"]))
    code, out, _ = run("export", a.id, "--options", tmp_path / "o.json", "--to", "2001-01-01", "--dry-run", "--json")
    assert code == 3 and json.loads(out)["options"]["selection"]["end"] == "2001-01-01"


def test_command_line_exit_codes(phone, tmp_path, run, monkeypatch):
    from unbubble import exporters

    a = _mixed(phone)
    assert run("export", "nope", "--json")[0] == 5
    for bad in (["--formats", "docx"], ["--from", "yesterday"], ["--set", "pdf.nope=1"], ["--set", "x"], ["--conversation", "Nobody"],
                ["--time-zone", "Mars"], ["--search", "a OR"], ["--clock", "13"], ["--options", tmp_path / "none.json"], ["--person", "555"]):
        code, out, _ = run("export", a.id, *bad, "--json")
        assert code == 2 and json.loads(out)["error"]["message"], bad
    assert run("export", a.id, "--search", "zebra", "--out", tmp_path / "out")[0] == 3

    def fail(*_):
        raise OSError("synthetic")

    monkeypatch.setattr(exporters.shutil, "copy2", fail)
    assert run("export", a.id, "--formats", "json", "--out", tmp_path / "out")[0] == 4


@pytest.mark.parametrize("saved, more, where", [
    ({"formats": [{}]}, [], "formats"), ({"formats": [["pdf"]]}, [], "formats"), ({"formats": None}, [], "formats"),
    ({"formats": ["pdf"], "settings": {"pdf": None}}, ["--set", "pdf.margin=1"], "settings.pdf"),
    ({"formats": ["pdf"], "settings": {"pdf": [1]}}, [], "settings.pdf"),
    ({"formats": ["pdf"], "settings": None}, ["--set", "pdf.margin=1"], "settings"),
    ({"formats": ["json", "evidence"], "settings": {"evidence": "x"}}, [], "settings.evidence")])
def test_an_options_file_that_makes_no_sense_is_a_mistake_in_the_options(phone, tmp_path, run, monkeypatch, saved, more, where):
    monkeypatch.setenv("UNBUBBLE_EVIDENCE_SIGN_PASSWORD", "open-sesame")  # it is put among the settings, if there are any
    a = _mixed(phone)
    (tmp_path / "o.json").write_text(json.dumps(saved), encoding="utf-8")
    code, out, _ = run("export", a.id, "--options", tmp_path / "o.json", *more, "--dry-run", "--json")
    error = json.loads(out)["error"]
    assert code == 2 and error["code"] == "bad_options" and error["where"] == where


@pytest.mark.parametrize("damage", ["overwritten", "empty", "a folder"])
def test_an_archive_that_cant_be_opened_is_an_answer_and_no_traceback(phone, run, damage):
    a = _mixed(phone)
    a.close()
    db = a.dir / "archive.db"
    db.unlink()
    db.mkdir() if damage == "a folder" else db.write_bytes(b"not a database " * 1000 if damage == "overwritten" else b"")
    for command in (["search", a.id, "x"], ["conversations", a.id], ["export", a.id, "--dry-run"]):
        code, out, err = run(*command, "--json")
        assert code == 1 and json.loads(out)["error"]["code"] == ("failed" if damage == "a folder" else "archive_damaged"), command
        assert "Traceback" not in err


def test_command_line_lists(phone, run):
    a = _mixed(phone)
    code, out, _ = run("search", a.id, "secret OR sunset", "--json")
    assert code == 0 and json.loads(out)["total"] == 2
    assert run("search", a.id, "zebra")[0] == 3
    assert "[secret]" in run("search", a.id, "secret")[1]
    assert "Alex Kim" in run("conversations", a.id, "--counts")[1] and "+13125550122" in run("numbers", a.id)[1]
    help_text = run("export", "--help")[1]
    assert "pdf.page_size (letter, a4, legal)" in help_text and "NEAR/5" in help_text


# ---- the app ------------------------------------------------------------------------------------


def test_the_page_can_export_its_search_results(phone, tmp_path):
    from unbubble import rpc

    a = _mixed(phone)

    async def go():
        sent = []

        async def send(msg):
            sent.append(msg)

        r = rpc.Rpc(send, "direct")

        async def ask(method, **params):
            await r.handle({"id": len(sent) + 1000, "method": method, "params": params})
            await asyncio.sleep(0.02)
            reply = next(m for m in reversed(sent) if "id" in m)
            return reply.get("result", reply.get("error"))

        try:
            found = await ask("archive.find", archive_id=a.id, selection={"search": "secret OR sunset"}, time_zone="UTC", limit=1)
            assert found["total"] == 2 and found["next"]
            options = {"formats": ["json"], "selection": found["selection"], "time_zone": found["time_zone"]}
            assert (await ask("export.preview", archive_id=a.id, options=options))["messages"] == 2
            await ask("export.start", archive_id=a.id, options=options, destination=str(tmp_path / "out"))
            await rpc.HUB.job
            await asyncio.sleep(0.05)
            saved = next(m["data"] for m in sent if m.get("event") == "export.saved")
            assert saved["messages"] == 2 and saved["left_out"] == 4
            for code, params in (("bad_options", {"options": {"formats": ["zip"]}}), ("bad_query", {"options": {"selection": {"search": "a OR"}}}),
                                 ("nothing_selected", {"options": {"selection": {"search": "zebra"}}}),
                                 ("bad_selection", {"options": {"selection": {"threads": [99]}}}), ("bad_options", {"options": {}, "formats": ["pdf"]})):
                assert (await ask("export.start", archive_id=a.id, **params))["code"] == code, params
            assert {f["name"] for f in (await ask("export.formats"))["formats"]} >= {"pdf", "csv", "json", "html"}
            assert (await ask("archive.facets", archive_id=a.id))["lines"]
            assert (await ask("archive.counts", archive_id=a.id))["total"] == 6 and len(await ask("archive.numbers", archive_id=a.id)) == 2
        finally:
            r.close()

    asyncio.run(go())
