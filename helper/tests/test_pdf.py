"""The PDF settings: what each layout says, how files are numbered and split, and what it costs.

What the pages say is read back with PyMuPDF when it is installed; the rest needs no PDF reader.
"""

import csv
import re
import sys
import tracemalloc
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from make_fixture import _jpeg_bytes, attributed_body, ns  # noqa: E402
from test_export_foundation import _csv, _pdf_pages, _pdf_text, data_dir  # noqa: E402, F401
from test_export_truth import _images, alex, phone  # noqa: E402, F401

COURT = {"preset": "court"}


def make(phone, out, formats=("pdf",), selection=None, zone="America/Chicago", archive=None, **pdf):  # noqa: F811
    from unbubble.exporters import export
    from unbubble.options import ExportOptions
    from unbubble.selection import Selection

    result = export(archive or phone.read(), out, ExportOptions(formats=list(formats), settings={"pdf": pdf}, time_zone=zone,
                                                                selection=Selection(**(selection or {}))))
    result.pdfs = sorted((result.root / "PDF").rglob("*.pdf"))
    return result


def words(path) -> str:
    return re.sub(r"\s+", " ", _pdf_text(path))


def pages(path) -> list[str]:
    fitz = pytest.importorskip("pymupdf")
    with fitz.open(path) as doc:
        return [re.sub(r"\s+", " ", page.get_text()) for page in doc]


