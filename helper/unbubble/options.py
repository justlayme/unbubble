"""Everything somebody can choose about an export, as one checked object.

The app, the command line and code all make the same `ExportOptions`; `to_dict` and `from_dict` turn
it into JSON and back. Each exporter brings its own block of settings (see `exporters/registry.py`):

    ExportOptions.from_dict({
        "formats": ["pdf", "csv"],
        "selection": {"threads": [4], "start": "2024-03-01", "end": "2024-03-31"},
        "time_zone": "America/Chicago", "clock": 24,
        "settings": {"pdf": {"page_size": "a4"}},
    })
"""

from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Mapping

from .clock import Clock, computer_zone, zone_name
from .exporters.registry import exporters
from .selection import Selection
from .settings import Block, OptionsError, option


@dataclass(frozen=True)
class ExportOptions(Block):
    formats: tuple[str, ...] = option(("html",), "What to write, by the name of the exporter")
    selection: Selection = option(Selection(), "Which messages")
    include_attachments: bool = option(True, "Save the original photos and files too")
    time_zone: str = field(default_factory=computer_zone, metadata={
        "help": "The time zone of every time shown and of the selection's dates, e.g. America/Chicago. The computer's if left out"})
    clock: int = option(12, "12 or 24 hour clock", choices=(12, 24))
    # One block for every exporter there is, chosen or not. Given as {name: block or dict}; what is absent has its defaults.
    settings: Mapping[str, Any] = field(default_factory=dict, metadata={"help": "The settings of each exporter, by its name"})

    def check(self) -> None:
        try:
            object.__setattr__(self, "time_zone", zone_name(self.time_zone))
        except OptionsError as e:
            raise e.inside("time_zone") from None
        known = exporters()
        if not self.formats:
            raise OptionsError("Choose at least one format", "formats")
        for name in self.formats:
            if name not in known:
                raise OptionsError(f"{name!r} isn't a format. There is: {', '.join(n for n, x in known.items() if x.available)}", "formats")
            if not known[name].available:
                raise OptionsError(f"{known[name].label} isn't available in this version", "formats")
        if all(known[name].needs_others for name in self.formats):
            raise OptionsError(f"{known[self.formats[0]].label} describes other formats: choose one of those too", "formats")
        settings = {}
        for name in self.settings:
            if name not in known:
                raise OptionsError(f"there are no settings called this. There is: {', '.join(known)}", f"settings.{name}")
        for name, exporter in known.items():
            given = self.settings.get(name)
            try:
                settings[name] = given if isinstance(given, exporter.settings) else exporter.settings.from_dict({} if given is None else given)
            except OptionsError as e:
                raise e.inside(f"settings.{name}") from None
        object.__setattr__(self, "settings", MappingProxyType(settings))

    def to_dict(self, secrets: bool = True) -> dict:
        return {**{k: v for k, v in super().to_dict(secrets).items() if k != "settings"},
                "settings": {name: block.to_dict(secrets) for name, block in self.settings.items()}}

    def make_clock(self) -> Clock:
        return Clock(self.time_zone, self.clock)


@dataclass(frozen=True)
class Purpose:
    """What somebody wants an export for, as a starting point: the app's cards and `--for`."""

    name: str
    label: str
    detail: str
    options: Mapping[str, Any]


PURPOSES = (
    Purpose("court", "For court", "A numbered transcript as PDF, the original photos and files, and a record with the hash of every file.",
            {"formats": ["pdf", "attachments", "evidence"], "settings": {"pdf": {"preset": "court"}}}),
    Purpose("keep", "Keep a copy", "An archive that opens in any browser, offline, and a PDF of each conversation to read or print.",
            {"formats": ["html", "pdf"]}),
    Purpose("spreadsheet", "For a spreadsheet", "One Excel workbook with a row for each message, and real dates to sort and filter by.",
            {"formats": ["xlsx"]}),
    Purpose("ediscovery", "For e-discovery", "RSMF files for review software, a file for each conversation and day, and a record with the hash of every file.",
            {"formats": ["rsmf", "evidence"]}),
)


def describe_options() -> dict:
    """What there is to choose, for a form or a help text: the formats, each with its settings, and
    the parts of a selection."""
    return {
        "formats": [{"name": x.name, "label": x.label, "detail": x.detail, "available": x.available, "needs_others": x.needs_others,
                     "settings": x.settings.describe(),
                     # Names for several settings at once, by what they change; chosen as the setting "preset".
                     "presets": {name: dict(values) for name, values in getattr(x.settings, "PRESETS", {}).items()}}
                    for x in exporters().values()],
        "purposes": [{"name": p.name, "label": p.label, "detail": p.detail, "options": dict(p.options)} for p in PURPOSES],
        "selection": Selection.describe(),
        "defaults": ExportOptions().to_dict(),
    }
