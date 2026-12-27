"""The list of hashes in an export, and checking files against it.

`SHA256SUMS.txt` is in the format of `sha256sum`, so nobody needs this app to check an export:

    <64 hexadecimal digits><two spaces><path from the export folder, with />

`verify` finds more than `sha256sum -c` does: files that were added, renamed or are missing, and
whether the list agrees with its copy in `Evidence/manifest.json`. It reads a folder, or the ZIP
without unpacking it. A match shows that the files are the ones the list was made from. It can't
show who made the list, so whoever kept the hash of the list itself should compare that (`expect`).
"""

from __future__ import annotations

import errno
import hashlib
import json
import lzma
import os
import re
import stat
import unicodedata
import zipfile
import zlib
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import IO, Any, Callable, Iterable, Optional

from .describe import counted
from .settings import OptionsError
from .windows_support import longpath, remove

SUMS = "SHA256SUMS.txt"
MANIFEST = "Evidence/manifest.json"
Progress = Callable[[float, str], None]

# Files that computers put into folders by themselves. They are named in the result, but aren't a difference.
# A Mac also puts what a disk can't hold about a file into a second one, "._name" beside "name". That
# is only believed of a file that starts like one and has the other beside it.
_SYSTEM_FILES = {".ds_store", "thumbs.db", "desktop.ini", ".localized"}
_APPLE_DOUBLE = b"\x00\x05\x16\x07"

# More than any export needs. A ZIP of a few bytes can claim to hold a list without an end.
MAX_LIST = 256 << 20


class NoRecord(ValueError):
    """There is nothing here to check against."""


class ChangedMeanwhile(NoRecord):
    """The ZIP isn't the one it was when the check began, so there is no result."""


class NotRemoved(Exception):
    """A ZIP wasn't finished, for the reason in `__cause__`, and `left` of it couldn't be deleted."""

    def __init__(self, left: list[Path]) -> None:
        super().__init__(f"{', '.join(p.name for p in left)} couldn't be deleted")
        self.left = left


# ---- the list -----------------------------------------------------------------------------------


def format_line(sha256: str, name: str) -> str:
    """As GNU sha256sum writes it: a name with a line break or backslash is escaped, and the line marked."""
    escaped = name.replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "\\r")
    return f"{chr(92) if escaped != name else ''}{sha256}  {escaped}\n"


_LINE = re.compile(r"(\\?)([0-9a-fA-F]{64}) [ *](.+)")


def parse_sums(text: str) -> tuple[dict[str, str], list[str]]:
    """({name: hash}, lines that can't be understood or that name a file twice)."""
    found: dict[str, str] = {}
    bad = []
    for line in text.removeprefix("\ufeff").split("\n"):
        line = line.removesuffix("\r")
        if not line.strip():
            continue
        m = _LINE.fullmatch(line)
        name = m and (re.sub(r"\\(.)", lambda c: {"n": "\n", "r": "\r"}.get(c[1], c[1]), m[3]) if m[1] else m[3])
        if not m or name in found:
            bad.append(line[:200])
        else:
            found[name] = m[2].lower()
    return found, bad


# ---- files --------------------------------------------------------------------------------------


def hash_stream(fh: IO[bytes], check_stop: Callable[[], None] = lambda: None, keep: Optional[bytearray] = None) -> str:
    """`keep` gets what was read, as far as a list can be long, so that nothing has to be read twice."""
    digest = hashlib.sha256()
    while chunk := fh.read(1 << 20):
        check_stop()
        digest.update(chunk)
        if keep is not None and len(keep) <= MAX_LIST:
            keep += chunk
    return digest.hexdigest()


def list_files(root: Path) -> dict[str, bool]:
    """Every file below `root` as {path with /: whether it is something other than a file, such as a
    link}. Links aren't followed: what they lead to isn't in the folder. Nor is a pipe opened, which
    could wait forever."""
    out: dict[str, bool] = {}
    waiting = [""]
    while waiting:
        inside = waiting.pop()
        with os.scandir(longpath(root / inside) if inside else longpath(root)) as entries:
            for e in entries:
                path = f"{inside}/{e.name}" if inside else e.name
                junction = getattr(e, "is_junction", lambda: False)()  # Windows' other kind of link; Python 3.12 and later
                if e.is_dir(follow_symlinks=False) and not junction:
                    waiting.append(path)
                else:
                    out[path] = junction or not e.is_file(follow_symlinks=False)
    return dict(sorted(out.items()))


