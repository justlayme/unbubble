"""Excel workbook. The settings are agreed; the writer is still to come, so the format can't be chosen yet."""

from __future__ import annotations

from dataclasses import dataclass

from ..settings import Block, option
from .registry import Exporter, register


@dataclass(frozen=True)
class Settings(Block):
    sheets: str = option("one", "All messages on one sheet, or a sheet for each conversation", choices=("one", "per_conversation"))
    pictures: bool = option(False, "Show small pictures of the photos in the cells")


register(Exporter("xlsx", "Excel workbook", None, Settings, order=45,
                  detail="Sheets for messages, conversations, people and attachments."))
