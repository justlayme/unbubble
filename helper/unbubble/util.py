"""Small shared helpers: Apple timestamps, address normalisation, per-platform paths."""

from __future__ import annotations

import errno
import os
import re
import sys
import tempfile
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

APPLE_EPOCH_OFFSET = 978_307_200  # seconds between 1970-01-01 and 2001-01-01

APP_NAME = "Unbubble"


def apple_to_unix_ms(value: Optional[float]) -> Optional[int]:
    """Convert a Messages timestamp to Unix milliseconds.

    Since iOS 11 / macOS 10.13 the value is nanoseconds since 2001-01-01; older databases store
    seconds. Zero and NULL mean "not set".
    """
    if not value:
        return None
    seconds = value / 1e9 if abs(value) > 1e11 else float(value)
    return int(round((seconds + APPLE_EPOCH_OFFSET) * 1000))


def iso_from_ms(ms: Optional[int]) -> Optional[str]:
    if ms is None:
        return None
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).isoformat().replace("+00:00", "Z")


# Marks that are invisible in an address book but would make two equal addresses differ.
_INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]")
# Messages adds these to the numbers of filtered senders, e.g. "+15555550123(smsfp)".
_FILTER_MARK = re.compile(r"\((?:sms[a-z_]+|filtered)\)$", re.I)
_PHONE = re.compile("[\\s(]*\\+?[\\d\\s()./\u2010-\u2015-]+")


def _bare(address: str) -> str:
    return _FILTER_MARK.sub("", _INVISIBLE.sub("", address).strip()).strip()


def phone_digits(address: Optional[str]) -> Optional[tuple[str, bool]]:
    """(digits, whether they start with a country code) if the address looks like a phone number:
    only digits and the punctuation people write in numbers. "BANK24" is a name, not a number."""
    bare = _bare(address or "")
    if not _PHONE.fullmatch(bare):
        return None
    international = bare.lstrip(" (").startswith("+")
    if international:
        bare = bare.replace("(0)", "")  # "+44 (0)7700 900123": the 0 is only dialled within the country
    digits = "".join(str(unicodedata.digit(c)) for c in bare if c.isdigit())
    return (digits, international) if digits else None


def address_key(address: Optional[str], region: str = "US") -> str:
    """Who an address belongs to: two addresses with the same key are the same sender.

    Phone numbers become their full international form, numbers without a country code being read
    as local to `region`. Everything else (emails, business and text sender names) is the whole
    address, ignoring case. Nothing is shortened: two senders must never become one.
    """
    if not address:
        return ""
    phone = phone_digits(address)
    if phone is None:
        return _bare(address).casefold()
    digits, international = phone
    try:
        import phonenumbers

        parsed = phonenumbers.parse(f"+{digits}" if international else digits, None if international else region)
        if phonenumbers.is_possible_number(parsed):
            return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
    except Exception:
        pass
    return f"+{digits}" if international else digits


def pretty_address(address: Optional[str], region: str = "US") -> str:
    """Format a phone number for display; leave emails and short codes alone."""
    if not address:
        return "Unknown"
    if "@" in address:
        return address
    try:
        import phonenumbers

        parsed = phonenumbers.parse(address, region)
        if phonenumbers.is_possible_number(parsed):
            fmt = (
                phonenumbers.PhoneNumberFormat.NATIONAL
                if phonenumbers.region_code_for_number(parsed) == region
                else phonenumbers.PhoneNumberFormat.INTERNATIONAL
            )
            return phonenumbers.format_number(parsed, fmt)
    except Exception:
        pass
    return address


def data_dir() -> Path:
    """Where captured archives live. Created with owner-only permissions."""
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / APP_NAME
    elif os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / APP_NAME
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "unbubble"
    override = os.environ.get("GM_DATA_DIR")
    if override:
        base = Path(override)
    base.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(base, 0o700)
    except OSError:
        pass
    return base


def default_export_dir() -> Path:
    from .windows_support import documents_dir

    return documents_dir() / "Unbubble Exports"


_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


# Halves of characters, and the 66 code points that never are one. macOS refuses them in a name.
_NO_CHARACTER = re.compile("[\ud800-\udfff\ufdd0-\ufdef" + "".join(chr(plane << 16 | n) for plane in range(17) for n in (0xFFFE, 0xFFFF)) + "]")


def safe_filename(name: str, limit: int = 80) -> str:
    """A file or folder name that's valid on Windows, macOS and Linux. A disk can still refuse a
    character that is newer than the system: see `DiskNames`."""
    # Also what can't be seen, or turns the letters after it around: "gpj.exe" could look like "exe.jpg".
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x08\x0e-\x1f\x7f-\x84\x86-\x9f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]', "", _NO_CHARACTER.sub("", name))
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    cleaned = cleaned[:limit].rstrip(" .")  # Windows drops trailing dots and spaces
    if not cleaned:
        return "Untitled"
    if cleaned.split(".")[0].upper() in _RESERVED:
        cleaned = f"_{cleaned}"
    return cleaned


class DiskNames:
    """Makes names that the disk of `folder` accepts: "_" is in the place of each character that it doesn't.

    A Mac refuses names with characters that its macOS doesn't know, such as an emoji that is newer. Python
    knows those of another year, and only a file that is made shows what the disk says, so one is made with
    each character that wasn't asked about yet, and is gone at once.
    """

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self._accepted: dict[str, bool] = {}

    def __call__(self, name: str) -> str:
        new = sorted({c for c in name if not c.isascii()} - self._accepted.keys())
        if new:
            together = self._refusal("".join(new)) is None
            for c in new:
                # Any other error isn't about the character. Whoever writes the file will meet and report it.
                self._accepted[c] = together or self._refusal(c) not in (errno.EILSEQ, errno.EINVAL)
        return "".join(c if self._accepted.get(c, True) else "_" for c in name)

    def _refusal(self, characters: str) -> Optional[int]:
        """The number of the error when a file with these in its name can't be made."""
        from .windows_support import longpath

        try:
            with tempfile.NamedTemporaryFile(dir=longpath(self.folder), prefix=characters):
                return None
        except OSError as e:
            return e.errno or errno.EIO


class BadDestination(ValueError):
    """An export can't be saved there. The message is for the person who chose the folder."""


def prepare_folder(path: Path) -> None:
    """Make the folder if it isn't there, and see whether files can be saved in it, before hours of work."""
    from .windows_support import longpath

    if not path.is_absolute():
        raise BadDestination(f"“{path}” doesn't say where the folder is. Choose the folder, or give its whole path")
    there = longpath(path)
    try:
        os.makedirs(there, exist_ok=True)
        with tempfile.TemporaryFile(dir=there) as fh:
            fh.write(b"x")
            fh.flush()
    except OSError as e:
        # Windows says only "not found" for a folder inside a file, so look for the file.
        blocking = next((p for p in (path, *path.parents) if os.path.isfile(longpath(p))), None)
        if blocking:
            raise BadDestination(f"“{path}” can't be a folder, because a file is in the way: “{blocking}”") from None
        why = ("this computer doesn't allow Unbubble to save files there" if isinstance(e, PermissionError) else
               "the disk can only be read" if e.errno == errno.EROFS else "the disk is full" if e.errno == errno.ENOSPC else
               "the disk or folder isn't there. Is it connected?" if isinstance(e, FileNotFoundError) else e.strerror or type(e).__name__)
        raise BadDestination(f"Nothing can be saved in “{path}”: {why}") from None
