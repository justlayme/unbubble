"""Make iPhone media viewable everywhere.

Chrome, Edge and Firefox can't render HEIC, so photos are converted to JPEG for display (the
original is always kept in exports). Thumbnails are cached per archive.
"""

from __future__ import annotations

import errno
import hashlib
import mimetypes
import os
import uuid
from pathlib import Path
from typing import Optional

try:
    from PIL import Image, ImageOps

    try:
        import pillow_heif

        pillow_heif.register_heif_opener()
        HEIF = True
    except Exception:
        HEIF = False
    PIL_OK = True
except Exception:  # pragma: no cover - Pillow is a hard dependency in packaged builds
    PIL_OK = False
    HEIF = False

BROWSER_IMAGE = {"image/jpeg", "image/png", "image/gif", "image/webp", "image/avif", "image/bmp", "image/svg+xml"}
# The only formats that are ever opened. Pillow knows many more, and for some it starts another program:
# a PostScript file named photo.jpg would be run by Ghostscript.
_OPENED = ("JPEG", "MPO", "PNG", "GIF", "WEBP", "AVIF", "BMP", "TIFF", "HEIF", "ICO")
# The disk, not the picture. Whoever asked has to know, because everything else will fail as well.
_DISK = {getattr(errno, name) for name in ("ENOSPC", "EDQUOT", "EROFS") if hasattr(errno, name)}
HEIC_SUFFIXES = {".heic", ".heif", ".hif"}


def guess_mime(path: Path, declared: Optional[str]) -> str:
    if declared:
        return declared
    return mimetypes.guess_type(path.name)[0] or "application/octet-stream"


def is_image(path: Path, mime: Optional[str]) -> bool:
    m = guess_mime(path, mime)
    return m.startswith("image/") or path.suffix.lower() in HEIC_SUFFIXES


def needs_conversion(path: Path, mime: Optional[str]) -> bool:
    m = guess_mime(path, mime)
    return path.suffix.lower() in HEIC_SUFFIXES or (m.startswith("image/") and m not in BROWSER_IMAGE)


def browser_image(path: Path, mime: Optional[str], cache_dir: Path, max_edge: Optional[int] = None,
                  gray: bool = False) -> Optional[tuple[Path, str]]:
    """Return a browser-safe version of an image (and its mime), converting/resizing if needed. Can be
    asked for by several threads at once. None when it isn't an image that can be read; a full disk is
    an OSError."""
    if not PIL_OK or not is_image(path, mime):
        return None
    if not needs_conversion(path, mime) and max_edge is None and not gray:
        return path, guess_mime(path, mime)
    key = hashlib.sha1(f"{path}|{path.stat().st_mtime_ns}|{max_edge}{'|gray' if gray else ''}".encode()).hexdigest()[:20]
    cache_dir.mkdir(parents=True, exist_ok=True)
    out = cache_dir / f"{key}.jpg"
    if out.exists():
        return out, "image/jpeg"
    try:
        Image.init()
        with Image.open(path, formats=[x for x in _OPENED if x in Image.OPEN]) as img:
            img = ImageOps.exif_transpose(img)
            if max_edge:
                img.thumbnail((max_edge, max_edge))
            if img.mode not in ("RGB", "L"):
                background = Image.new("RGB", img.size, (255, 255, 255))
                if img.mode in ("RGBA", "LA", "P"):
                    img = img.convert("RGBA")
                    background.paste(img, mask=img.split()[-1])
                    img = background
                else:
                    img = img.convert("RGB")
            if gray:
                img = img.convert("L")
            # Under its name only once it is whole: another thread, or the next export, may look for it.
            partial = out.with_name(f"{key}.{uuid.uuid4().hex[:8]}.part")
            try:
                img.save(partial, "JPEG", quality=86, optimize=True)
                os.replace(partial, out)
            finally:
                partial.unlink(missing_ok=True)
        return out, "image/jpeg"
    except Exception as e:
        if isinstance(e, OSError) and e.errno in _DISK:
            raise
        return None
