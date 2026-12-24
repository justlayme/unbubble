"""A record of the finished export: hashes of its files and what is known about the source. The
settings are agreed; the writer is still to come, so it can't be chosen yet.

It must only say what was measured. A hash shows whether a file changed after the record was made; it
doesn't show who made it, or that a court will accept it.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..settings import Block, option
from .registry import Exporter, register


@dataclass(frozen=True)
class Settings(Block):
    prepared_by: str = option("", "Name to put on the record, as given")
    reference: str = option("", "Case or matter number to put on the record, as given")
    note: str = option("", "A remark to put on the record, as given")


register(Exporter("evidence", "Evidence record", None, Settings, order=90, needs_others=True,
                  detail="SHA-256 of every file in the export, and how it was made."))
