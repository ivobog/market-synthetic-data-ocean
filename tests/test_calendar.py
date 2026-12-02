from dataclasses import replace
from datetime import UTC, date, datetime

import pytest

from sdo.calendar import (
    CALENDAR_VERSION,
    CalendarError,
    CalendarSpec,
    ReleasePhase,
    SessionCalendar,
    eligible_for_consensus,
    public_by,
)

# Exchange notices and NIST Eastern UTC offsets are linked in the foundation guide.
DATES = [
    ("2023-03-10", "14:30", "21:00", False),
    ("2023-03-13", "13:30", "20:00", False),
    ("2023-11-03", "13:30", "20:00", False),
    ("2023-11-06", "14:30", "21:00", False),
    ("2023-11-22", "14:30", "21:00", False),
    ("2023-11-24", "14:30", "18:00", True),
    ("2023-11-27", "14:30", "21:00", False),
]


def spec(mic="XNYS"):
    return CalendarSpec(
        mic, date(2023, 11, 22), date(2023, 3, 1), date(2025, 12, 31), CALENDAR_VERSION
    )


@pytest.mark.parametrize("mic", ["XNYS", "XNAS", "ARCX"])
def test_official_ordinary_dst_and_thanksgiving_sessions(mic):
    calendar = SessionCalendar(spec(mic))
    assert calendar.provenance["requested_mic"] == mic
    assert calendar.provenance["schedule_mic"] == "XNYS"
    assert calendar.provenance["alias"] == (mic != "XNYS")
    for day, opened, closed, early in DATES:
        row = calendar.on(day)
        assert row.mic == mic and row.calendar_version == CALENDAR_VERSION
        assert row.open_utc == datetime.fromisoformat(f"{day}T{opened}+00:00")
        assert row.close_utc == datetime.fromisoformat(f"{day}T{closed}+00:00")
        assert row.open_utc.tzinfo is UTC and row.close_utc.tzinfo is UTC
        assert row.early_close is early
    assert not calendar.is_session("2023-11-23") and not calendar.is_session("2023-11-25")
    assert calendar.next("2023-11-23").date.isoformat() == "2023-11-24"
    assert calendar.previous("2023-11-23").date.isoformat() == "2023-11-22"
    assert calendar.next("2023-11-24").date.isoformat() == "2023-11-27"
    assert calendar.next("2023-11-25").date.isoformat() == "2023-11-27"


def test_adding_history_and_future_preserves_fixed_origin():
    original = SessionCalendar(
        replace(spec(), range_start=date(2023, 11, 21), range_end=date(2023, 11, 28))
    )
    expanded = SessionCalendar(spec())
    assert original.index_bounds == (-1, 3)
    assert [original.at(i) for i in range(-1, 4)] == [expanded.at(i) for i in range(-1, 4)]
    assert expanded.at(0).date == date(2023, 11, 22)
    assert expanded.at(1).date == date(2023, 11, 24)
    assert expanded.at(2).date == date(2023, 11, 27)
    assert expanded.at(-1).date == date(2023, 11, 21)


@pytest.mark.parametrize(
    ("instant", "phase", "affected"),
    [
        ("2023-11-22T14:29:00Z", ReleasePhase.BEFORE_OPEN, "2023-11-22"),
        ("2023-11-22T21:00:00.000001Z", ReleasePhase.AFTER_CLOSE, "2023-11-24"),
        ("2023-11-23T15:00:00Z", ReleasePhase.NON_SESSION, "2023-11-24"),
        ("2023-11-24T09:29:59.999999-05:00", ReleasePhase.BEFORE_OPEN, "2023-11-24"),
        ("2023-11-24T14:30:00Z", ReleasePhase.AT_OPEN, None),
        ("2023-11-24T15:00:00Z", ReleasePhase.IN_SESSION, None),
        ("2023-11-24T18:00:00Z", ReleasePhase.AT_CLOSE, None),
        ("2023-11-24T18:00:00.000001Z", ReleasePhase.AFTER_CLOSE, "2023-11-27"),
        ("2023-11-25T01:30:00Z", ReleasePhase.AFTER_CLOSE, "2023-11-27"),
        ("2023-11-25T15:00:00Z", ReleasePhase.NON_SESSION, "2023-11-27"),
    ],
)
def test_release_timestamp_contract(instant, phase, affected):
    result = SessionCalendar(spec()).release_timing(datetime.fromisoformat(instant))
    assert result.phase is phase
    actual = result.first_affected.date.isoformat() if result.first_affected else None
    assert actual == affected


def test_calendar_prefix_at_30_60_and_250_sessions():
    long = SessionCalendar(spec())
    shorter = [SessionCalendar(replace(spec(), range_end=long.at(n - 1).date)) for n in (30, 60)]
    assert [shorter[0].at(i) for i in range(30)] == [shorter[1].at(i) for i in range(30)]
    assert [shorter[1].at(i) for i in range(60)] == [long.at(i) for i in range(250)][:60]


def test_single_day_window_uses_only_the_declared_session():
    day = date(2023, 11, 24)
    calendar = SessionCalendar(replace(spec(), origin=day, range_start=day, range_end=day))
    row = calendar.on(day)
    assert calendar.index_bounds == (0, 0)
    assert calendar.at(0) == row
    assert row.close_utc == datetime(2023, 11, 24, 18, tzinfo=UTC)
    with pytest.raises(CalendarError):
        calendar.next(day)


def test_the_two_equal_time_visibility_rules():
    cutoff = datetime.fromisoformat("2023-11-24T18:00:00Z")
    same = datetime.fromisoformat("2023-11-24T13:00:00-05:00")
    assert public_by(same, cutoff)
    assert not eligible_for_consensus(same, cutoff)
    assert eligible_for_consensus(datetime.fromisoformat("2023-11-24T17:59:59Z"), cutoff)
    assert not public_by(datetime.fromisoformat("2023-11-24T18:01:00Z"), cutoff)


@pytest.mark.parametrize(
    "call",
    [
        lambda c: replace(spec(), mic="NYSE"),
        lambda c: replace(spec(), range_start=date(1900, 1, 1)),
        lambda c: SessionCalendar(replace(spec(), origin=date(2023, 11, 23))),
        lambda c: c.on("2023-11-23"),
        lambda c: c.on("2023-02-28"),
        lambda c: c.is_session("20231124"),
        lambda c: c.at(False),
        lambda c: c.at(10_000),
        lambda c: c.previous("2023-03-01"),
        lambda c: c.next("2025-12-31"),
        lambda c: c.release_timing(datetime(2023, 11, 24)),
    ],
)
def test_calendar_rejects_unsupported_values(call):
    with pytest.raises(CalendarError):
        call(SessionCalendar(spec()))
