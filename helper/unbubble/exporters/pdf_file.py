"""A ReportLab canvas that writes the file while it is drawn.

ReportLab keeps every page and photo in memory until the end, which for a long conversation with
photos is gigabytes. Here a finished page or photo goes to the disk at once and only its place in
the file is remembered. What isn't known yet when a page is finished, such as "of 240" in "Page 3 of
240", is a named form that is drawn later (`later` and `draw_later`).
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from reportlab import rl_config
from reportlab.pdfbase import pdfdoc
from reportlab.pdfgen.canvas import Canvas

from ..windows_support import longpath

# Streams as they are instead of as ASCII, which is a quarter larger. Nothing else here uses ReportLab.
rl_config.useA85 = 0


class _Disk(pdfdoc.PDFFile):
    """ReportLab's collector of the parts of a file, but in a file."""

    def __init__(self, handle, version) -> None:
        self._handle = handle
        super().__init__(version)

    def add(self, s) -> int:
        at, data = self.offset, pdfdoc.pdfdocEnc(s)
        self._handle.write(data)
        self.offset += len(data)
        return at


class _Written(pdfdoc.PDFObject):
    """Stands in for an object that is in the file already."""


class _Document(pdfdoc.PDFDocument):
    def open(self, handle) -> None:
        self._out = _Disk(handle, self._pdfVersion)
        self._reserved: dict[str, int] = {}  # names other objects point to before they exist
        self._not_written = 1  # every object with a smaller number is in the file

    @property
    def bytes_written(self) -> int:
        return self._out.offset

    def reserve(self, name: str) -> None:
        if name not in self.idToObjectNumberAndVersion:
            self.objectcounter += 1
            self._reserved[name] = self.objectcounter
            self.idToObjectNumberAndVersion[name] = (self.objectcounter, 0)
            self.numberToId[self.objectcounter] = name

    def Reference(self, obj, name=None):  # noqa: N802 - ReportLab's name
        if name in self._reserved:
            del self._reserved[name]
            obj.__InternalName__ = name
            self.idToObject[name] = obj
            return pdfdoc.PDFObjectReference(name)
        return super().Reference(obj, name)

    def write_now(self, name: str) -> None:
        """Put one object into the file and let go of it."""
        obj = self.idToObject[name]
        if isinstance(obj, _Written):
            return
        self.idToOffset[name] = self._out.add(pdfdoc.PDFIndirectObject(name, obj).format(self))
        done = _Written()
        done.__InternalName__ = name
        for size in ("width", "height"):  # ReportLab asks a photo for these when it is drawn again
            if hasattr(obj, size):
                setattr(done, size, getattr(obj, size))
        self.idToObject[name] = done

    def addPage(self, page) -> None:  # noqa: N802
        name = self.thisPageName()
        super().addPage(page)
        self.Pages.pages[-1] = pdfdoc.PDFObjectReference(name)
        for form in page.XObjects.dict if page.XObjects else ():
            self.reserve(form)
        content = pdfdoc.PDFStream(content=page.stream, filters=[pdfdoc.PDFZCompress] if self.compression else None)
        page.Contents, page.stream = self.Reference(content), None
        self.write_now(content.__InternalName__)
        self.write_now(name)

    def addForm(self, name, form) -> None:  # noqa: N802
        super().addForm(name, form)
        self.write_now(pdfdoc.xObjectName(name))

    def format(self) -> None:
        if self._reserved:
            raise ValueError(f"never drawn: {', '.join(self._reserved)}")
        n = 0
        while (n := n + 1) in self.numberToId:  # writing one object can add others
            self.write_now(self.numberToId[n])
        table = pdfdoc.PDFCrossReferenceTable()
        table.addsection(0, [self.numberToId[i] for i in range(1, n)])
        start = self._out.add(table.format(self))
        self._out.add(pdfdoc.PDFTrailer(startxref=start, Size=n, Root=self.Reference(self.Catalog), Info=self.Reference(self.info),
                                        ID=self.ID()).format(self))

    def SaveToFile(self, filename, canvas) -> None:  # noqa: N802
        self.GetPDFData(canvas)


class DiskCanvas(Canvas):
    """`close` or `abandon` it, or the file stays open."""

    def __init__(self, path: Path, page_size: tuple[float, float]) -> None:
        super().__init__(str(path), pagesize=page_size, pageCompression=1)
        self._doc.__class__ = _Document
        self._handle = open(longpath(path), "wb")
        try:
            self._doc.open(self._handle)
        except BaseException:
            self._handle.close()
            raise
        self._later: list[tuple[str, Callable[[], None]]] = []

    @property
    def bytes_written(self) -> int:
        return self._doc.bytes_written

    def later(self, x: float, y: float, draw: Callable[[], None]) -> None:
        """Leave a place whose content `draw` draws when the file is finished, with (0, 0) at (x, y)."""
        name = f"later{len(self._later)}"
        self._later.append((name, draw))
        self.saveState()
        self.translate(x, y)
        self.doForm(name)
        self.restoreState()

    def fonts_size(self) -> int:
        """At most how many bytes the fonts will add to the file at the end."""
        total = 0
        for font in self._doc.delayedFonts:
            state, face = font.state[self._doc], font.face
            fixed = 4000 + sum(face.table[t]["length"] for t in ("name", "OS/2", "cvt ", "fpgm", "prep") if t in face.table)
            known, size = getattr(state, "_measured", (0, 0))
            if known != len(state.assignments):
                size = 0
                for code in state.assignments:
                    glyph = face.charToGlyph.get(code, 0)
                    size += face.glyphPos[glyph + 1] - face.glyphPos[glyph] + 40
                state._measured = (len(state.assignments), size)
            total += fixed * len(state.subsets) + size
        return total

    def close(self) -> int:
        """Finish the file; its size."""
        try:
            width, height = self._pagesize
            for place in self._destinations.values():
                if place.fmt is None:  # a link to something that didn't come into this file
                    place.fit()
                    place.setPage(pdfdoc.PDFObjectReference("Page1"))
            for name, draw in self._later:
                self.beginForm(name, -width, -height, width, height)
                draw()
                self.endForm()
            self.save()
            return self.bytes_written
        finally:
            self._handle.close()

    def abandon(self) -> None:
        self._handle.close()
