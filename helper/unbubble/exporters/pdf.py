"""One PDF per conversation, suitable for printing, records and legal use.

Text is set by `pdf_text`, which keeps every character (see there), photos are embedded inline,
long messages continue on the next page, and every page carries the conversation, source device,
export date and page number.
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from typing import Optional
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import Flowable, Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer

from .. import describe
from ..media import browser_image, is_image
from .pdf_text import LEGEND, Fonts

INK = colors.HexColor("#16181D")
GRAPHITE = colors.HexColor("#4A505A")
HAZE = colors.HexColor("#B9BEC6")
SILVER = colors.HexColor("#F1F2F4")

LONG_TEXT = 1500  # characters; longer messages start where they fall instead of on a new page


def _styles(f: Fonts) -> dict[str, ParagraphStyle]:
    return {
        "title": ParagraphStyle("title", fontName=f.bold, fontSize=22, leading=26, textColor=INK, spaceAfter=6),
        "meta": ParagraphStyle("meta", fontName=f.regular, fontSize=9.5, leading=13, textColor=GRAPHITE),
        "theirs": ParagraphStyle("theirs", fontName=f.regular, fontSize=10.5, leading=14, textColor=INK),
        "mine": ParagraphStyle("mine", fontName=f.regular, fontSize=10.5, leading=14, textColor=colors.white),
        "who": ParagraphStyle("who", fontName=f.bold, fontSize=8.5, leading=11, textColor=GRAPHITE),
        "time_l": ParagraphStyle("time_l", fontName=f.regular, fontSize=7.5, leading=10, textColor=GRAPHITE, alignment=TA_LEFT),
        "time_r": ParagraphStyle("time_r", fontName=f.regular, fontSize=7.5, leading=10, textColor=GRAPHITE, alignment=2),
        "day": ParagraphStyle("day", fontName=f.bold, fontSize=8.5, leading=12, textColor=GRAPHITE, alignment=TA_CENTER,
                              spaceBefore=10, spaceAfter=6),
        "sys": ParagraphStyle("sys", fontName=f.regular, fontSize=8.5, leading=11, textColor=GRAPHITE, alignment=TA_CENTER),
    }


def _local(ts: Optional[int]) -> Optional[datetime]:
    return datetime.fromtimestamp(ts / 1000) if ts else None


def _fmt_time(ts: Optional[int]) -> str:
    d = _local(ts)
    return d.strftime("%I:%M %p").lstrip("0") if d else ""


def _fmt_day(ts: Optional[int]) -> str:
    d = _local(ts)
    return d.strftime("%A, %B %d, %Y").replace(" 0", " ") if d else "Undated"


def write_pdfs(ctx, progress) -> None:
    out_dir = ctx.root / "PDF"
    out_dir.mkdir(parents=True, exist_ok=True)
    fonts = Fonts.get()
    styles = _styles(fonts)
    thumbs = ctx.archive.dir / "cache" / "pdf"
    manifest = ctx.archive.manifest
    source = manifest.get("device_name") or manifest.get("label") or "Messages"
    exported = datetime.now().strftime("%B %d, %Y at %I:%M %p").replace(" 0", " ")
    for i, t in enumerate(ctx.threads):
        progress(i / max(len(ctx.threads), 1), f"Writing PDF · {t['title']}")
        partial = out_dir / f"{ctx.thread_dirs[t['id']]}.part"
        with ctx.conversation(t, "pdf", lambda partial=partial: partial.unlink(missing_ok=True)):
            _write_thread_pdf(ctx, t, partial, fonts, styles, thumbs, source, exported)
            os.replace(partial, out_dir / f"{ctx.thread_dirs[t['id']]}.pdf")


class Bubble(Flowable):
    """A message bubble that can continue on the next page."""

    PAD_X, PAD_TOP, PAD_BOTTOM, RADIUS = 10, 5, 6, 9

    def __init__(self, paragraph: Paragraph, width: float, mine: bool) -> None:
        super().__init__()
        self.paragraph, self.mine, self.bubble_width = paragraph, mine, width
        self.hAlign = "RIGHT" if mine else "LEFT"

    def wrap(self, avail_width: float, avail_height: float) -> tuple[float, float]:
        self.width = min(self.bubble_width, avail_width)
        _, height = self.paragraph.wrap(self.width - 2 * self.PAD_X, avail_height)
        self.height = height + self.PAD_TOP + self.PAD_BOTTOM
        return self.width, self.height

    def split(self, avail_width: float, avail_height: float) -> list[Flowable]:
        width = min(self.bubble_width, avail_width)
        pieces = self.paragraph.split(width - 2 * self.PAD_X, avail_height - self.PAD_TOP - self.PAD_BOTTOM)
        return [Bubble(p, self.bubble_width, self.mine) for p in pieces]

    def draw(self) -> None:
        c = self.canv
        c.saveState()
        c.setFillColor(INK if self.mine else SILVER)
        c.setStrokeColor(INK if self.mine else HAZE)
        c.setLineWidth(0.6)
        c.roundRect(0, 0, self.width, self.height, min(self.RADIUS, self.height / 2), stroke=1, fill=1)
        c.restoreState()
        self.paragraph.drawOn(c, self.PAD_X, self.PAD_BOTTOM)


def _bubble(text_markup: str, style: ParagraphStyle, mine: bool, max_w: float, plain: str, fonts: Fonts) -> Bubble:
    # One extra point, so rounding never wraps a line that fits.
    width = min(max_w, fonts.width(plain, style.fontSize) + 2 * Bubble.PAD_X + 1)
    return Bubble(Paragraph(text_markup, style), max(width, 24), mine)


def _edit_lines(m: dict) -> list[str]:
    several = len({v.get("part") for v in m["edits"] or []}) > 1
    lines = []
    for part, versions in describe.earlier_versions(m):
        what = f"edited; earlier versions of part {part + 1}" if several and part is not None else "edited; earlier versions"
        lines.append(f"{what}: " + " / ".join(describe.version_text(v) for v in versions))
    return lines


def _write_thread_pdf(ctx, t, path: Path, fonts: Fonts, st, thumbs: Path, source: str, exported: str) -> None:
    page_w, page_h = LETTER
    margin = 0.7 * inch
    frame_w = page_w - 2 * margin
    max_bubble = frame_w * 0.72
    title = t["title"]

    def on_page(canvas, doc) -> None:
        canvas.saveState()
        canvas.setFillColor(GRAPHITE)
        fonts.draw(canvas, margin, 0.45 * inch, f"{title} — exported from {source} by Unbubble on {exported}", 7.5,
                   frame_w - 60)
        canvas.setFont(fonts.regular, 7.5)
        canvas.drawRightString(page_w - margin, 0.45 * inch, f"Page {doc.page}")
        canvas.setStrokeColor(HAZE)
        canvas.setLineWidth(0.5)
        canvas.line(margin, 0.6 * inch, page_w - margin, 0.6 * inch)
        canvas.restoreState()

    doc = SimpleDocTemplate(str(path), pagesize=LETTER, leftMargin=margin, rightMargin=margin,
                            topMargin=0.65 * inch, bottomMargin=0.8 * inch, title=title,
                            author="Unbubble", subject=f"Messages with {title}", creator="Unbubble")
    fonts.substituted = False
    several = ctx.several_addresses(t)
    story: list = [Paragraph(fonts.markup(title), st["title"])]
    people = "<br/>".join(
        fonts.markup(f"{p['name']} — {', '.join(p['addresses'])}") for p in t["participants"]
    )
    first, last = _fmt_day(t["first_ts"]), _fmt_day(t["last_ts"])
    story.append(Paragraph(
        f"{people}<br/><br/>{t['message_count']:,} messages ({t['from_me_count']:,} sent by you), "
        f"{t['attachment_count']:,} attachments<br/>{escape(first)} to {escape(last)}<br/>"
        f"Source: {fonts.markup(source)}. Times shown in this computer's time zone.", st["meta"]))
    legend_at = len(story)
    story.append(Spacer(1, 14))

    last_day = None
    prev_sender = None
    for m in ctx.archive.iter_thread(t["id"]):
        day = _fmt_day(m["ts"])
        if day != last_day:
            story.append(Paragraph(escape(day), st["day"]))
            last_day = day
            prev_sender = None
        if m["kind"] == "system":
            story.append(Paragraph(fonts.markup(f"{m['system_text'] or ''}  {_fmt_time(m['ts'])}"), st["sys"]))
            prev_sender = None
            continue
        mine = m["from_me"]
        block: list = []
        if t["is_group"] and not mine and prev_sender != m["sender"]:
            block.append(Paragraph(fonts.markup(m["sender"]), st["who"]))
        prev_sender = "me" if mine else m["sender"]
        small = st["time_r" if mine else "time_l"]
        if m["reply_to"]:
            quote = f"Replying to {m['reply_to']['sender']}: {(m['reply_to']['text'] or '')[:120]}"
            block.append(Paragraph(fonts.markup(quote), small))
        for a in m["attachments"]:
            block.append(_attachment_flowable(ctx, a, mine, st, fonts, thumbs))
        plain = "\n".join(x for x in (m["subject"], m["text"]) if x)
        if plain:
            mark = "<br/>".join(x for x in (f"<b>{fonts.markup(m['subject'])}</b>" if m["subject"] else "",
                                            fonts.markup(m["text"] or "")) if x)
            block.append(_bubble(mark, st["mine" if mine else "theirs"], mine, max_bubble, plain, fonts))
        if m["kind"] == "unsent":
            block.append(Paragraph(fonts.markup(f"{'You' if mine else m['sender']} unsent a message"), small))
        if m["app"] and m["app"] != "link":
            block.append(Paragraph(fonts.markup(f"[{m['app']}]"), small))
        for note in m["notes"]:
            block.append(Paragraph(fonts.markup(f"[{note}]"), small))
        details = [_fmt_time(m["ts"])]
        if m["sender_id"] in several and m["handle"]:
            details.append(f"from {m['handle']}")
        if m["service"] and m["service"] != "iMessage":
            details.append(m["service"])
        if m["effect"]:
            details.append(f"sent with {m['effect']}")
        if m["reactions"]:
            details.append("reactions: " + ", ".join(f"{r['emoji'] or r['kind']} {r['sender']}" for r in m["reactions"]))
        details += _edit_lines(m)
        block.append(Paragraph(fonts.markup("  ·  ".join(d for d in details if d)), small))
        block.append(Spacer(1, 5))
        if len(block) <= 5 and len(plain) <= LONG_TEXT:
            story.append(KeepTogether(block))
        else:
            story.extend(block)
    if fonts.substituted:
        story.insert(legend_at, Paragraph(LEGEND, st["meta"]))
    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)


def _attachment_flowable(ctx, a: dict, mine: bool, st, fonts: Fonts, thumbs: Path):
    label_style = st["time_r" if mine else "time_l"]
    if a["missing"]:
        return Paragraph(fonts.markup(f"[{ctx.attachment_label(a)}]"), label_style)
    found = ctx.archive.attachment_path(a["id"])
    if found and is_image(found[0], found[1]):
        img = browser_image(found[0], found[1], thumbs, max_edge=900)
        if img:
            try:
                flow = Image(str(img[0]))
                scale = min(200 / flow.imageWidth, 240 / flow.imageHeight, 1)
                flow.drawWidth, flow.drawHeight = flow.imageWidth * scale, flow.imageHeight * scale
                flow.hAlign = "RIGHT" if mine else "LEFT"
                return flow
            except Exception:
                pass
    rel = ctx.copied.get(a["id"])
    label = f"{a['name'] or 'Attachment'} — saved as {rel}" if rel else ctx.attachment_label(a)
    return Paragraph(fonts.markup(f"[Attachment: {label}]"), label_style)