def hash_files(root: Path, names: Iterable[str], progress: Callable[[int, int], None] = lambda n, of: None,
               check_stop: Callable[[], None] = lambda: None) -> dict[str, tuple[str, int]]:
    """{path: (SHA-256, size)}. `check_stop` is asked within each file too, because a video can take minutes."""
    from .provenance import hash_file

    names, out = list(names), {}
    with ThreadPoolExecutor(4) as pool:
        try:
            for n, (name, found) in enumerate(zip(names, pool.map(
                    lambda x: hash_file(longpath(root / x), check_stop=check_stop), names)), start=1):
                out[name] = found
                check_stop()
                if n % 50 == 0:
                    progress(n, len(names))
        except BaseException:
            pool.shutdown(cancel_futures=True)
            raise
    return out


# ---- the ZIP ------------------------------------------------------------------------------------

_PACKED = re.compile(r"\.(jpe?g|png|gif|heic|heif|webp|mp4|mov|m4v|m4a|mp3|amr|caf|3gp|zip|docx|xlsx|pptx|pdf)$", re.I)


def write_package(root: Path, sums: dict[str, str], progress: Callable[[int, int], None] = lambda n, of: None,
                  check_stop: Callable[[], None] = lambda: None) -> tuple[Path, str]:
    """The whole export as one ZIP next to its folder, and the ZIP's own hash in a file beside it.
    Every file is hashed again on its way in, so what is in the ZIP is what the list says. Both are
    there at the end, or neither: nothing of it is left when it fails or `check_stop` raises. When it
    can't be deleted, that is `NotRemoved`."""
    final = _free_name(root)
    partial, side = final.with_name(final.name + ".part"), final.with_name(final.name + ".sha256")
    made: list[Path] = []  # only these are deleted again, never a file that somebody else put there meanwhile
    try:
        package = zipfile.ZipFile(longpath(partial), "x", zipfile.ZIP_DEFLATED, strict_timestamps=False)
        made.append(partial)
        with package:
            for n, (name, wanted) in enumerate(sums.items(), start=1):
                source = longpath(root / name)
                info = zipfile.ZipInfo.from_file(source, f"{root.name}/{name}", strict_timestamps=False)
                info.compress_type = zipfile.ZIP_STORED if _PACKED.search(name) else zipfile.ZIP_DEFLATED
                digest = hashlib.sha256()
                with open(source, "rb") as src, package.open(info, "w", force_zip64=info.file_size > 1 << 30) as out:
                    while chunk := src.read(1 << 20):
                        check_stop()
                        digest.update(chunk)
                        out.write(chunk)
                if digest.hexdigest() != wanted:
                    raise OSError(f"{name} changed while the ZIP was being made")
                check_stop()
                if n % 50 == 0:
                    progress(n, len(sums))
        with open(longpath(partial), "rb") as fh:
            sha = hash_stream(fh, check_stop)
        with open(longpath(side), "x", encoding="utf-8", newline="\n") as fh:
            made.append(side)
            fh.write(format_line(sha, final.name))
        if os.path.lexists(longpath(final)):
            raise FileExistsError(errno.EEXIST, f"{final.name} appeared while the ZIP was being made")
        os.replace(longpath(partial), longpath(final))
    except BaseException as e:
        left = []
        for path in made:
            try:
                remove(path)
            except OSError:
                left.append(path)
        if left:
            raise NotRemoved(left) from e
        raise
    return final, sha


def _free_name(root: Path) -> Path:
    n = 1
    while True:
        path = root.with_name(f"{root.name}{'' if n == 1 else f' ({n})'}.zip")
        if not any(os.path.lexists(longpath(path.with_name(path.name + s))) for s in ("", ".sha256", ".part")):
            return path
        n += 1


# ---- checking -----------------------------------------------------------------------------------


