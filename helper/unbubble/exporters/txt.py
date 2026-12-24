"""Plain text. The settings are agreed; the writer is still to come, so the format can't be chosen yet."""

from __future__ import annotations

from dataclasses import dataclass

from ..settings import Block, option
from .registry import Exporter, register

FIELDS = ("time", "sender", "address", "service", "status", "subject", "text", "attachments", "reply", "reactions", "notes", "id")


@dataclass(frozen=True)
class Settings(Block):
    files: str = option("per_conversation", "One file for each conversation, or one for all", choices=("per_conversation", "one"))
    fields: tuple[str, ...] = option(("time", "sender", "subject", "text", "attachments", "reply", "reactions", "notes"),
                                     "What to write about each message", choices=FIELDS)


register(Exporter("txt", "Plain text", None, Settings, order=35, detail="Readable in any program, now and later."))
