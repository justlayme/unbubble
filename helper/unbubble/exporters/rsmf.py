"""Relativity Short Message Format. The settings are agreed; the writer is still to come, so the
format can't be chosen yet."""

from __future__ import annotations

from dataclasses import dataclass

from ..settings import Block, option
from .registry import Exporter, register


@dataclass(frozen=True)
class Settings(Block):
    split: str = option("day", "How much of a conversation goes in one file, in the export's time zone",
                        choices=("day", "week", "month", "conversation"))
    custodian: str = option("", "The person whose phone this is, for the review system")


register(Exporter("rsmf", "RSMF for e-discovery", None, Settings, order=60,
                  detail="For review systems that read Relativity's short message format."))