@dataclass
class Verification:
    path: str
    listed: int = 0
    matching: int = 0
    changed: list[dict] = field(default_factory=list)  # {path, reason}
    missing: list[str] = field(default_factory=list)
    added: list[str] = field(default_factory=list)
    renamed: list[dict] = field(default_factory=list)  # {from, to}
    record_problems: list[str] = field(default_factory=list)  # what is wrong with the list itself
    system_files: list[str] = field(default_factory=list)  # added by the computer, not counted as a difference
    record_sha256: str = ""  # of SHA256SUMS.txt
    package_sha256: Optional[str] = None  # of the ZIP
    expected: Optional[str] = None  # the hash that was given to compare with
    fits: Optional[str] = None  # what that hash belongs to: "list" (SHA256SUMS.txt), "package" (the ZIP) or "neither"

    @property
    def files_match(self) -> bool:
        """Every listed file is here and the same, and no other is. This says nothing about the hash that was given."""
        return not (self.changed or self.missing or self.added or self.renamed)

    @property
    def as_expected(self) -> Optional[bool]:
        return None if self.fits is None else self.fits != "neither"

    @property
    def ok(self) -> bool:
        return self.files_match and not self.record_problems and self.as_expected is not False

    @property
    def headline(self) -> str:
        """The result in a sentence, which never says more than was checked."""
        if not self.files_match:
            return f"The files aren't the same as in their list: {self.matching:,} of {counted(self.listed, 'listed file')} match"
        if self.record_problems:
            return f"All {counted(self.listed, 'listed file')} match, but something is wrong with the record itself"
        if self.as_expected is False:
            return "The files match their list, but the hash you gave isn't the one of this list" + (" or this ZIP" if self.package_sha256 else "")
        n = len(self.system_files)
        also = f"; {counted(n, 'other file')} {'is' if n == 1 else 'are'} here" if n else ", and no other file is here"
        noted = "" if self.fits else ". The list itself wasn't compared with a noted hash"
        return f"All {counted(self.listed, 'listed file')} match{also}{noted}"

    @property
    def about_hash(self) -> str:
        """What the hash that was given says, or what is missing without one."""
        if self.fits is None:
            return ("Only the files and the list were compared. Somebody who changed both would not be noticed: for that, compare the SHA-256 of the "
                    "list with the one that was noted when the export was made.")
        if self.fits == "list":
            return "The hash you gave is the one of this list."
        if self.fits == "package":
            return "The hash you gave is the one of this ZIP."
        if self.package_sha256:
            return "The hash you gave is neither the one of this ZIP nor the one of the list in it. This may be another export than the one the hash was noted for."
        return ("The hash you gave isn't the one of this list. It may be the one of the ZIP, which was noted at the same time: check the ZIP itself with it. "
                "Otherwise this is another export than the one the hash was noted for, or the list was changed.")

    def to_dict(self) -> dict:
        return {"ok": self.ok, "files_match": self.files_match, "as_expected": self.as_expected, "headline": self.headline,
                "about_hash": self.about_hash, **asdict(self)}


def _key(name: str) -> str:
    """Copying to another disk can encode an accent differently. That isn't another name."""
    return unicodedata.normalize("NFC", name)


class _Folder:
    def __init__(self, root: Path) -> None:
        self.root, self.files, self.twice = root, list_files(root), []
        self.package_sha256, self.prefix = None, ""

    def open(self, name: str) -> IO[bytes]:
        return open(longpath(self.root / name), "rb")

    def finish(self) -> None:
        """Each file is read once, so its hash is always that of what was read."""

    def close(self) -> None:
        pass


class _Zip:
    """The files in an evidence ZIP, named from the export folder inside it. Its own hash and the files
    in it are read from one open file, and `finish` makes sure that it is still the one at `path`. So a
    result is never put together from two ZIPs, when another program replaces it meanwhile."""

    def __init__(self, path: Path, check_stop: Callable[[], None]) -> None:
        self.path, self.check_stop = path, check_stop
        self.file = open(longpath(path), "rb")
        try:
            self.state = self._state()
            self.package_sha256 = hash_stream(self.file, check_stop)
            try:
                self.zip = zipfile.ZipFile(self.file)
            except _UNREADABLE as e:
                raise NoRecord(f"This isn't a ZIP that can be opened, so its files can't be checked: {_plain(e)}") from e
            self._list()
        except BaseException:
            self.file.close()
            raise

    def _state(self) -> tuple:
        info = os.fstat(self.file.fileno())
        return info.st_size, info.st_mtime_ns, info.st_ctime_ns

    def _list(self) -> None:
        entries = [i for i in self.zip.infolist() if not i.is_dir()]
        lists = sorted((i.filename for i in entries if i.filename.rpartition("/")[2] == SUMS), key=lambda n: n.count("/"))
        self.prefix = lists[0][:-len(SUMS)] if lists else ""
        self.entries: dict[str, zipfile.ZipInfo] = {}
        self.twice = []
        for i in entries:
            name = i.filename.removeprefix(self.prefix) if i.filename.startswith(self.prefix) else f"../{i.filename}"
            if name in self.entries:
                self.twice.append(name)
            self.entries[name] = i
        self.files = {n: (i.external_attr >> 16) & 0o170000 not in (0, 0o100000) for n, i in self.entries.items()}

    def open(self, name: str) -> IO[bytes]:
        return self.zip.open(self.entries[name])

    def finish(self) -> None:
        try:
            if self._state() == self.state and os.path.samestat(os.stat(longpath(self.path)), os.fstat(self.file.fileno())):
                return
            # Something happened to it, but perhaps not to its content.
            with open(longpath(self.path), "rb") as fh:
                same = hash_stream(fh, self.check_stop) == self.package_sha256
        except OSError:
            same = False
        if not same:
            raise ChangedMeanwhile(f"{self.path.name} was changed or replaced while it was being checked, so there is no result. Wait until no other "
                           "program works with it, such as one that syncs this folder, and check it again")

    def close(self) -> None:
        self.zip.close()
        self.file.close()


