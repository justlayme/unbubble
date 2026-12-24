"""The list of hashes in an export, and checking files against it.

`SHA256SUMS.txt` is in the format of `sha256sum`, so nobody needs this app to check an export:

    <64 hexadecimal digits><two spaces><path from the export folder, with />

`verify` finds more than `sha256sum -c` does: files that were added, renamed or are missing, and
whether the list agrees with its copy in `Evidence/manifest.json`. It reads a folder, or the ZIP
without unpacking it. A match shows that the files are the ones the list was made from. It can't
show who made the list, so whoever kept the hash of the list itself should compare that (`expect`).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata
import zipfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import IO, Any, Callable, Iterable, Optional

from .settings import OptionsError
from .windows_support import longpath

SUMS = "SHA256SUMS.txt"
MANIFEST = "Evidence/manifest.json"
Progress = Callable[[float, str], None]

# Files that computers put into folders by themselves. They are named in the result, but aren't a difference.
_SYSTEM_FILES = {".ds_store", "thumbs.db", "desktop.ini", ".localized"}


class NoRecord(ValueError):
    """There is nothing here to check against."""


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


def hash_stream(fh: IO[bytes]) -> str:
    digest = hashlib.sha256()
    while chunk := fh.read(1 << 20):
        digest.update(chunk)
    return digest.hexdigest()


def list_files(root: Path) -> dict[str, bool]:
    """Every file below `root` as {path with /: whether it is a link}. Links aren't followed: what
    they lead to isn't in the folder."""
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
                    out[path] = e.is_symlink() or junction
    return dict(sorted(out.items()))


def hash_files(root: Path, names: Iterable[str], progress: Callable[[int, int], None] = lambda n, of: None) -> dict[str, tuple[str, int]]:
    """{path: (SHA-256, size)}"""
    from .provenance import hash_file

    names, out = list(names), {}
    with ThreadPoolExecutor(4) as pool:
        for n, (name, found) in enumerate(zip(names, pool.map(lambda x: hash_file(longpath(root / x)), names)), start=1):
            out[name] = found
            if n % 50 == 0:
                progress(n, len(names))
    return out


# ---- the ZIP ------------------------------------------------------------------------------------

_PACKED = re.compile(r"\.(jpe?g|png|gif|heic|heif|webp|mp4|mov|m4v|m4a|mp3|amr|caf|3gp|zip|docx|xlsx|pptx|pdf)$", re.I)


