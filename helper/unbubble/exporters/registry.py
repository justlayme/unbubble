"""How an exporter joins the app: a module in this folder that calls `register`.

    @dataclass(frozen=True)
    class Settings(Block):
        separator: str = option("tab", "Between the fields", choices=("tab", "comma"))

    def write(ctx: ExportContext, settings: Settings, progress) -> None: ...

    register(Exporter("txt", "Plain text", write, Settings, detail="...", per_conversation=("Text", ".txt")))

Nothing else has to be edited: the module is found by itself, its name becomes a format, and its
settings appear in `ExportOptions`, over RPC and on the command line (`--set txt.separator=comma`).

What an exporter must do:
  - read messages only through `ctx.archive` and `ctx.threads`. Both already hold the selection.
  - write each conversation inside `with ctx.conversation(thread, name, undo):`, so that one failure
    is reported and doesn't stop the rest, and move finished files into place with `ctx.place`.
  - show times with `ctx.clock` and name its zone, and show `ctx.filter_lines()` and, for each
    conversation, `ctx.excerpt(thread)` when they aren't empty.
  - use the words in `describe.py` for anything unusual about a message.
"""

from __future__ import annotations

import functools
import importlib
import pkgutil
from dataclasses import dataclass
from typing import Callable, Optional

from ..settings import Block


@dataclass(frozen=True)
class NoSettings(Block):
    """For an exporter with nothing to choose."""


@dataclass(frozen=True)
class Exporter:
    name: str
    label: str
    write: Optional[Callable]  # (ctx, settings, progress); None while it is being built, and then it can't be chosen
    settings: type[Block] = NoSettings
    detail: str = ""  # a sentence for the person choosing
    order: int = 50  # smaller ones are written first; the cheap formats come before the slow ones
    # (folder, suffix) if it writes one file per conversation there; the files are then counted
    # afterwards. A function of the settings when it depends on them; it gives None for "not so".
    per_conversation: tuple[str, str] | Callable[[Block], Optional[tuple[str, str]]] | None = None
    # (ctx, settings, thread, attachment row) -> words to put before the names of the copied files
    attachment_prefix: Optional[Callable] = None
    # Whether it writes messages. The report says when a format has fewer of them than were chosen.
    has_messages: bool = True
    # Runs after everything else, Export report.txt included, so that it can describe the finished
    # files (hashes, signatures). It can't be the only format.
    needs_others: bool = False
    # (settings) -> None: raises an OptionsError for what can only be found out by trying, such as a
    # certificate that a password doesn't open. Called before anything is written.
    prepare: Optional[Callable] = None

    def files_of(self, settings: Block) -> Optional[tuple[str, str]]:
        return self.per_conversation(settings) if callable(self.per_conversation) else self.per_conversation

    @property
    def available(self) -> bool:
        return self.write is not None


_REGISTRY: dict[str, Exporter] = {}


def register(exporter: Exporter) -> Exporter:
    known = _REGISTRY.get(exporter.name)
    if known and getattr(known.write, "__module__", "") != getattr(exporter.write, "__module__", ""):
        raise ValueError(f"There are two exporters called {exporter.name}")
    _REGISTRY[exporter.name] = exporter
    return exporter


@functools.lru_cache(maxsize=1)
def _load() -> None:
    package = __package__
    for module in pkgutil.iter_modules(importlib.import_module(package).__path__):
        importlib.import_module(f"{package}.{module.name}")


def exporters() -> dict[str, Exporter]:
    """Every exporter by name, in the order in which they are written."""
    _load()
    return dict(sorted(_REGISTRY.items(), key=lambda x: (x[1].needs_others, x[1].order, x[0])))