def index(result) -> list[dict]:
    with open(result.root / "PDF/Index of PDF files.csv", newline="", encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def chat(p, count, handle, start=0):
    for i in range(count):
        p.add(p.c, f"M{start + i}", f"line {start + i} of the talk", handle=handle if i % 2 else None)


# ---- settings ----------------------------------------------------------------------------------


def test_a_preset_fills_in_only_what_was_not_chosen(data_dir):  # noqa: F811
    from unbubble.exporters.pdf import Settings
    from unbubble.options import ExportOptions, describe_options

    court = Settings(preset="court", page_size="a4", colors="ink")
    assert (court.layout, court.names, court.page_size, court.colors, court.margin) == ("transcript", "address", "a4", "ink", 1.0)
    assert Settings.from_dict({"preset": "court", "receipts": False}).receipts is False
    assert Settings.from_dict(court.to_dict()) == court and Settings().layout == "bubbles"
    saved = ExportOptions(formats=["pdf"], settings={"pdf": COURT}).to_dict()
    assert ExportOptions.from_dict(saved).settings["pdf"].message_time == "exact"
    pdf = next(f for f in describe_options()["formats"] if f["name"] == "pdf")
    assert pdf["presets"]["court"]["numbers"] is True and pdf["presets"]["standard"] == {}


@pytest.mark.parametrize("bad, where", [
    ({"preset": "judge"}, "preset"), ({"margin": 9}, "margin"), ({"bates_start": 1234, "bates_digits": 3}, "bates_start"),
    ({"by_month": True, "files": "combined"}, "by_month"), ({"header": "a\nb"}, "header"), ({"exhibit": "x" * 61}, "exhibit"),
    ({"max_pages": 1}, "max_pages"), ({"photos_per_page": 3}, "photos_per_page")])
def test_settings_that_cannot_work_are_refused(bad, where):
    from unbubble.exporters.pdf import Settings
    from unbubble.settings import OptionsError

    with pytest.raises(OptionsError) as e:
        Settings.from_dict(bad)
    assert e.value.where == where


@pytest.mark.parametrize("name, size", [("letter", "612 792"), ("a4", "595.2756 841.8898"), ("legal", "612 1008")])
def test_paper(alex, tmp_path, name, size):  # noqa: F811
    chat(alex, 2, alex.h)
    pdf = make(alex, tmp_path, page_size=name).pdfs[0].read_bytes()
    assert re.sub(rb"\s+", b" ", re.search(rb"/MediaBox \[([^]]*)\]", pdf)[1]).strip().decode() == f"0 0 {size}"


# ---- what a message says -----------------------------------------------------------------------


def test_a_court_transcript_names_everything(alex, tmp_path):  # noqa: F811
    line = {"destination_caller_id": "+13125550199"}
    first = alex.add(alex.c, "ASK", "where are you", handle=alex.h)
    at = alex.clock + 60
    second = alex.add(alex.c, "EDIT", "at home now", thread_originator_guid="ASK", thread_originator_part="0:0:3",
                      info={"ec": {"0": [{"d": ns(at), "t": attributed_body("at work")}, {"d": ns(at + 30), "t": attributed_body("at home now")}]}},
                      date_edited=ns(at + 30), date_delivered=ns(at + 2), date_read=ns(at + 86400), **line)
    alex.add(alex.c, "GONE", None, handle=alex.h, date_retracted=ns(alex.clock + 100), info={"rp": [0]})
    result = make(alex, tmp_path, formats=("pdf", "csv"), **COURT)
    cover, body = pages(result.pdfs[0])
    for said in ("Alex Kim — +13125550111", "You (the phone's owner) — +13125550199", "3 messages (1 sent by you)", "1 edited, 1 unsent",
                 "America/Chicago", "Test iPhone", "March 9, 2024", "Page 1 of 2", "the same in every format"):
        assert said in cover, said
    for said in (f"{first} Alex Kim +13125550111 2024-03-09 10:01:00 AM UTC-06:00 where are you",
                 f"{second} You +13125550199 2024-03-09 10:02:00 AM UTC-06:00", f"Replying to No. {first}, Alex Kim: where are you",
                 "delivered 2024-03-09 10:02:02 AM UTC-06:00", "read 2024-03-10 11:02:00 AM UTC-05:00",
                 "Edited 2024-03-09 10:02:30 AM UTC-06:00; earlier versions: at work (2024-03-09 10:02:00 AM UTC-06:00)",
                 "[This message was unsent 2024-03-09 10:0", "Page 2 of 2"):
        assert said in body, said
    rows = _csv(result.root)
    assert [int(rows[g]["message_id"]) for g in ("ASK", "EDIT")] == [first, second]


def test_message_numbers_are_the_same_whatever_is_left_out(alex, tmp_path):  # noqa: F811
    chat(alex, 9, alex.h)
    archive = alex.read()
    ids = {m["text"]: m["id"] for m in archive.iter_thread(archive.threads()[0]["id"])}
    for n, selection in enumerate(({}, {"people": ("me",)}, {"search": '"line 4"'})):
        text = words(make(alex, tmp_path / str(n), archive=archive, selection=selection, numbers=True).pdfs[0])
        assert f"line 4 of the talk No. {ids['line 4 of the talk']} · 10:05 AM" in text
    assert "This is an excerpt" in text and "(excerpt)" in text


def test_what_is_hidden_by_choice_is_said_and_counted(alex, tmp_path):  # noqa: F811
    at = alex.clock + 60
    alex.add(alex.c, "E", "now", date_edited=ns(at + 9), date_read=ns(at + 5),
             info={"ec": {"0": [{"d": ns(at), "t": attributed_body("beforehand")}, {"d": ns(at + 9), "t": attributed_body("now")}]}})
    alex.attach(alex.add(alex.c, "P", None, handle=alex.h), "IMG_1.jpeg")
    pdf = make(alex, tmp_path, edits=False, photos="none").pdfs[0]
    text = words(pdf)
    assert "beforehand" not in text and "earlier wordings of 1 edited message are left out here by choice" in text
    assert _images(pdf) == 0 and "[Photo: IMG_1.jpeg — saved as" in text and "not shown here by choice" in text
    assert "Delivered and read times are stored for 1 message and left out here by choice" in text


@pytest.mark.parametrize("settings", [{}, COURT, {"colors": "black_and_white", "columns": 2}, {"colors": "color", "text_size": 20, "margin": 0.4},
                                      {"layout": "transcript", "columns": 2, "orientation": "landscape", "names": "address", "message_time": "exact"}])
def test_every_layout_keeps_every_word_and_stays_on_the_page(alex, tmp_path, settings):  # noqa: F811
    fitz = pytest.importorskip("pymupdf")
    alex.contacts[0] = ("1", "Maximiliana Konstantinopoulou-Featherstonehaugh von und zu Hohenlohe-Langenburg", ["(312) 555-0111"])
    said = ["👨\u200d👩\u200d👧 ok 👍🏽", "https://example.com/" + "x" * 400, " ".join(f"word{i:04}" for i in range(1500)), "我星期五晚上到，带一些水果"]
    for i, text in enumerate(said):
        alex.add(alex.c, f"S{i}", text, handle=alex.h)
    alex.attach(alex.add(alex.c, "P", "photo", handle=alex.h), "IMG_1.jpeg")
    alex.add(alex.c, "HE", "אני מגיעה ביום שישי", handle=alex.h)
    result = make(alex, tmp_path, header="Kim v. Levi", exhibit="Exhibit A", footer="Confidential", bates=True, **settings)
    assert not result.problems
    with fitz.open(result.pdfs[0]) as doc:
        for page in doc:
            box = page.rect
            for x0, y0, x1, y1, word, *_ in page.get_text("words"):
                assert x0 >= 25 and x1 <= box.width - 25 and y0 >= 12 and y1 <= box.height - 12, (page.number, word)
        text = "".join("".join(page.get_text() for page in doc).split())
    assert re.findall(r"word\d{4}", text) == said[2].split()
    assert said[0].replace(" ", "") in text and said[3] in text and text.count("x" * 20) >= 1
    assert text.count("KimvsLevi".replace("vs", "v.")) == text.count("ExhibitA") == text.count("Confidential") == _pdf_pages(result.pdfs[0])


def test_black_and_white_has_no_colour(alex, tmp_path):  # noqa: F811
    fitz = pytest.importorskip("pymupdf")
    chat(alex, 4, alex.h)
    alex.attach(alex.add(alex.c, "P", None, handle=alex.h), "IMG_1.jpeg", _jpeg_bytes((200, 40, 40)))
    result = make(alex, tmp_path, colors="black_and_white")
    with fitz.open(result.pdfs[0]) as doc:
        samples = doc[0].get_pixmap(dpi=40).samples
        assert all(max(samples[i:i + 3]) - min(samples[i:i + 3]) <= 2 for i in range(0, len(samples), 3))
        assert {round(c, 2) for d in doc[0].get_drawings() for c in (d["color"] or ())} == {0.0}
        assert not any(d["fill"] for d in doc[0].get_drawings())
    assert "shown in grey by choice" in words(result.pdfs[0])


# ---- photos ------------------------------------------------------------------------------------


def test_photos_at_the_end_have_the_number_of_their_message(alex, tmp_path):  # noqa: F811
    fitz = pytest.importorskip("pymupdf")
    row = alex.add(alex.c, "P", "two of them", handle=alex.h)
    for n in (1, 2):
        alex.attach(row, f"IMG_{n}.jpeg", _jpeg_bytes((60 * n, 90, 90)))
    pdf = make(alex, tmp_path, photos="appendix", photos_per_page=1).pdfs[0]
    with fitz.open(pdf) as doc:
        assert [bool(p.get_images()) for p in doc] == [False, True, True]
        assert [link["page"] for link in doc[0].get_links()] == [1, 2] and doc[2].get_links()[0]["page"] == 0
        assert f"No. {row}, photo 2 of 2 · IMG_2.jpeg" in " ".join(doc[2].get_text().split())
        assert [t[1] for t in doc.get_toc()] == ["March 2024 (1)", "Photos (2)"]
    assert "[Photo at the end of this file: IMG_1.jpeg — saved as" in words(pdf)


# ---- numbers of pages, and files ---------------------------------------------------------------


def test_bates_numbers_run_through_all_files(phone, tmp_path):  # noqa: F811
    for n, name in enumerate(("Ana", "Ben")):
        h = phone.handle(f"+1312555011{n}")
        phone.contacts.append((str(n), name, [f"+1312555011{n}"]))
        phone.c = phone.chat([h])
        chat(phone, 60, h, start=100 * n)
    result = make(phone, tmp_path, bates=True, bates_prefix="AB ", bates_start=99, bates_digits=5, first_page=7)
    rows, total = index(result), 0
    for row in rows:
        first = 99 + total
        texts = pages(result.root / "PDF" / row["file"])
        total += len(texts)
        assert (row["first_bates"], row["last_bates"], int(row["pages_in_file"])) == (f"AB {first:05}", f"AB {98 + total:05}", len(texts))
        for i, text in enumerate(texts):
            assert f"AB {first + i:05}" in text and f"Page {7 + i} of {6 + len(texts)}" in text
        assert f"Bates AB {first:05} to AB {98 + total:05}" in texts[0]
    assert len(rows) == 2 and total >= 4


def test_a_failed_conversation_leaves_no_gap_in_the_numbers(phone, tmp_path, monkeypatch):  # noqa: F811
    from unbubble.archive import Archive

    for n, name in enumerate(("Ana", "Ben", "Cy")):
        h = phone.handle(f"+1312555011{n}")
        phone.contacts.append((str(n), name, [f"+1312555011{n}"]))
        phone.c = phone.chat([h])
        chat(phone, 90, h, start=100 * n)
    archive = phone.read()
    order = [t["title"] for t in archive.threads()]
    bad, reads, real = archive.threads()[1]["id"], [], Archive.iter_thread

    def broken(self, thread_id, chunk=2000):
        reads.append(thread_id)
        for i, m in enumerate(real(self, thread_id, chunk)):
            if thread_id == bad and reads.count(bad) == 2 and i == 70:  # the pages are half written by then
                raise ValueError("synthetic failure")
            yield m

    monkeypatch.setattr(Archive, "iter_thread", broken)
    result = make(phone, tmp_path / "a", archive=archive, bates=True, max_pages=5)
    rows = index(result)
    assert list(dict.fromkeys(r["conversation"] for r in rows)) == [order[0], order[2]] and [p.what for p in result.problems] == [order[1]]
    assert all(int(b["first_bates"]) == int(a["last_bates"]) + 1 for a, b in zip(rows, rows[1:]))
    assert not list((result.root / "PDF").rglob("*.part"))

    reads.clear()
    result = make(phone, tmp_path / "b", archive=archive, files="combined")
    assert [(p.what, p.format) for p in result.problems] == [(order[1], "pdf")]
    texts = pages(result.pdfs[0])
    broken_off = next(i for i, x in enumerate(texts) if "The rest of this conversation couldn't be written" in x)
    assert order[2] in texts[broken_off + 1] and "90 messages" in texts[broken_off + 1]


def test_one_pdf_for_all_lists_the_conversations(phone, tmp_path):  # noqa: F811
    fitz = pytest.importorskip("pymupdf")
    for n, name in enumerate(("Ana", "Ben", "Cy")):
        h = phone.handle(f"+1312555011{n}")
        phone.contacts.append((str(n), name, [f"+1312555011{n}"]))
        phone.c = phone.chat([h])
        chat(phone, 50, h, start=100 * n)
    result = make(phone, tmp_path, files="combined", front="page")
    assert [p.name for p in result.pdfs] == ["All conversations.pdf"] and not result.problems
    with fitz.open(result.pdfs[0]) as doc:
        tops = {title: page for level, title, page in doc.get_toc() if level == 1}
        front = doc[0].get_text()
        links = [link["page"] + 1 for link in doc[0].get_links()]
        for name, page in tops.items():
            assert doc[page - 1].get_text().lstrip().startswith(name)
            assert re.search(rf"{page}\s+{name}\s+50 messages|{name}\s+50 messages\s+{page}\b", re.sub(r"\s+", " ", front)), front
    split = make(phone, tmp_path / "split", files="combined", max_pages=5, numbers=True)
    rows = index(split)
    assert [r["conversation"] for r in rows if r["messages"] != "0"] and sum(int(r["messages"]) for r in rows) == 150
    for r in rows:
        assert r["conversation"] in pages(split.root / "PDF" / r["file"])[int(r["starts_on_page"]) - 1]
    assert links == list(tops.values()) and len(tops) == 3


def test_a_file_for_each_month(alex, tmp_path):  # noqa: F811
    # The last is March 31, 23:00 in Chicago.
    for month, at in (("2024-01", 1_705_000_000), ("2024-03", 1_710_000_000), ("2024-04", 1_711_947_600 - 3600)):
        for i in range(3):
            alex.add(alex.c, f"{month}-{i}", f"in {month}", handle=alex.h, at=at + i)
    alex.add(alex.c, "APRIL", "the first of April", at=1_711_947_600)
    result = make(alex, tmp_path, by_month=True)
    assert [p.relative_to(result.root).as_posix() for p in result.pdfs] == [f"PDF/Alex Kim/Alex Kim, 2024-0{m}.pdf" for m in (1, 3, 4)]
    assert [r["messages"] for r in index(result)] == ["3", "6", "1"] and not result.problems
    texts = [words(p) for p in result.pdfs]
    assert "the first of April" in texts[2] and "in 2024-04" in texts[1] and "File 2 · " in texts[1] and "File 3, the last one" in texts[2]


def test_files_stay_under_the_page_limit(alex, tmp_path):  # noqa: F811
    chat(alex, 260, alex.h)
    alex.add(alex.c, "LONG", " ".join(f"word{i:04}" for i in range(4000)), handle=alex.h)
    for i in range(3):
        alex.attach(alex.add(alex.c, f"P{i}", f"photo {i}", handle=alex.h), f"IMG_{i}.jpeg", _jpeg_bytes((60 * i, 90, 90)))
    archive = alex.read()
    ids = [m["id"] for m in archive.iter_thread(archive.threads()[0]["id"])]
    result = make(alex, tmp_path, archive=archive, max_pages=5, photos="appendix", photos_per_page=1, layout="transcript", front="page")
    assert not result.problems and not result.limits
    counts = [_pdf_pages(p) for p in result.pdfs]
    assert len(counts) > 3 and max(counts) == 5
    rows = index(result)
    assert sum(int(r["messages"]) for r in rows) == len(ids) and [int(r["pages_in_file"]) for r in rows] == counts
    text = " ".join(words(p) for p in result.pdfs)
    assert re.findall(r"word\d{4}", text) == [f"word{i:04}" for i in range(4000)]
    assert [int(x) for x in re.findall(r"line (\d+) of", text)] == list(range(260))


def test_files_stay_under_the_size_limit(alex, tmp_path):  # noqa: F811
    from io import BytesIO
    from random import Random

    from PIL import Image

    rnd = Random(1)
    for i in range(12):  # noise can't be made small: about 400 KB each
        buf = BytesIO()
        Image.frombytes("RGB", (700, 700), rnd.randbytes(700 * 700 * 3)).save(buf, "JPEG", quality=80)
        alex.attach(alex.add(alex.c, f"P{i}", f"photo {i}", handle=alex.h), f"IMG_{i}.jpeg", buf.getvalue())
    archive = alex.read()
    for n, photos in enumerate(("inline", "appendix")):
        result = make(alex, tmp_path / str(n), archive=archive, max_mb=1.5, photos=photos)
        sizes = [p.stat().st_size for p in result.pdfs]
        assert len(sizes) > 2 and max(sizes) <= 1_500_000 and not result.limits
        assert sum(_images(p) for p in result.pdfs) == 12


def test_long_conversations_need_no_more_memory(alex, tmp_path):  # noqa: F811
    """Four times the messages, and nearly the same memory: pages go to the disk when they are full."""
    def peak(archive, out):
        tracemalloc.start()
        try:
            make(None, out, archive=archive)
            return tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()

    chat(alex, 3000, alex.h)
    short = alex.read()
    make(None, tmp_path / "warm", archive=short)
    one = peak(short, tmp_path / "1")
    chat(alex, 9000, alex.h, start=3000)
    four = peak(alex.read(), tmp_path / "4")
    assert four < one * 2, (one, four)


def test_a_long_message_goes_on_in_the_next_file(alex, tmp_path):  # noqa: F811
    """Its photo is at the end of the file that has the line about it."""
    fitz = pytest.importorskip("pymupdf")
    chat(alex, 3, alex.h)
    row = alex.add(alex.c, "LONG", " ".join(f"word{i:04}" for i in range(6000)), handle=alex.h)
    alex.attach(row, "IMG_1.jpeg")
    chat(alex, 3, alex.h, start=3)
    result = make(alex, tmp_path, max_pages=5, photos="appendix", numbers=True)
    rows, first = index(result), pages(result.pdfs[1])[0]
    assert max(int(r["pages_in_file"]) for r in rows) == 5 and sum(int(r["messages"]) for r in rows) == 7
    assert f"starts with the rest of No. {row}" in first and f"No. {row}, continued" in first
    text = " ".join(words(p) for p in result.pdfs)
    assert re.findall(r"word\d{4}", text) == [f"word{i:04}" for i in range(6000)]
    for path in result.pdfs:
        with fitz.open(path) as doc:
            said = "".join(p.get_text() for p in doc)
            assert ("Photo at the end of this file" in said) == bool(sum(len(p.get_images()) for p in doc))


def test_a_message_that_needs_more_than_the_limit_is_reported(alex, tmp_path):  # noqa: F811
    row = alex.add(alex.c, "MANY", "holiday", handle=alex.h)
    for i in range(8):
        alex.attach(row, f"IMG_{i}.jpeg", _jpeg_bytes((20 * i, 90, 90)))
    result = make(alex, tmp_path, max_pages=5, photos="appendix", photos_per_page=1)
    assert ["9 pages, more than the 5 chosen" in x.reason for x in result.limits] == [True] and not result.problems
    assert "more than the 5 chosen" in (result.root / "Export report.txt").read_text("utf-8")


def test_a_long_name_never_hides_where_a_page_is_from(alex, tmp_path):  # noqa: F811
    alex.contacts[0] = ("1", "Maximiliana Konstantinopoulou-Featherstonehaugh " * 3, ["(312) 555-0111"])
    chat(alex, 2, alex.h)
    text = words(make(alex, tmp_path, margin=1.4).pdfs[0])
    assert re.search(r"… — exported from Test iPhone by Unbubble on \w+ \d+, \d{4} at [\d:]+ [AP]M Page 1 of 1", text), text
