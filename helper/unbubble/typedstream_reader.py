"""A small, dependency-free reader for the NeXTSTEP `typedstream` blobs Messages stores.

`typedstream_text` only needs the string. This module also recovers *structure*: which run of
characters belongs to which message part (`__kIMMessagePartAttributeName`), and which part is an
attachment. Edits, unsends and replies all point at parts, so the archive needs them.

Format notes: integers are one signed byte unless prefixed (0x81 = int16, 0x82 = int32); 0x84 starts
a new object, class or shared string, 0x85 is nil and 0x86 ends an object. Anything from 0x92 up is a
back reference. Strings and objects are numbered in two separate tables.
"""

from __future__ import annotations

import re
import struct
from dataclasses import dataclass, field
from typing import Any, Optional

_INT16, _INT32, _FLOAT, _NEW, _NIL, _END = 0x81, 0x82, 0x83, 0x84, 0x85, 0x86
_FIRST_REFERENCE = -110
_INTEGER_TYPES = frozenset("sSiIlLqQ")
_MAX_DEPTH = 64
_ARRAY = re.compile(r"^\[(\d+)(.+)\]$", re.S)

PART_ATTRIBUTE = "__kIMMessagePartAttributeName"
ATTACHMENT_ATTRIBUTE = "__kIMFileTransferGUIDAttributeName"


class TypedStreamError(ValueError):
    pass


@dataclass
class StreamClass:
    name: str
    superclass: Optional["StreamClass"] = None

    def is_a(self, name: str) -> bool:
        return any(c.name == name for c in self.chain())

    def chain(self) -> list["StreamClass"]:
        """This class and its superclasses. Ends even if a class were its own superclass."""
        out: list[StreamClass] = []
        c: Optional[StreamClass] = self
        while c is not None and len(out) <= _MAX_DEPTH:
            out.append(c)
            c = c.superclass
        return out


@dataclass
class StreamObject:
    cls: Optional[StreamClass] = None
    contents: list[tuple[str, list[Any]]] = field(default_factory=list)

    def is_a(self, name: str) -> bool:
        return self.cls is not None and self.cls.is_a(name)


@dataclass
class TextRun:
    part: Optional[int]
    text: str
    attachment_guid: Optional[str] = None


class _Reader:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.pos = 0
        self.strings: list[bytes] = []
        self.objects: list[Any] = []
        # A damaged type can ask for any number of values that take up no bytes. No real body has
        # anywhere near this many.
        self.values_left = 4 * len(data) + 16

    def take(self, n: int) -> bytes:
        if n < 0 or self.pos + n > len(self.data):
            raise TypedStreamError("unexpected end of data")
        chunk = self.data[self.pos:self.pos + n]
        self.pos += n
        return chunk

    def peek(self) -> int:
        if self.pos >= len(self.data):
            raise TypedStreamError("unexpected end of data")
        return self.data[self.pos]

    def integer(self, signed: bool = True) -> int:
        head = self.take(1)[0]
        if head == _INT16:
            return int.from_bytes(self.take(2), "little", signed=signed)
        if head == _INT32:
            return int.from_bytes(self.take(4), "little", signed=signed)
        if 0x83 <= head <= 0x91:
            raise TypedStreamError(f"unexpected tag 0x{head:02x} where a number was expected")
        return head - 256 if signed and head > 127 else head

    def header(self) -> None:
        if self.take(1)[0] != 4 or self.take(self.integer(False)) != b"streamtyped":
            raise TypedStreamError("not a little-endian typedstream")
        self.integer(False)  # system version

    def reference(self, table: list) -> Any:
        index = self.integer() - _FIRST_REFERENCE
        if not 0 <= index < len(table):
            raise TypedStreamError("reference to something that was never defined")
        return table[index]

    def shared_string(self) -> Optional[bytes]:
        head = self.peek()
        if head == _NIL:
            self.pos += 1
            return None
        if head == _NEW:
            self.pos += 1
            value = self.take(self.integer(False))
            self.strings.append(value)
            return value
        return self.reference(self.strings)

    def c_string(self) -> Optional[bytes]:
        head = self.peek()
        if head == _NIL:
            self.pos += 1
            return None
        if head == _NEW:
            self.pos += 1
            value = self.shared_string()
            self.objects.append(value)
            return value
        return self.reference(self.objects)

    def cls(self, depth: int = 0) -> Optional[StreamClass]:
        if depth > _MAX_DEPTH:
            raise TypedStreamError("nested too deeply")
        head = self.peek()
        if head == _NIL:
            self.pos += 1
            return None
        if head == _NEW:
            self.pos += 1
            name = self.shared_string() or b""
            self.integer()  # class version
            out = StreamClass(name.decode("ascii", "replace"))
            self.objects.append(out)
            superclass = self.cls(depth + 1)
            # `out` can already be referred to while its superclass is read, so damaged data could
            # make a class its own ancestor.
            if superclass is not None and any(c is out for c in superclass.chain()):
                raise TypedStreamError("a class can't be its own superclass")
            out.superclass = superclass
            return out
        found = self.reference(self.objects)
        if not isinstance(found, StreamClass):
            raise TypedStreamError("expected a class")
        return found

    def object(self, depth: int) -> Any:
        if depth > _MAX_DEPTH:
            raise TypedStreamError("nested too deeply")
        head = self.peek()
        if head == _NIL:
            self.pos += 1
            return None
        if head != _NEW:
            return self.reference(self.objects)
        self.pos += 1
        out = StreamObject()
        self.objects.append(out)
        out.cls = self.cls(depth + 1)
        while self.peek() != _END:
            out.contents.append(self.group(depth + 1))
        self.pos += 1
        return out

    def group(self, depth: int = 0) -> tuple[str, list[Any]]:
        raw = self.shared_string()
        if raw is None:
            raise TypedStreamError("missing type")
        encoding = raw.decode("latin-1")
        return encoding, [self.value(t, depth) for t in _split_types(encoding)]

    def value(self, t: str, depth: int) -> Any:
        if depth > _MAX_DEPTH:
            raise TypedStreamError("nested too deeply")
        self.values_left -= 1
        if self.values_left < 0:
            raise TypedStreamError("more values than the data can hold")
        if t in _INTEGER_TYPES:
            return self.integer(signed=t.islower())
        if t in "cCB":
            byte = self.take(1)[0]
            return byte - 256 if t == "c" and byte > 127 else byte
        if t in "fd":
            if self.peek() != _FLOAT:
                return float(self.integer())
            self.pos += 1
            return struct.unpack("<f", self.take(4))[0] if t == "f" else struct.unpack("<d", self.take(8))[0]
        if t == "@":
            return self.object(depth)
        if t == "+":
            return self.take(self.integer(False))
        if t == "*":
            return self.c_string()
        if t in ":%":
            return self.shared_string()
        if t == "#":
            return self.cls(depth + 1)
        array = _ARRAY.match(t)
        if array:
            count, inner = int(array.group(1)), array.group(2)
            if inner in "cC":
                return self.take(count)
            if count > len(self.data) - self.pos:
                raise TypedStreamError("array longer than the data")
            return [self.value(inner, depth + 1) for _ in range(count)]
        if t.startswith("{"):
            return [self.value(x, depth + 1) for x in _split_types(t[1:-1].split("=", 1)[-1])]
        raise TypedStreamError(f"unsupported type {t!r}")


