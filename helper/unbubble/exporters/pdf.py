"""One PDF per conversation, suitable for printing, records and legal use.

Text is set by `pdf_text`, which keeps every character (see there), photos are embedded inline,
long messages continue on the next page, and every page carries the conversation, source device,
export date and page number.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, LEGAL, LETTER, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import Flowable, Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer

from .. import describe
from ..clock import Clock
from ..media import browser_image, is_image
from ..settings import Block, option
from . import Problem
from .bidi import base_level, isolated
from .pdf_text import LEGEND, Fonts
from .registry import Exporter, register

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


PAGE_SIZES = {"letter": LETTER, "a4": A4, "legal": LEGAL}


@dataclass(frozen=True)
class Settings(Block):
    page_size: str = option("letter", "Paper size", choices=tuple(PAGE_SIZES))
    orientation: str = option("portrait", "Which way the page is turned", choices=("portrait", "landscape"))


def write_pdfs(ctx, settings: Settings, progress) -> None:
    out_dir = ctx.root / "PDF"
    out_dir.mkdir(parents=True, exist_ok=True)
    fonts = Fonts.get()
    styles = _styles(fonts)
    thumbs = ctx.archive.dir / "cache" / "pdf"
    manifest = ctx.archive.manifest
    source = manifest.get("device_name") or manifest.get("label") or "Messages"
    exported = f"{ctx.clock.day(ctx.exported_at).partition(', ')[2]} at {ctx.clock.time(ctx.exported_at)}"
    for i, t in enumerate(ctx.threads):
        progress(i / max(len(ctx.threads), 1), f"Writing PDF · {t['title']}")
        partial = out_dir / f"{ctx.thread_dirs[t['id']]}.part"
        with ctx.conversation(t, "pdf", lambda partial=partial: partial.unlink(missing_ok=True)):
            _write_thread_pdf(ctx, t, partial, fonts, styles, thumbs, source, exported, settings)
            ctx.place(partial, out_dir / f"{ctx.thread_dirs[t['id']]}.pdf")
            limits = _limits(fonts)
            if limits:
                html = " The HTML copy in this export shows them." if "html" in ctx.formats else ""
                ctx.limits.append(Problem("conversation", t["title"], " ".join(limits) + html, "pdf"))


def _limits(fonts: Fonts) -> list[str]:
    """Sentences on what the document just made doesn't show as a phone does."""
    out = []
    if fonts.unshaped:
        out.append(f"The {', '.join(sorted(fonts.unshaped))} writing is drawn letter by letter, without joining or "
                   "rearranging the letters as this writing needs. Every letter is there, but it doesn't look right.")
    if fonts.undrawn:
        n, different = sum(fonts.undrawn.values()), len(fonts.undrawn)
        out.append(f"{n:,} character{'s' if n != 1 else ''} ({different:,} different) couldn't be drawn with the fonts on "
                   "this computer, and show as a box or a name in brackets.")
    return out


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


def _bubble(subject: Optional[str], text: Optional[str], style: ParagraphStyle, mine: bool, max_w: float, fonts: Fonts) -> Bubble:
    plain = "\n".join(x for x in (subject, text) if x)
    # One extra point, so rounding never wraps a line that fits.
    width = max(24, min(max_w, fonts.width(plain, style.fontSize) + 2 * Bubble.PAD_X + 1))
    inner = width - 2 * Bubble.PAD_X - 0.5
    lines = [f"<b>{fonts.markup(subject, inner, style.fontSize, bold=True)}</b>"] if subject else []
    if text:
        lines.append(fonts.markup(text, inner, style.fontSize))
    if any(base_level(line) for line in plain.split("\n")):
        style = ParagraphStyle(f"{style.name}_rtl", style, alignment=TA_RIGHT)
    return Bubble(Paragraph("<br/>".join(lines), style), width, mine)


