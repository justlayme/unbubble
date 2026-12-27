"""Typed settings that refuse what they don't understand.

A `Block` is a frozen dataclass whose fields are checked when it is made, wherever the values came
from: the app, the command line, a saved file or code. An unknown name or a bad value is an
`OptionsError` that says which setting it was, never something quietly ignored.

    @dataclass(frozen=True)
    class Settings(Block):
        page_size: str = option("letter", "Paper size", choices=("letter", "a4", "legal"))
        start_page: int = option(1, "Number of the first page", min=1)

Fields can be bool, int, float, str, another Block, `tuple[X, ...]` of those, and `X | None`.
"""

from __future__ import annotations

import collections.abc
import dataclasses
import functools
import sys
import types
import typing
from typing import Any, Optional


class OptionsError(ValueError):
    """An option that isn't valid. `where` is its name, e.g. "settings.pdf.page_size"."""

    def __init__(self, message: str, where: str = "") -> None:
        super().__init__(f"{where}: {message}" if where else message)
        self.message, self.where = message, where

    def inside(self, outer: str) -> "OptionsError":
        return type(self)(self.message, f"{outer}.{self.where}" if self.where else outer)


def option(default: Any, help: str, *, choices: Optional[tuple] = None, min: Any = None, max: Any = None,
           secret: bool = False) -> Any:
    """A field of a Block. `choices` applies to every item of a list. A `secret` (a password) is
    left out of everything that is written down."""
    return dataclasses.field(default=default, repr=not secret, metadata={
        "help": help, "choices": choices, "min": min, "max": max, "secret": secret})


@functools.lru_cache(maxsize=None)
def _hints(cls: type) -> dict[str, Any]:
    return typing.get_type_hints(cls)


def _variants(hint: Any) -> tuple:
    return typing.get_args(hint) if typing.get_origin(hint) in (typing.Union, types.UnionType) else (hint,)


_NAMES = {bool: "true or false", int: "a whole number", float: "a number", str: "text"}


def _type_name(hint: Any) -> str:
    if typing.get_origin(hint) is tuple:
        return "a list"
    if typing.get_origin(hint) is collections.abc.Mapping:
        return "a group of settings"
    return _NAMES.get(hint, "a group of settings")


def _fit(value: Any, hint: Any, meta: typing.Mapping) -> Any:
    """`value` as the type of the field, or an OptionsError. Nothing is converted that could change
    its meaning: "5" is not 5, and true is not 1."""
    variants = _variants(hint)
    if value is None:
        if type(None) in variants:
            return None
    for kind in variants:
        if typing.get_origin(kind) is tuple and isinstance(value, (list, tuple, set, frozenset)):
            items = sorted(value) if isinstance(value, (set, frozenset)) else value
            item = typing.get_args(kind)[0]
            return tuple(dict.fromkeys(_fit(v, item, meta) for v in items))
        if typing.get_origin(kind) is collections.abc.Mapping:
            if isinstance(value, collections.abc.Mapping):
                return value  # the class that has such a field checks what is in it
        elif isinstance(kind, type) and issubclass(kind, Block):
            if isinstance(value, kind):
                return value
            if isinstance(value, dict):
                return kind.from_dict(value)
        elif kind is float:
            if type(value) in (int, float) and abs(value) <= sys.float_info.max:  # not infinite, not "not a number"
                return _in_range(float(value), meta)
        elif type(value) is kind:
            if kind is str and any("\ud800" <= c <= "\udfff" for c in value):  # it couldn't be written to any file
                raise OptionsError("has half of a character in it. Type the text again")
            return _in_range(value, meta)
    wanted = " or ".join(dict.fromkeys(_type_name(k) for k in variants if k is not type(None)))
    raise OptionsError(f"must be {wanted}" + ("" if meta.get("secret") else f", not {value!r}"))


