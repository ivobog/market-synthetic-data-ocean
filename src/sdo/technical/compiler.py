"""Causal compile of declared observable stock sessions and synthetic fund proxies."""

import re
from dataclasses import dataclass
from itertools import groupby

import numpy as np

from ..market.records import BARS, QUOTES, SESSIONS, UNIVERSE
from .indicators import FIELDS, METHOD, RETURN_FIELDS, IndicatorState
from .inputs import (
    AVAILABLE,
    FUND_BASIS,
    INVALID,
    MISSING,
    NOT_APPLICABLE,
    PRICE_BASIS,
    RETURN_BASIS,
    ObservationError,
    read_prices,
    source_id,
    stamp,
)
from .portfolios import EVALUATION_DELAY, STOCK_DELAY, Portfolios


@dataclass(frozen=True, slots=True)
class Snapshot:
    world: str
    entities: tuple
    calendar: object
    session: object
    values: dict
    price_age: np.ndarray
    volume_age: np.ndarray
    statuses: tuple
    reasons: tuple
    clocks: tuple
    volume_status: tuple
    fund_rows: tuple
    memberships: tuple

    @property
    def evaluation_at(self):
        return self.session.close_utc + EVALUATION_DELAY

    def value_status(self, position, field_id, cutoff=None):
        entity = self.entities[position]
        field = FIELDS[field_id]
        if (entity.kind == "fund" and field.history == "volume") or (
            entity.kind == "listing" and field.history == "fund"
        ):
            return None, NOT_APPLICABLE, "FIELD_NOT_SUPPORTED_FOR_ENTITY"
        status = self.statuses[position]
        if status != AVAILABLE:
            return None, status, self.reasons[position]
        if cutoff is not None and self.clocks[position] > cutoff:
            return None, MISSING, "SOURCE_AFTER_CUTOFF"
        age = self.volume_age[position] if field.history == "volume" else self.price_age[position]
        if field.history == "volume" and self.volume_status[position] != AVAILABLE:
            status = self.volume_status[position]
            return None, status, "VOLUME_INPUT_" + status
        if age < field.minimum:
            return None, MISSING, "INSUFFICIENT_CONTIGUOUS_BARS"
        value = self.values[field_id][position]
        if not np.isfinite(value) or (
            (field_id in RETURN_FIELDS.values() or field_id == "nav_performance") and value <= -1
        ):
            return None, INVALID, "NONFINITE_OR_UNDEFINED_NUMERIC_RESULT"
        return float(value), AVAILABLE, None

    def observation(self, position, field_id, *, cutoff=None):
        entity, session = self.entities[position], self.session
        rule = FIELDS[field_id]
        value, status, reason = self.value_status(position, field_id, cutoff)
        span = self.volume_age[position] if rule.history == "volume" else self.price_age[position]
        if rule.history != "wilder":
            span = min(span, rule.minimum)
        start = session.index - int(span) + 1 if span else None
        start_day = self.calendar.at(start).date.isoformat() if start is not None else None
        day = session.date.isoformat()
        basis = FUND_BASIS if entity.kind == "fund" else PRICE_BASIS
        refs = [
            source_id(self.world, entity.entity_id, basis, date)
            for date in dict.fromkeys((start_day, day))
            if date is not None and self.statuses[position] == AVAILABLE
        ]
        return {
            "world_id": self.world,
            "entity_id": entity.entity_id,
            "field_id": field_id,
            "method_version": METHOD,
            "value": value,
            "status": status,
            "reason_code": reason,
            "unit": rule.unit,
            "basis_id": basis,
            "return_basis": RETURN_BASIS,
            "currency": "USD",
            "mic": session.mic,
            "calendar_version": session.calendar_version,
            "session_date": day,
            "session_index": session.index,
            "observed_at": stamp(
                max(self.evaluation_at, self.clocks[position])
                if cutoff is None and status == AVAILABLE
                else self.evaluation_at
                if cutoff is None
                else cutoff
            ),
            "available_at": stamp(self.clocks[position]) if status == AVAILABLE else None,
            "window_start": start_day,
            "window_start_index": start,
            "window_end": day,
            "window_end_index": session.index,
            "valid_support": int(span),
            "minimum_support": rule.minimum,
            "source_refs": refs,
        }

    def observations(self, *, cutoff=None):
        for position in range(len(self.entities)):
            for field in FIELDS:
                yield self.observation(position, field, cutoff=cutoff)