def _edit_lines(m: dict, clock: Clock) -> list[str]:
    several = len({v.get("part") for v in m["edits"] or []}) > 1
    edited = "edited"
    if m["edited_ts"] and m["edited"]:
        same_day = clock.day(m["edited_ts"]) == clock.day(m["ts"])
        edited += f" {'' if same_day else clock.day(m['edited_ts']) + ' at '}{clock.time(m['edited_ts'])}"
    lines = []
    for part, versions in describe.earlier_versions(m):
        what = f"{edited}; earlier versions" + (f" of part {part + 1}" if several and part is not None else "")
        lines.append(f"{what}: " + " / ".join(isolated(describe.version_text(v)) for v in versions))
    return lines or ([edited] if m["edited"] and m["edited_ts"] else [])


def _write_thread_pdf(ctx, t, path: Path, fonts: Fonts, st, thumbs: Path, source: str, exported: str,
                      settings: Settings) -> None:
    clock, excerpt = ctx.clock, ctx.excerpt(t)
    size = PAGE_SIZES[settings.page_size]
    page_w, page_h = landscape(size) if settings.orientation == "landscape" else size
    margin = 0.7 * inch
    frame_w = page_w - 2 * margin
    max_bubble = frame_w * 0.72
    title = t["title"]

    def on_page(canvas, doc) -> None:
        canvas.saveState()
        canvas.setFillColor(GRAPHITE)
        fonts.draw(canvas, margin, 0.45 * inch, f"{title}{' (excerpt)' if excerpt else ''} — exported from {source} by Unbubble on {exported}", 7.5,
                   frame_w - 60)
        canvas.setFont(fonts.regular, 7.5)
        canvas.drawRightString(page_w - margin, 0.45 * inch, f"Page {doc.page}")
        canvas.setStrokeColor(HAZE)
        canvas.setLineWidth(0.5)
        canvas.line(margin, 0.6 * inch, page_w - margin, 0.6 * inch)
        canvas.restoreState()

    doc = SimpleDocTemplate(str(path), pagesize=(page_w, page_h), leftMargin=margin, rightMargin=margin,
                            topMargin=0.65 * inch, bottomMargin=0.8 * inch, title=title,
                            author="Unbubble", subject=f"Messages with {title}", creator="Unbubble")
    fonts.start_document()
    address = ctx.address_shower(t)

    def line(text: str, style: str, bold: bool = False) -> Paragraph:
        """One of our own lines, with names and quotations in it: always from left to right."""
        return Paragraph(fonts.markup(text, frame_w - 1, st[style].fontSize, base=0, bold=bold), st[style])

    story: list = [line(title, "title", bold=True)]
    people = "<br/>".join(
        fonts.markup(f"{isolated(p['name'])} — {', '.join(p['addresses'])}", frame_w - 1, st["meta"].fontSize, base=0)
        for p in t["participants"]
    )
    first, last = clock.day(t["first_ts"]), clock.day(t["last_ts"])
    story.append(Paragraph(
        f"{people}<br/><br/>{describe.counted(t['message_count'], 'message')} ({t['from_me_count']:,} sent by you), "
        f"{t['attachment_count']:,} attachments<br/>{escape(first)} to {escape(last)}<br/>"
        f"Source: {fonts.markup(source, base=0)}. Times are in the time zone {escape(clock.zone_name)}.", st["meta"]))
    if filtered := ctx.filter_lines():
        lines = [f"<b>{escape(excerpt)}</b>" if excerpt else "Every message of this conversation is included.", "Filter used for this export:",
                 *(fonts.markup(x, frame_w - 1, st["meta"].fontSize, base=0) for x in filtered)]
        story += [Spacer(1, 8), Paragraph("<br/>".join(lines), st["meta"])]
    legend_at = len(story)
    story.append(Spacer(1, 14))

    last_day = None
    prev_sender = None
    for m in ctx.archive.iter_thread(t["id"]):
        day = clock.day(m["ts"])
        if day != last_day:
            story.append(Paragraph(escape(day), st["day"]))
            last_day = day
            prev_sender = None
        if m["kind"] == "system":
            story.append(line(f"{isolated(m['system_text'] or '')}  {clock.time(m['ts'])}", "sys"))
            prev_sender = None
            continue
        mine = m["from_me"]
        block: list = []
        speaker = "me" if mine else (m["sender_id"] or m["handle"], m["sender_label"])
        if t["is_group"] and not mine and prev_sender != speaker:
            block.append(line(m["sender_label"], "who", bold=True))
        prev_sender = speaker
        small = "time_r" if mine else "time_l"
        if m["reply_to"]:
            quoted = " ".join((m["reply_to"]["text"] or "")[:120].split("\n"))
            block.append(line(f"Replying to {isolated(m['reply_to']['sender_label'])}: {isolated(quoted)}", small))
        for a in m["attachments"]:
            block += _attachment_flowables(ctx, a, mine, line, thumbs)
        if m["subject"] or m["text"]:
            block.append(_bubble(m["subject"], m["text"], st["mine" if mine else "theirs"], mine, max_bubble, fonts))
        if m["kind"] == "unsent":
            block.append(line(f"{isolated(m['sender_label'])} unsent a message", small))
        if m["app"] and m["app"] != "link":
            block.append(line(f"[{m['app']}]", small))
        for note in m["notes"]:
            block.append(line(f"[{note}]", small))
        details = [clock.time(m["ts"]), address(m)]
        if m["service"] and m["service"] != "iMessage":
            details.append(m["service"])
        if m["effect"]:
            details.append(f"sent with {m['effect']}")
        if m["reactions"]:
            details.append("reactions: " + ", ".join(f"{r['emoji'] or r['kind']} {isolated(r['sender_label'])}" for r in m["reactions"]))
        details += _edit_lines(m, clock)
        block.append(line("  ·  ".join(d for d in details if d), small))
        block.append(Spacer(1, 5))
        if len(block) <= 5 and len(m["subject"] or "") + len(m["text"] or "") <= LONG_TEXT:
            story.append(KeepTogether(block))
        else:
            story.extend(block)
    if fonts.substituted:
        story.insert(legend_at, Paragraph(LEGEND, st["meta"]))
    for limit in _limits(fonts):
        story.insert(legend_at, Paragraph(f"<b>Please note:</b> {escape(limit)}", st["meta"]))
    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)


