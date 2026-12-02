"""Fixed-origin regular-session schedules for the qualified US calendar adapter."""

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from importlib.metadata import version
from zoneinfo import ZoneInfo

import exchange_calendars as xc

from ._contracts import iso_date

CALENDAR_VERSION = "sdo-us-regular-v1"
_PROVIDER_VERSION = "4.13.4"
VENUES = ("XNYS", "XNAS", "ARCX")
FIRST_DATE = date(2007, 1, 1)
LAST_DATE = date(2035, 12, 31)
_EASTERN = ZoneInfo("America/New_York")


class CalendarError(ValueError):
    """A schedule, session or timestamp cannot be used by this adapter."""


@dataclass(frozen=True, slots=True)
class CalendarSpec:
    mic: str
    origin: date
    range_start: date
    range_end: date
    version: str

    def __post_init__(self):
        if self.version != CALENDAR_VERSION or self.mic not in VENUES:
            raise CalendarError("Unsupported venue or calendar convention")
        if any(type(d) is not date for d in (self.origin, self.range_start, self.range_end)):
            raise CalendarError("Calendar dates must be date objects")
        if not FIRST_DATE <= self.range_start <= self.origin <= self.range_end <= LAST_DATE:
            raise CalendarError(
                f"Calendar requires origin and range within {FIRST_DATE}–{LAST_DATE}"
            )

    def as_dict(self):
        return {
            "mic": self.mic,
            "origin": self.origin.isoformat(),
            "range_start": self.range_start.isoformat(),
            "range_end": self.range_end.isoformat(),
            "version": self.version,
        }


@dataclass(frozen=True, slots=True)
class Session:
    mic: str
    index: int
    date: date
    open_utc: datetime
    close_utc: datetime
    early_close: bool
    calendar_version: str


class ReleasePhase(StrEnum):
    NON_SESSION = "non_session"
    BEFORE_OPEN = "before_open"
    AT_OPEN = "at_open"
    IN_SESSION = "in_session"
    AT_CLOSE = "at_close"
    AFTER_CLOSE = "after_close"


@dataclass(frozen=True, slots=True)
class ReleaseTiming:
    phase: ReleasePhase
    session_date: date
    first_affected: Session | None


def as_utc(value):
    """Normalize an offset-aware timestamp to UTC."""
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise CalendarError("Expected an offset-aware timestamp")
    try:
        return value.astimezone(UTC)
    except (OverflowError, ValueError) as exc:
        raise CalendarError("Timestamp cannot be represented in UTC") from exc


def public_by(public_at, observation_cutoff):
    return as_utc(public_at) <= as_utc(observation_cutoff)


def eligible_for_consensus(forecast_public_at, release_at):
    return as_utc(forecast_public_at) < as_utc(release_at)


class SessionCalendar:
    """A bounded session table with index zero at the fixed exchange-session origin."""

    def __init__(self, spec: CalendarSpec):
        if xc.__version__ != _PROVIDER_VERSION:
            raise CalendarError("Unsupported exchange-calendars version for this convention")
        canonical = xc.resolve_alias(spec.mic)
        if canonical != "XNYS":
            raise CalendarError(f"Unqualified calendar mapping for {spec.mic}: {canonical}")
        start, end = spec.range_start, spec.range_end
        single_day = start == end
        if single_day:
            # The provider requires distinct bounds even for a one-day request.
            if start == LAST_DATE:
                start -= timedelta(days=1)
            else:
                end += timedelta(days=1)
        try:
            calendar = xc.get_calendar(spec.mic, start=start.isoformat(), end=end.isoformat())
        except (ValueError, xc.errors.NoSessionsError) as exc:
            raise CalendarError("Provider could not construct the requested date range") from exc
        if calendar.name != canonical or str(calendar.tz) != _EASTERN.key:
            raise CalendarError("Provider returned an unqualified schedule identity")
        labels = calendar.sessions
        if single_day:
            labels = tuple(label for label in labels if label.date() == spec.origin)
        self._dates = tuple(label.date() for label in labels)
        self._origin = bisect_left(self._dates, spec.origin)
        if self._origin == len(labels) or self._dates[self._origin] != spec.origin:
            raise CalendarError("Calendar origin must be a regular exchange session")
        self.spec = spec
        self._canonical = canonical
        early = set(calendar.early_closes)
        self._sessions = tuple(
            Session(
                spec.mic,
                offset - self._origin,
                day,
                calendar.session_open(label).to_pydatetime().astimezone(UTC),
                calendar.session_close(label).to_pydatetime().astimezone(UTC),
                label in early,
                spec.version,
            )
            for offset, (day, label) in enumerate(zip(self._dates, labels, strict=True))
        )

    @property
    def provenance(self):
        return {
            "requested_mic": self.spec.mic,
            "schedule_mic": self._canonical,
            "alias": self.spec.mic != self._canonical,
            "version": self.spec.version,
            "exchange_calendars": xc.__version__,
            "tzdata": version("tzdata"),
            "venue_timezone": _EASTERN.key,
            "timestamps": "UTC",
        }

    @property
    def index_bounds(self):
        return -self._origin, len(self._sessions) - self._origin - 1

    def _date(self, value):
        try:
            day = value if type(value) is date else iso_date(value)
        except ValueError as exc:
            raise CalendarError("Invalid session date") from exc
        if not self.spec.range_start <= day <= self.spec.range_end:
            raise CalendarError("Date outside configured calendar range")
        return day

    def is_session(self, value):
        day = self._date(value)
        position = bisect_left(self._dates, day)
        return position < len(self._dates) and self._dates[position] == day

    def on(self, value):
        day = self._date(value)
        position = bisect_left(self._dates, day)
        if position == len(self._dates) or self._dates[position] != day:
            raise CalendarError("Date is not an exchange session")
        return self._sessions[position]

    def at(self, index):
        first, last = self.index_bounds
        if type(index) is not int or not first <= index <= last:
            raise CalendarError("Session index outside configured calendar range")
        return self._sessions[index + self._origin]

    def previous(self, value):
        position = bisect_left(self._dates, self._date(value)) - 1
        return self.at(position - self._origin)

    def next(self, value):
        position = bisect_right(self._dates, self._date(value))
        return self.at(position - self._origin)

    def release_timing(self, timestamp):
        """Identify market phase without assigning unresolved equal-boundary releases."""
        utc = as_utc(timestamp)
        try:
            day = self._date(utc.astimezone(_EASTERN).date())
        except OverflowError as exc:
            raise CalendarError("Timestamp outside supported calendar range") from exc
        if not self.is_session(day):
            return ReleaseTiming(ReleasePhase.NON_SESSION, day, self.next(day))
        session = self.on(day)
        if utc < session.open_utc:
            return ReleaseTiming(ReleasePhase.BEFORE_OPEN, day, session)
        if utc > session.close_utc:
            return ReleaseTiming(ReleasePhase.AFTER_CLOSE, day, self.next(day))
        phase = {
            session.open_utc: ReleasePhase.AT_OPEN,
            session.close_utc: ReleasePhase.AT_CLOSE,
        }.get(utc, ReleasePhase.IN_SESSION)
        return ReleaseTiming(phase, day, None)