class ObservationCompiler:
    """State is bounded by the rolling lookbacks and declared entity population."""

    def __init__(self, world, universe, calendar, initial_index, initial_quotes, *, shares=None):
        if type(world) is not str or not re.fullmatch(r"world:SYN[A-Z0-9][A-Z0-9_-]*", world):
            raise ObservationError("Expected an opaque fictional world ID")
        entities = tuple(sorted(universe, key=lambda entity: entity.entity_id))
        if len({entity.entity_id for entity in entities}) != len(entities):
            raise ObservationError("Duplicate entity ID")
        self.world, self.calendar = world, calendar
        self.listings = tuple(entity for entity in entities if entity.kind == "listing")
        if not self.listings or any(
            entity.exchange_id != f"exchange:{calendar.spec.mic}" or entity.currency != "USD"
            for entity in self.listings
        ):
            raise ObservationError("Expected fixed-universe USD listings on the configured venue")
        names = {entity.entity_id for entity in entities if entity.kind == "sector"}
        if any(entity.sector_id not in names for entity in self.listings):
            raise ObservationError("Listing requires a declared sector")
        self.first_expiry = min(
            (e.exists_to for e in self.listings if e.exists_to is not None),
            default=None,
        )
        self.next_index = initial_index + 1
        quote_frame = read_prices(
            world, self.listings, calendar, initial_index, initial_quotes, initial=True
        )
        self.portfolios = Portfolios(
            world,
            self.listings,
            tuple(entity for entity in entities if entity.kind == "fund"),
            {} if shares is None else shares,
            calendar.at(initial_index),
            quote_frame,
        )
        self.entities = self.listings + self.portfolios.funds
        self.indicators = IndicatorState(len(self.entities))
        self.clocks = (None,) * len(self.entities)

    def opening_funds(self):
        return self.portfolios.opening_records()

    def advance(self, index, rows, *, emit=True, portfolio_records=True):
        """An empty input at an expected session is an explicit data gap."""
        if type(index) is not int or index != self.next_index:
            raise ObservationError("Advance one expected calendar session at a time")
        session = self.calendar.at(index)
        stock = read_prices(self.world, self.listings, self.calendar, index, rows)
        if self.first_expiry is not None and session.date >= self.first_expiry:
            raise ObservationError("Portfolio scope requires a fixed universe throughout the path")
        return self._consume(session, stock, emit=emit, portfolio_records=portfolio_records)

    def _consume(self, session, stock, *, emit, portfolio_records):
        """Continue from one validated observable frame."""
        index = session.index
        previous = self.calendar.at(index - 1)
        ending = (
            self.calendar.at(index + 1).date.isoformat()
            if index < self.calendar.index_bounds[1]
            else None
        )
        funds, aum, fund_rows, memberships = self.portfolios.step(
            session,
            previous,
            stock,
            effective_to=ending,
            records=emit and portfolio_records,
        )
        self.next_index = index + 1
        self.clocks = tuple(
            max(minimum, point, old or point) if point is not None else None
            for point, old, minimum in zip(
                stock.clocks + funds.clocks,
                self.clocks,
                (session.close_utc + STOCK_DELAY,) * len(self.listings)
                + (session.close_utc,) * len(self.portfolios.funds),
                strict=True,
            )
        )
        data = np.concatenate((stock.data, funds.data), axis=0)
        result = self.indicators.advance(data, emit=emit)
        if not emit:
            return None
        n = len(self.listings)
        result["aum"] = np.r_[np.full(n, np.nan), aum]
        result["flow_1m"] = np.zeros(len(self.entities))
        result["flow_3m"] = np.zeros(len(self.entities))
        return Snapshot(
            self.world,
            self.entities,
            self.calendar,
            session,
            result,
            self.indicators.age.copy(),
            self.indicators.volume_age.copy(),
            stock.status + funds.status,
            stock.reason + funds.reason,
            self.clocks,
            stock.volume_status + (NOT_APPLICABLE,) * len(self.portfolios.funds),
            tuple(fund_rows),
            tuple(memberships),
        )


def observable_sessions(records, *, calendar=None, world=None):
    """Group ordered native input; reject any private or unsupported table by design."""

    def index(item):
        table, row = item
        if table not in {BARS, QUOTES, SESSIONS, UNIVERSE}:
            raise ObservationError("Expected only observable market records")
        return None if table == UNIVERSE else row["session_index"]

    seen = False
    last = None
    for day, rows in groupby(records, key=index):
        if day is None:
            if seen:
                raise ObservationError("Universe records must precede sessions")
            for _ in rows:
                pass
            continue
        if type(day) is not int or (last is not None and day <= last):
            raise ObservationError("Native session groups must be strictly chronological")
        seen, last = True, day
        groups = {BARS: [], QUOTES: [], SESSIONS: []}
        for table, row in rows:
            groups[table].append(row)
        if len(groups[SESSIONS]) != 1 or (groups[BARS] and groups[QUOTES]):
            raise ObservationError("Expected one session record and either quotes or bars")
        if calendar is not None:
            session = calendar.at(day)
            row = groups[SESSIONS][0]
            expected = {
                "world_id": world,
                "mic": session.mic,
                "session_date": session.date.isoformat(),
                "open_utc": stamp(session.open_utc),
                "close_utc": stamp(session.close_utc),
                "calendar_version": session.calendar_version,
                "regular_session": True,
                "early_close": session.early_close,
                "session_index": day,
            }
            if row != expected:
                raise ObservationError("Native session metadata does not match the calendar")
        yield day, groups[QUOTES], groups[BARS]


def compile_history(world, universe, calendar, initial_index, records, *, shares=None, window=None):
    """Compile native records, replaying all causal warm-up even for a narrow output window."""
    sessions = observable_sessions(records, calendar=calendar, world=world)
    try:
        first, initial_quotes, bars = next(sessions)
    except StopIteration as exc:
        raise ObservationError("Initial quote context is missing") from exc
    if first != initial_index or bars:
        raise ObservationError("Expected initial quote context before complete bars")
    compiler = ObservationCompiler(world, universe, calendar, first, initial_quotes, shares=shares)
    start, stop = window if window is not None else (first + 1, calendar.index_bounds[1] + 1)
    for index, quotes, rows in sessions:
        if quotes:
            raise ObservationError("Unexpected initial quote in the complete-bar path")
        if index >= stop:
            break
        for missing in range(compiler.next_index, index):
            visible = start <= missing
            snapshot = compiler.advance(missing, (), emit=visible)
            if snapshot is not None:
                yield snapshot
        snapshot = compiler.advance(index, rows, emit=start <= index)
        if snapshot is not None:
            yield snapshot
    if window is not None:
        for missing in range(compiler.next_index, stop):
            snapshot = compiler.advance(missing, (), emit=start <= missing)
            if snapshot is not None:
                yield snapshot