def _attachment_flowables(ctx, a: dict, mine: bool, line: Callable[..., Paragraph], thumbs: Path) -> list[Flowable]:
    """The photo, or a line about the file. What was left out of the export stays out of the PDF too."""
    small = "time_r" if mine else "time_l"
    state = ctx.attachment_state(a)
    if state not in ("copied", "copy_failed"):
        return [line(f"[{ctx.attachment_label(a)}]", small)]
    label = f"{a['name'] or 'Attachment'} — saved as {ctx.copied[a['id']]}" if state == "copied" else ctx.attachment_label(a)
    found = ctx.archive.attachment_path(a["id"])
    if found and is_image(found[0], found[1]):
        img = browser_image(found[0], found[1], thumbs, max_edge=900)
        if img:
            try:
                flow = Image(str(img[0]))
                scale = min(200 / flow.imageWidth, 240 / flow.imageHeight, 1)
                flow.drawWidth, flow.drawHeight = flow.imageWidth * scale, flow.imageHeight * scale
                flow.hAlign = "RIGHT" if mine else "LEFT"
                return [flow] if state == "copied" else [flow, line(f"[{label}]", small)]
            except Exception:
                pass
    return [line(f"[Attachment: {label}]", small)]


register(Exporter("pdf", "PDF for each conversation", write_pdfs, Settings, order=50, per_conversation=("PDF", ".pdf"),
                  detail="For printing or records. Dates, reactions and edits are kept."))
