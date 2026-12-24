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

    return export(archive, out, formats, **kw)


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