def write_package(root: Path, sums: dict[str, str], progress: Callable[[int, int], None] = lambda n, of: None) -> tuple[Path, str]:
    """The whole export as one ZIP next to its folder, and the ZIP's own hash in a file beside it.
    Every file is hashed again on its way in, so what is in the ZIP is what the list says."""
    final = _free_name(root)
    partial = final.with_name(final.name + ".part")
    try:
        with zipfile.ZipFile(longpath(partial), "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as package:
            for n, (name, wanted) in enumerate(sums.items(), start=1):
                source = longpath(root / name)
                info = zipfile.ZipInfo.from_file(source, f"{root.name}/{name}", strict_timestamps=False)
                info.compress_type = zipfile.ZIP_STORED if _PACKED.search(name) else zipfile.ZIP_DEFLATED
                digest = hashlib.sha256()
                with open(source, "rb") as src, package.open(info, "w", force_zip64=info.file_size > 1 << 30) as out:
                    while chunk := src.read(1 << 20):
                        digest.update(chunk)
                        out.write(chunk)
                if digest.hexdigest() != wanted:
                    raise OSError(f"{name} changed while the ZIP was being made")
                if n % 50 == 0:
                    progress(n, len(sums))
        with open(longpath(partial), "rb") as fh:
            sha = hash_stream(fh)
        os.replace(longpath(partial), longpath(final))
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    side = final.with_name(final.name + ".sha256")
    with open(longpath(side), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(format_line(sha, final.name))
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
    as_expected: Optional[bool] = None

    @property
    def ok(self) -> bool:
        return not (self.changed or self.missing or self.added or self.renamed or self.record_problems) and self.as_expected is not False

    def to_dict(self) -> dict:
        return {"ok": self.ok, **asdict(self)}


def _key(name: str) -> str:
    """Copying to another disk can encode an accent differently. That isn't another name."""
    return unicodedata.normalize("NFC", name)


class _Folder:
    def __init__(self, root: Path) -> None:
        self.root, self.files, self.twice = root, list_files(root), []
        self.package_sha256 = None

    def open(self, name: str) -> IO[bytes]:
        return open(longpath(self.root / name), "rb")

    def close(self) -> None:
        pass


class _Zip:
    """The files in an evidence ZIP, named from the export folder inside it."""

    def __init__(self, path: Path) -> None:
        with open(path, "rb") as fh:
            self.package_sha256 = hash_stream(fh)
        try:
            self.zip = zipfile.ZipFile(path)
        except (zipfile.BadZipFile, NotImplementedError) as e:
            raise NoRecord(f"This ZIP can't be opened, so its files can't be checked: {e}") from e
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
        self.files = {n: (i.external_attr >> 16) & 0o170000 == 0o120000 for n, i in self.entries.items()}

    def open(self, name: str) -> IO[bytes]:
        return self.zip.open(self.entries[name])

    def close(self) -> None:
        self.zip.close()


def verify(path: Path, expect: Optional[str] = None, progress: Progress = lambda f, s: None) -> Verification:
    """Compare an export folder, or an evidence ZIP, with the hashes recorded in it. `expect` is the
    hash of `SHA256SUMS.txt` or of the ZIP that somebody noted when the export was made."""
    path = Path(path)
    if expect is not None:
        expect = "".join(expect.split()).lower()
        if not re.fullmatch(r"[0-9a-f]{64}", expect):
            raise OptionsError("must be a SHA-256 hash: 64 digits, 0 to 9 and a to f", "expect")
    if path.name == SUMS:
        path = path.parent
    if not path.exists():
        raise NoRecord(f"There is nothing at {path}")
    with closing(_Folder(path) if path.is_dir() else _Zip(path)) as source:
        return _verify(source, path, expect, progress)


def _verify(source: Any, path: Path, expect: Optional[str], progress: Progress) -> Verification:
    if SUMS not in source.files or source.files[SUMS]:
        raise NoRecord(f"There is no {SUMS} here, so there is nothing to check against. Choose the export folder itself")
    try:
        with source.open(SUMS) as fh:
            raw = fh.read()
        listed, bad = parse_sums(raw.decode("utf-8", "replace"))
    except (OSError, zipfile.BadZipFile) as e:
        raise NoRecord(f"{SUMS} can't be read: {e}") from e
    out = Verification(str(path), len(listed), record_sha256=hashlib.sha256(raw).hexdigest(), package_sha256=source.package_sha256)
    out.record_problems += [f"A line of {SUMS} can't be used: {line}" for line in bad]
    out.record_problems += [f"The ZIP has this file twice: {name}" for name in source.twice]
    if not listed:
        out.record_problems.append(f"{SUMS} doesn't list any file")
    if expect:
        out.expected, out.as_expected = expect, expect in (out.record_sha256, out.package_sha256)
    if source.package_sha256:
        _check_package_hash(path, out)

    here: dict[str, str] = {}
    extra = []
    for name in source.files:
        if name == SUMS:
            continue
        extra.append(name) if _key(name) in here else here.setdefault(_key(name), name)

    def hashed(name: str) -> tuple[Optional[str], str]:
        if source.files[name]:
            return None, "it is now a link to another file"
        try:
            with source.open(name) as fh:
                return hash_stream(fh), ""
        except (OSError, zipfile.BadZipFile, zipfile.LargeZipFile, NotImplementedError, RuntimeError, EOFError, ValueError) as e:
            return None, f"it can't be read: {e}"
        except Exception as e:  # zlib.error and the like: damaged content in a ZIP
            return None, f"it can't be read: {type(e).__name__}: {e}"

    manifest_seen = None
    for n, (name, wanted) in enumerate(listed.items()):
        if n % 20 == 0:
            progress(n / len(listed), f"Checking files ({n:,} of {len(listed):,})")
        actual = here.pop(_key(name), None)
        if actual is None:
            out.missing.append(name)
            continue
        found, why = hashed(actual)
        if found == wanted:
            out.matching += 1
        else:
            out.changed.append({"path": name, "reason": why or "its content isn't the same"})
        if name == MANIFEST and found:
            manifest_seen = actual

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
        elif (last := name.rpartition("/")[2].lower()) in _SYSTEM_FILES or last.startswith("._"):
            out.system_files.append(name)
        else:
            out.added.append(name)
    if manifest_seen:
        _compare_manifest(source, manifest_seen, listed, out)
    progress(1.0, "Checked")
    return out


def _compare_manifest(source: Any, name: str, listed: dict[str, str], out: Verification) -> None:
    """The hashes are written down twice. If the two disagree, somebody changed one of them."""
    try:
        with source.open(name) as fh:
            second = {f["path"]: f["sha256"] for f in json.loads(fh.read())["files"]}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        out.record_problems.append(f"{MANIFEST} can't be read, so the two lists of hashes can't be compared")
        return
    differ = [p for p in sorted({*second, *listed} - {MANIFEST}) if second.get(p) != listed.get(p)]
    out.record_problems += [f"{SUMS} and {MANIFEST} don't agree about this file: {p}" for p in differ[:100]]
    if len(differ) > 100:
        out.record_problems.append(f"and about {len(differ) - 100:,} more")


def _check_package_hash(path: Path, out: Verification) -> None:
    side = path.with_name(path.name + ".sha256")
    if not side.is_file():
        return
    noted, bad = parse_sums(side.read_text(encoding="utf-8", errors="replace"))
    if bad or list(noted.values()) != [out.package_sha256]:
        out.record_problems.append(f"The ZIP isn't the one whose hash is in {side.name}")