# What reading a damaged, protected or unusual file or ZIP can raise.
_UNREADABLE = (OSError, zipfile.BadZipFile, zipfile.LargeZipFile, zlib.error, lzma.LZMAError, NotImplementedError, RuntimeError, EOFError, ValueError)


def _plain(e: Exception) -> str:
    if isinstance(e, PermissionError):
        return "this computer doesn't allow Unbubble to read it"
    if isinstance(e, NotImplementedError):
        return "it is packed in a way that Unbubble doesn't know"
    if isinstance(e, RuntimeError) and "password" in str(e):
        return "it is locked with a password. Unpack it first, and check the folder"
    if isinstance(e, (zipfile.BadZipFile, zlib.error, lzma.LZMAError, EOFError)):
        return f"it is damaged ({e or type(e).__name__})"
    return str(e) or type(e).__name__


def _read(fh: IO[bytes], name: str) -> bytes:
    raw = fh.read(MAX_LIST + 1)
    if len(raw) > MAX_LIST:
        raise ValueError(f"{name} is larger than {MAX_LIST >> 20} MB, which no list of an export is")
    return raw


def verify(path: Path, expect: Optional[str] = None, progress: Progress = lambda f, s: None,
           check_stop: Callable[[], None] = lambda: None) -> Verification:
    """Compare an export folder, or an evidence ZIP, with the hashes recorded in it. `expect` is the
    hash of `SHA256SUMS.txt` or of the ZIP that somebody noted when the export was made. `check_stop`
    raises something when the answer isn't wanted any more."""
    path = Path(path)
    if expect is not None:
        expect = "".join(expect.split()).lower()
        if not re.fullmatch(r"[0-9a-f]{64}", expect):
            raise OptionsError("must be a SHA-256 hash: 64 digits, 0 to 9 and a to f", "expect")
    if path.name == SUMS:
        path = path.parent
    try:
        mode = os.stat(longpath(path)).st_mode
    except OSError as e:
        raise NoRecord(f"There is nothing at {path}" if isinstance(e, FileNotFoundError) else f"{path} can't be read: {_plain(e)}") from e
    if not stat.S_ISDIR(mode) and not stat.S_ISREG(mode):
        raise NoRecord(f"{path} is neither a folder nor a file")
    try:
        source = _Folder(path) if stat.S_ISDIR(mode) else _Zip(path, check_stop)
    except OSError as e:
        raise NoRecord(f"{path} can't be read: {_plain(e)}") from e
    with closing(source):
        found = _verify(source, path, expect, progress, check_stop)
        source.finish()
        return found


