"""Qualified exchange-session announcement and revision schedules."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from ..calendar import ReleasePhase
from ..finance.model import identifier, stamp, utc
from .contracts import InformationError, quarter

_NOTICE = timedelta(minutes=30)


@dataclass(frozen=True, slots=True)
class ScheduleChange:
    issuer: str
    target: date
    public_at: datetime
    planned_at: datetime
    vintage: str

    def __post_init__(self):
        quarter(self.target)
        if utc(self.public_at) >= utc(self.planned_at):
            raise InformationError("Schedule change must be published prospectively")
        identifier(self.vintage, "schedule vintage")


def ordinary_announcement(model, calendar, issuer, period):
    base = period.end + timedelta(days=35)
    mapped = calendar.on(base) if calendar.is_session(base) else calendar.next(base)
    offset = int(model.stream("schedule", issuer, "session-offset").integers(0, 11))
    session = calendar.at(mapped.index + offset)
    before = int(model.stream("schedule", issuer, f"{period.id}:phase").integers(0, 2)) == 0
    return session.open_utc - _NOTICE if before else session.close_utc + _NOTICE


def release_sessions(calendar, at):
    timing = calendar.release_timing(at)
    if timing.phase not in (ReleasePhase.BEFORE_OPEN, ReleasePhase.AFTER_CLOSE):
        raise InformationError("Unsupported actual intraday or non-session announcement")
    first = timing.first_affected
    if first is None:
        raise InformationError("Release lacks a qualified first regular session")
    return timing.phase.value, first


def event_clock(calendar, actual_at):
    phase, first = release_sessions(calendar, actual_at)
    return {
        "phase": phase,
        "first_affected_session": first.date.isoformat(),
        "executable_not_before": stamp(first.open_utc),
        "calendar_version": first.calendar_version,
    }


def revision_time(calendar, actual_at):
    _, first = release_sessions(calendar, actual_at)
    return calendar.at(first.index + 1).close_utc + _NOTICE