def _in_range(value: Any, meta: typing.Mapping) -> Any:
    choices, low, high = meta.get("choices"), meta.get("min"), meta.get("max")
    if choices and value not in choices:
        raise OptionsError(f"must be one of {', '.join(map(str, choices))}, not {value!r}")
    if not isinstance(value, str) and ((low is not None and value < low) or (high is not None and value > high)):
        bounds = " and ".join(x for x in (f"at least {low}" if low is not None else "", f"at most {high}" if high is not None else "") if x)
        raise OptionsError(f"must be {bounds}, not {value}")
    return value


@dataclasses.dataclass(frozen=True)
class Block:
    """See the module's description. `check` is for rules between fields."""

    _error = OptionsError  # what a bad value raises (not a field: it has no annotation)

    def __post_init__(self) -> None:
        for f in dataclasses.fields(self):
            try:
                object.__setattr__(self, f.name, _fit(getattr(self, f.name), _hints(type(self))[f.name], f.metadata))
            except OptionsError as e:
                # A more precise kind of error, from a Block inside this one, stays what it is.
                raise (self._error(e.message, e.where) if type(e) is OptionsError else e).inside(f.name) from None
        self.check()

    def check(self) -> None:
        """Raise an OptionsError if the values don't go together."""

    @classmethod
    def from_dict(cls, data: Any) -> Any:
        """Settings that are absent keep their default."""
        if not isinstance(data, dict):
            raise cls._error(f"must be a group of settings, not {data!r}")
        known = {f.name for f in dataclasses.fields(cls)}
        unknown = [k for k in data if k not in known]
        if unknown:
            raise cls._error(f"there is no setting called this. There is: {', '.join(sorted(known)) or 'none'}", str(unknown[0]))
        return cls(**data)

    def to_dict(self, secrets: bool = True) -> dict:
        """Plain values that `from_dict` reads back. Without `secrets` for anything written into an export."""
        out = {}
        for f in dataclasses.fields(self):
            value = getattr(self, f.name)
            if f.metadata.get("secret") and not secrets:
                continue
            out[f.name] = (value.to_dict(secrets) if isinstance(value, Block) else list(value) if isinstance(value, tuple)
                           else dict(value) if isinstance(value, collections.abc.Mapping) else value)
        return out

    @classmethod
    def describe(cls) -> list[dict]:
        """Every setting with its type, default and limits, for a form or a help text."""
        out = []
        for f in dataclasses.fields(cls):
            variants = _variants(_hints(cls)[f.name])
            kinds = [k for k in variants if k is not type(None)]
            many = typing.get_origin(kinds[0]) is tuple
            item = _variants(typing.get_args(kinds[0])[0])[0] if many else kinds[0]
            default = f.default if f.default is not dataclasses.MISSING else None
            out.append({"name": f.name, "type": getattr(item, "__name__", "str"), "list": many,
                        "optional": type(None) in variants, "default": list(default) if isinstance(default, tuple) else default,
                        "choices": list(f.metadata["choices"]) if f.metadata.get("choices") else None,
                        "min": f.metadata.get("min"), "max": f.metadata.get("max"),
                        "secret": bool(f.metadata.get("secret")), "help": f.metadata.get("help", "")})
        return out

    @classmethod
    def read_text(cls, name: str, text: str) -> Any:
        """The value of one setting as typed on a command line; checked when the Block is made."""
        if name not in {f.name for f in dataclasses.fields(cls)}:
            cls.from_dict({name: text})  # raises, naming the settings there are
        variants = _variants(_hints(cls)[name])
        if type(None) in variants and text.strip().lower() in ("", "none"):
            return None

        def one(kind: Any, value: str) -> Any:
            for k in _variants(kind):
                if k is bool:
                    if value.strip().lower() in ("true", "yes", "on", "1", "false", "no", "off", "0"):
                        return value.strip().lower() in ("true", "yes", "on", "1")
                elif k in (int, float):
                    try:
                        return k(value)
                    except ValueError:
                        continue
                elif k is str:
                    return value
            raise cls._error(f"must be {_type_name(_variants(kind)[0])}, not {value!r}", name)

        kind = next(k for k in variants if k is not type(None))
        if typing.get_origin(kind) is tuple:
            return tuple(one(typing.get_args(kind)[0], v.strip()) for v in text.split(",") if v.strip())
        return one(kind, text)
