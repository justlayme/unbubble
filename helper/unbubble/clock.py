"""Times as people read them: one named time zone and one 12 or 24 hour clock for a whole export.

Archives keep times in UTC milliseconds. Everything that shows one goes through a `Clock`, so every
format agrees and can name the zone it used.
"""

from __future__ import annotations

import functools
import re
from datetime import datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo, available_timezones

from .settings import OptionsError

EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
MS = timedelta(milliseconds=1)
_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
           "November", "December")
UNREADABLE = "Date out of range"  # a stored time no calendar has


@functools.lru_cache(maxsize=1)
def _zones() -> dict[str, str]:
    return {name.casefold(): name for name in available_timezones()}


def zone_name(name: str) -> str:
    """The proper spelling of a time zone's name, e.g. "America/Chicago"."""
    found = _zones().get(name.strip().casefold())
    if not found:
        raise OptionsError(f"{name!r} isn't a time zone. Use a name such as America/Chicago, Europe/London or UTC")
    return found


def computer_zone() -> str:
    """This computer's time zone. UTC if the computer doesn't say, and then exports name UTC."""
    try:
        import tzlocal

        return zone_name(tzlocal.reload_localzone().key)
    except Exception:
        return "UTC"


def to_ms(moment: datetime) -> int:
    return (moment - EPOCH) // MS


_WHEN = re.compile(r"(\d{4})-(\d\d)-(\d\d)(?:[T ](\d\d):(\d\d)(?::(\d\d))?)?")


def parse_when(text: str) -> tuple[datetime, timedelta]:
    """A day, minute or second as written on a wall clock, and how long it lasts."""
    m = _WHEN.fullmatch(text.strip())
    try:
        if not m:
            raise ValueError
        wall = datetime(*(int(x or 0) for x in m.groups()))
    except ValueError:
        raise OptionsError(f"must be a date such as 2024-03-31, or a date and time such as 2024-03-31T17:30, not {text!r}") from None
    return wall, timedelta(days=1) if m[4] is None else timedelta(minutes=1) if m[6] is None else timedelta(seconds=1)


class Clock:
    def __init__(self, zone: str, hours: int = 12, seconds: bool = True) -> None:
        self.zone_name, self.hours = zone, hours
        self.seconds = seconds  # False when the source has none: then they are never shown
        self.zone = ZoneInfo(zone)

    def of_the_computer(self) -> "Clock":
        """For times that this computer made, such as that of the export, which always have seconds."""
        return Clock(self.zone_name, self.hours)

    # ---- showing a time -------------------------------------------------------------------

    def at(self, ts: Optional[int]) -> Optional[datetime]:
        try:
            return (EPOCH + ts * MS).astimezone(self.zone) if ts is not None else None
        except (OverflowError, ValueError):
            return None

    def _missing(self, ts: Optional[int], undated: str) -> str:
        return undated if ts is None else UNREADABLE

    def day(self, ts: Optional[int]) -> str:
        """ "Friday, March 1, 2024" """
        d = self.at(ts)
        return f"{_DAYS[d.weekday()]}, {MONTHS[d.month - 1]} {d.day}, {d.year}" if d else self._missing(ts, "Undated")

    def time(self, ts: Optional[int], seconds: bool = False) -> str:
        """ "3:04 PM" or "15:04" """
        d = self.at(ts)
        if not d:
            return self._missing(ts, "")
        tail = f":{d.minute:02}" + (f":{d.second:02}" if seconds and self.seconds else "")
        if self.hours == 24:
            return f"{d.hour:02}{tail}"
        return f"{d.hour % 12 or 12}{tail} {'AM' if d.hour < 12 else 'PM'}"

    def offset(self, ts: Optional[int]) -> str:
        """ "UTC-06:00", which tells the two 1:30s of an autumn night apart"""
        d = self.at(ts)
        # What follows the time. Before there were time zones it can have seconds: "+05:21:10".
        return f"UTC{d.isoformat()[len(d.replace(tzinfo=None).isoformat()):]}" if d else ""

    def is_repeated(self, ts: Optional[int]) -> bool:
        """Whether clocks here showed this time twice, before and after they were set back."""
        d = self.at(ts)
        return d is not None and d.replace(fold=0).utcoffset() > d.replace(fold=1).utcoffset()

    def short(self, ts: Optional[int]) -> str:
        """ "3:04 PM", for a place that has the day already. With the offset in the hour that clocks went through twice."""
        return self.time(ts) + (f" {self.offset(ts)}" if self.is_repeated(ts) else "")

    def stamp(self, ts: Optional[int]) -> str:
        """The whole time on its own: "2024-03-01 3:04:22 PM UTC-06:00" """
        d = self.at(ts)
        return f"{d:%Y-%m-%d} {self.time(ts, seconds=True)} {self.offset(ts)}" if d else self._missing(ts, "")

    def iso(self, ts: Optional[int]) -> Optional[str]:
        """Local time with its offset, for machines: "2024-03-01T15:04:22-06:00" """
        d = self.at(ts)
        return (d.isoformat() if self.seconds or d.second else d.isoformat(timespec="minutes")) if d else None

    # ---- from the wall to the archive ----------------------------------------------------

    def _instant(self, wall: datetime, last: bool) -> int:
        """The first or last moment at which clocks here showed `wall`. When they were set forward
        over it, the moment of the change."""
        early, late = sorted(to_ms(wall.replace(tzinfo=self.zone, fold=f)) for f in (0, 1))
        shown = (EPOCH + early * MS).astimezone(self.zone).replace(tzinfo=None)
        if shown == wall:
            return late if last else early
        before = self.zone.utcoffset((EPOCH + early * MS).astimezone(self.zone))
        while late - early > 1:
            middle = (early + late) // 2
            if (EPOCH + middle * MS).astimezone(self.zone).utcoffset() == before:
                early = middle
            else:
                late = middle
        return early if last else late

    def bounds(self, start: Optional[str], end: Optional[str]) -> tuple[Optional[int], Optional[int]]:
        """[first, last] as milliseconds, both included. The end takes in the whole day, minute or
        second that was named."""
        try:
            first = self._instant(parse_when(start)[0], last=False) if start else None
            last = None
            if end:
                wall, lasts = parse_when(end)
                last = self._instant(wall + (lasts - MS), last=True)
        except OverflowError:
            raise OptionsError("this date can't be used") from None
        return first, last