def _split_types(encoding: str) -> list[str]:
    out, i = [], 0
    while i < len(encoding):
        start = i
        if encoding[i] in "[{(":
            depth = 0
            while True:
                if i >= len(encoding):
                    raise TypedStreamError("unbalanced type")
                depth += {"[": 1, "{": 1, "(": 1, "]": -1, "}": -1, ")": -1}.get(encoding[i], 0)
                i += 1
                if depth == 0:
                    break
        else:
            i += 1
        out.append(encoding[start:i])
    return out


def _string(obj: Any) -> Optional[bytes]:
    if isinstance(obj, StreamObject) and obj.is_a("NSString"):
        for encoding, values in obj.contents:
            if encoding == "+":
                return values[0]
    return None


def _number(obj: Any) -> Optional[int]:
    if isinstance(obj, StreamObject) and obj.is_a("NSValue"):
        for encoding, values in reversed(obj.contents):
            if encoding != "*" and values and isinstance(values[0], (int, float)):
                return int(values[0])
    return None


def _dictionary(obj: Any) -> dict[str, Any]:
    if not (isinstance(obj, StreamObject) and obj.is_a("NSDictionary")):
        return {}
    items = [v for encoding, values in obj.contents if encoding == "@" for v in values]
    out = {}
    for key, value in zip(items[::2], items[1::2]):
        name = _string(key)
        if name is not None:
            out[name.decode("utf-8", "replace")] = value
    return out


def read_attributed_string(blob: bytes) -> tuple[bytes, list[TextRun]]:
    """The UTF-8 bytes of an archived NSAttributedString and its runs. Raises TypedStreamError."""
    reader = _Reader(bytes(blob))
    reader.header()
    encoding, values = reader.group()
    root = values[0] if encoding == "@" and values else None
    if not isinstance(root, StreamObject):
        raise TypedStreamError("no object")
    raw = _string(root)
    if raw is not None:
        return raw, []
    if not root.is_a("NSAttributedString") or not root.contents:
        raise TypedStreamError("not an attributed string")
    raw = _string(root.contents[0][1][0]) if root.contents[0][0] == "@" else None
    if raw is None:
        raise TypedStreamError("no text")

    # Each run is (attribute set number, length in UTF-16 units); a set is written out in full the
    # first time it is used and only by number after that.
    units = raw.decode("utf-8", "replace").encode("utf-16-le")
    attributes: dict[int, dict[str, Any]] = {}
    runs: list[TextRun] = []
    cursor = 0
    index = 1
    while index < len(root.contents):
        encoding, values = root.contents[index]
        index += 1
        if encoding != "iI":
            continue
        number, length = values
        if number not in attributes and index < len(root.contents) and root.contents[index][0] == "@":
            attributes[number] = _dictionary(root.contents[index][1][0])
            index += 1
        found = attributes.get(number, {})
        guid = _string(found.get(ATTACHMENT_ATTRIBUTE))
        runs.append(TextRun(_number(found.get(PART_ATTRIBUTE)),
                            units[cursor * 2:(cursor + length) * 2].decode("utf-16-le", "replace"),
                            guid.decode("utf-8", "replace") if guid else None))
        cursor += length
    if cursor * 2 != len(units):
        runs = []  # the runs don't cover the text, so don't trust them to divide it
    return raw, runs
