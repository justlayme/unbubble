"""Browsable offline archive: open "Open Messages.html" in any browser, no internet needed."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import quote

from .. import describe
from ..media import browser_image, needs_conversion
from ..windows_support import stored_file
from . import Problem
from .registry import Exporter, register

VIEWER_DIR = Path(__file__).parent / "viewer"
CHUNK = 1500

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'self' file:; style-src 'self' file: https://fonts.googleapis.com; font-src https://fonts.gstatic.com; img-src 'self' file:; media-src 'self' file:; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>Messages</title>
<link rel="stylesheet" href="viewer/viewer.css">
</head>
<body>
<div class="shell">
  <aside class="side" aria-label="Conversations">
    <header>
      <h1></h1>
      <p class="source"></p>
      <details class="filtered recorded" hidden><summary>Read from a screen recording</summary><ul></ul></details>
      <details class="filtered left-out" hidden><summary></summary><ul></ul></details>
      <input class="filter" type="search" placeholder="Find a conversation" aria-label="Find a conversation">
    </header>
    <ul class="threads"></ul>
  </aside>
  <main class="convo">
    <div class="convo-head">
      <div>
        <button class="back" type="button">All conversations</button>
        <h2>Choose a conversation</h2>
        <p class="facts"></p>
        <p class="excerpt" hidden></p>
      </div>
      <input class="find" type="search" placeholder="Search this conversation" aria-label="Search this conversation">
    </div>
    <div class="stream" tabindex="0"></div>
  </main>
</div>
<script src="viewer/index.js"></script>
<script src="viewer/viewer.js"></script>
</body>
</html>
"""


def _url(path: Optional[str]) -> Optional[str]:
    """A path as a relative URL: "#", "?" and "%" in a file or conversation name are part of the name."""
    return quote(path, safe="/", errors="replace") if path else None


def _compact(m: dict, ctx, previews: dict, address: Callable[[dict], Optional[str]] = lambda m: None) -> dict:
    out: dict = {"n": m["id"], "t": m["ts"], "s": m["sender_label"], "i": m["sender_id"], "k": m["kind"]}
    if m["from_me"]:
        out["me"] = 1
    for src, dst in (("text", "x"), ("subject", "sub"), ("system_text", "y"), ("effect", "fx"), ("app", "app"),
                     ("service", "svc"), ("read_ts", "rd"), ("delivered_ts", "dl"), ("notes", "nt"), ("edits", "ed")):
        if m.get(src):
            out[dst] = m[src]
    if m["edited"] and m["edited_ts"]:
        out["et"] = m["edited_ts"]
    if (unsent := describe.unsent_ts(m)) is not None:
        out["ut"] = unsent
    if shown := address(m):
        out["ad"] = shown
    if m["reply_to"]:
        out["r"] = {"n": m["reply_to"]["id"], "s": m["reply_to"]["sender_label"], "x": (m["reply_to"]["text"] or "")[:140]}
    if m["attachments"]:
        out["a"] = []
        for a in m["attachments"]:
            state = ctx.attachment_state(a)
            label = ctx.attachment_label(a) if state != "copied" else None
            file = ctx.copied.get(a["id"])
            if a["id"] in ctx.made_inert:
                # Named, not linked: see "attachments a browser would run".
                label, file = f"{a['name'] or 'Attachment'} (web content, saved as text: {file})", None
            entry = {"n": a["name"], "m": a["mime"], "f": _url(file), "p": _url(previews.get(a["id"])), "st": state, "lb": label}
            out["a"].append({k: v for k, v in entry.items() if v})
    if m["reactions"]:
        out["re"] = [{"e": r["emoji"], "k": r["kind"], "s": r["sender_label"], "t": r["ts"]} for r in m["reactions"]]
    return out