def _verify(source: Any, path: Path, expect: Optional[str], progress: Progress, check_stop: Callable[[], None]) -> Verification:
    if SUMS not in source.files or source.files[SUMS]:
        raise NoRecord(f"There is no {SUMS} here, so there is nothing to check against. Choose the export folder itself")
    try:
        with source.open(SUMS) as fh:
            raw = _read(fh, SUMS)
    except _UNREADABLE as e:
        raise NoRecord(f"{SUMS} can't be read: {_plain(e)}") from e
    listed, bad = parse_sums(raw.decode("utf-8", "replace"))
    out = Verification(str(path), len(listed), record_sha256=hashlib.sha256(raw).hexdigest(), package_sha256=source.package_sha256)
    out.record_problems += [f"A line of {SUMS} can't be used: {line}" for line in bad]
    out.record_problems += [f"The ZIP has this file twice: {name}" for name in source.twice]
    if not listed:
        out.record_problems.append(f"{SUMS} doesn't list any file")
    if expect:
        out.expected = expect
        out.fits = "list" if expect == out.record_sha256 else "package" if expect == out.package_sha256 else "neither"
    if source.package_sha256:
        _check_package_hash(path, out)

    here: dict[str, str] = {}
    extra = []
    for name in source.files:
        if name == SUMS:
            continue
        extra.append(name) if _key(name) in here else here.setdefault(_key(name), name)

    def hashed(name: str, keep: Optional[bytearray] = None) -> tuple[Optional[str], str]:
        if source.files[name]:
            return None, "it is now a link or something else that isn't a file"
        try:
            with source.open(name) as fh:
                return hash_stream(fh, check_stop, keep), ""
        except _UNREADABLE as e:
            return None, f"it can't be read: {_plain(e)}"

    names = {_key(n) for n in {*listed, *source.files}}
    names |= {n[:i] for n in names for i, c in enumerate(n) if c == "/"}  # and the folders they are in

    def is_system_file(name: str) -> bool:
        folder, slash, last = name.rpartition("/")
        if source.files[name]:
            return False
        if last.lower() in _SYSTEM_FILES:
            return True
        # When a Mac makes a ZIP, these come into a folder of their own instead of beside the file.
        folder = folder.removeprefix("../__MACOSX/").removeprefix(source.prefix.rstrip("/")).lstrip("/") if folder.startswith("../__MACOSX/") else folder
        if not last.startswith("._") or _key(f"{folder}/{last[2:]}" if folder else last[2:]) not in names:
            return False
        try:
            with source.open(name) as fh:
                return fh.read(4) == _APPLE_DOUBLE
        except _UNREADABLE:
            return False

    manifest = bytearray()
    manifest_seen = False
    for n, (name, wanted) in enumerate(listed.items()):
        if n % 20 == 0:
            progress(n / len(listed), f"Checking files ({n:,} of {len(listed):,})")
        actual = here.pop(_key(name), None)
        if actual is None:
            out.missing.append(name)
            continue
        found, why = hashed(actual, manifest if name == MANIFEST else None)
        if found == wanted:
            out.matching += 1
        else:
            out.changed.append({"path": name, "reason": why or "its content isn't the same"})
        if name == MANIFEST and found:
            manifest_seen = True

    # A file that isn't in the list, with the content of one that is gone, was renamed or moved.
    by_hash: dict[str, list[str]] = {}
    for name in out.missing:
        by_hash.setdefault(listed[name], []).append(name)
    for name in sorted([*here.values(), *extra]):
        found = hashed(name)[0] if by_hash else None
        if found and by_hash.get(found):
            old = by_hash[found].pop(0)
            out.missing.remove(old)
            out.renamed.append({"from": old, "to": name})
        elif is_system_file(name):
            out.system_files.append(name)
        else:
            out.added.append(name)
    if MANIFEST not in listed:
        out.record_problems.append(f"{MANIFEST}, the second copy of the hashes, isn't in the list. Every export with a record has one")
    if manifest_seen:
        _compare_manifest(manifest, listed, out)
    progress(1.0, "Checked")
    return out


def _compare_manifest(raw: bytearray, listed: dict[str, str], out: Verification) -> None:
    """The hashes are written down twice. If the two disagree, somebody changed one of them."""
    try:
        if len(raw) > MAX_LIST:
            raise ValueError("no manifest is that large")
        files = json.loads(raw)["files"]
        if not isinstance(files, list):
            raise ValueError("not a list")
    except (*_UNREADABLE, KeyError, TypeError):
        out.record_problems.append(f"{MANIFEST} can't be read, so the two lists of hashes can't be compared")
        return
    second: dict[str, str] = {}
    bad = 0
    for f in files:
        if not isinstance(f, dict) or not isinstance(f.get("path"), str) or not isinstance(f.get("sha256"), str) or f["path"] in second:
            bad += 1
        else:
            second[f["path"]] = f["sha256"]
    if bad:
        out.record_problems.append(f"{MANIFEST} has {counted(bad, 'item')} that can't be used: without a path or a hash, or naming a file again")
    differ = [p for p in sorted({*second, *listed} - {MANIFEST}) if second.get(p) != listed.get(p)]
    out.record_problems += [f"{SUMS} and {MANIFEST} don't agree about this file: {p}" for p in differ[:100]]
    if len(differ) > 100:
        out.record_problems.append(f"and about {len(differ) - 100:,} more")


def _check_package_hash(path: Path, out: Verification) -> None:
    side = path.with_name(path.name + ".sha256")
    if not os.path.isfile(longpath(side)):
        return
    try:
        with open(longpath(side), "rb") as fh:
            noted, bad = parse_sums(fh.read(1 << 16).decode("utf-8", "replace"))
    except OSError as e:
        out.record_problems.append(f"{side.name} can't be read: {_plain(e)}")
        return
    if bad or list(noted.values()) != [out.package_sha256]:
        out.record_problems.append(f"The ZIP isn't the one whose hash is in {side.name}")