def write_html(ctx, settings, progress) -> None:
    viewer = ctx.root / "viewer"
    (viewer / "t").mkdir(parents=True, exist_ok=True)
    shutil.copy2(VIEWER_DIR / "viewer.css", viewer / "viewer.css")
    shutil.copy2(VIEWER_DIR / "viewer.js", viewer / "viewer.js")

    # Browser-safe previews for formats Chrome/Edge/Firefox can't show (HEIC).
    previews: dict[int, str] = {}
    unreadable: set[int] = set()
    if ctx.copied:
        media_dir = viewer / "media"
        rows = ctx.archive.con.execute("SELECT id, mime, src_path FROM attachments WHERE missing = 0").fetchall()
        for row in rows:
            if row["id"] not in ctx.copied or not row["src_path"]:
                continue
            src = stored_file(row["src_path"])
            if src is not None and needs_conversion(src, row["mime"]):
                converted = browser_image(src, row["mime"], media_dir, max_edge=2048)
                if converted:
                    previews[row["id"]] = converted[0].relative_to(ctx.root).as_posix()
                else:
                    unreadable.add(row["id"])

    manifest = ctx.archive.manifest
    index = {
        "label": manifest.get("device_name") or manifest.get("label") or "Messages",
        "subtitle": f"Exported {ctx.clock.day(ctx.exported_at).partition(', ')[2]}. {describe.time_zone('')}",
        "zone": ctx.clock.zone_name,
        "h24": ctx.clock.hours == 24,
        "filter": [x.strip() for x in ctx.filter_lines()],
        "about": ctx.source_lines(),
        "partUnsent": describe.PART_UNSENT,
        "leftOut": ctx.archive.totals["left_out"],
        "threads": [],
        "failed": [],
    }

    for i, t in enumerate(ctx.threads):
        progress(i / max(len(ctx.threads), 1), f"Building browsable archive · {t['title']}")
        n = 0
        no_picture: set[int] = set()

        def undo(t: dict = t) -> None:
            for left in (viewer / "t").glob(f"{t['id']}-*.js"):
                left.unlink(missing_ok=True)
            index["failed"].append(t["title"])

        with ctx.conversation(t, "html", undo):
            address = ctx.address_shower(t)
            batch: list[dict] = []
            for m in ctx.archive.iter_thread(t["id"]):
                no_picture.update(a["id"] for a in m["attachments"] if a["id"] in unreadable)
                batch.append(_compact(m, ctx, previews, address))
                if len(batch) >= CHUNK:
                    _write_chunk(viewer, t["id"], n, batch)
                    n += 1
                    batch = []
            if batch or n == 0:
                _write_chunk(viewer, t["id"], n, batch)
                n += 1
            index["threads"].append({
                "id": t["id"], "title": t["title"], "group": t["is_group"], "count": t["message_count"],
                "first": t["first_ts"], "last": t["last_ts"], "preview": (t["last_preview"] or "")[:120], "chunks": n,
                "excerpt": ctx.excerpt(t),
                "addresses": ", ".join(a for p in t["participants"] for a in p["addresses"])[:200],
            })
            if some := len(no_picture):
                ctx.limits.append(Problem("conversation", t["title"], f"{describe.counted(some, 'photo')} couldn't be made ready for browsers that don't "
                                          "know the format, so such a browser shows no picture. The link opens the saved file.", "html"))

    (viewer / "index.js").write_text("window.GM_INDEX = " + json.dumps(index, ensure_ascii=False) + ";\n", encoding="utf-8")
    (ctx.root / "Open Messages.html").write_text(PAGE, encoding="utf-8")


def _write_chunk(viewer: Path, tid: int, n: int, batch: list[dict]) -> None:
    payload = json.dumps(batch, ensure_ascii=False, separators=(",", ":"))
    # Guard against "</script>" style sequences and U+2028/2029 inside a script file.
    payload = payload.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    (viewer / "t" / f"{tid}-{n}.js").write_text(f"GM_chunk({tid},{n},{payload});\n", encoding="utf-8")


register(Exporter("html", "Browsable archive", write_html, order=30,
                  detail="Opens in any browser, offline, and looks like your conversations."))
