"""Observable identity, clock and price input contracts."""

import math
from dataclasses import dataclass
from datetime import UTC, datetime

import numpy as np

from ..market.spec import PRICE_BASIS, VOLUME_LIMIT

FUND_BASIS = "synthetic_equal_weight_proxy_nav_usd_v1"
RETURN_BASIS = "synthetic_usd_price_only_v1"
AVAILABLE = "AVAILABLE"
MISSING = "MISSING"
INVALID = "INVALID"
WITHHELD = "WITHHELD"
CONFLICT = "CONFLICT"
NOT_APPLICABLE = "NOT_APPLICABLE"
STATUSES = frozenset({AVAILABLE, MISSING, INVALID, WITHHELD, CONFLICT, NOT_APPLICABLE})
BASE_KEYS = {
    "world_id",
    "listing_id",
    "mic",
    "session_index",
    "session_date",
    "basis_id",
    "currency",
    "close",
    "status",
    "available_at",
    "model_version",
}
BAR_KEYS = BASE_KEYS | {"open", "high", "low", "volume", "previous_session_date"}


class ObservationError(ValueError):
    """Invalid observation inputs, identity, or temporal context."""


def stamp(value):
    return value.isoformat().replace("+00:00", "Z") if value is not None else None


def parse_stamp(value):
    try:
        if type(value) is not str or not value.endswith("Z"):
            raise ValueError
        result = datetime.fromisoformat(value)
        if result.tzinfo is not UTC:
            raise ValueError
        return result
    except ValueError as exc:
        raise ObservationError("Expected a UTC observation clock") from exc


def price(value):
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(value) and value > 0
    except OverflowError:
        return False


def source_id(world, identity, basis, day):
    return f"{world}/{identity}/{basis}/{day}"


@dataclass(frozen=True, slots=True)
class PriceFrame:
    data: np.ndarray  # listing x (open, high, low, close, volume)
    status: tuple
    reason: tuple
    clocks: tuple
    volume_status: tuple = ()


def read_prices(world, listings, calendar, index, rows, *, initial=False):
    session = calendar.at(index)
    expected_date = session.date.isoformat()
    previous_date = None if initial else calendar.at(index - 1).date.isoformat()
    clock = stamp(session.close_utc)
    declared = {listing.entity_id: n for n, listing in enumerate(listings)}
    values = np.full((len(listings), 5), np.nan)
    statuses = [MISSING] * len(listings)
    reasons = ["EXPECTED_SESSION_RECORD_MISSING"] * len(listings)
    clocks = [None] * len(listings)
    volume_status = [MISSING] * len(listings)
    seen = set()
    for row in rows:
        if type(row) is not dict or set(row) != (BASE_KEYS if initial else BAR_KEYS):
            raise ObservationError("Expected only observable native quote or bar fields")
        name = row["listing_id"]
        if type(name) is not str or name not in declared or name in seen:
            raise ObservationError("Unexpected or duplicate listing in the session")
        seen.add(name)
        n = declared[name]
        if (
            row["world_id"] != world
            or row["session_date"] != expected_date
            or type(row["session_index"]) is not int
            or row["session_index"] != index
            or row["mic"] != session.mic
            or (not initial and row["previous_session_date"] != previous_date)
        ):
            raise ObservationError("Stock record does not match its world or exchange session")
        if row["status"] not in STATUSES:
            raise ObservationError("Unrecognized stock observation status")
        if row["currency"] != "USD" or row["basis_id"] != PRICE_BASIS:
            statuses[n], reasons[n] = INVALID, "UNQUALIFIED_PRICE_BASIS_OR_CURRENCY"
            continue
        if row["status"] != AVAILABLE:
            statuses[n], reasons[n] = row["status"], "SOURCE_" + row["status"]
            continue
        known = (
            session.close_utc if row["available_at"] == clock else parse_stamp(row["available_at"])
        )
        if known < session.close_utc:
            statuses[n], reasons[n] = INVALID, "SOURCE_AVAILABLE_BEFORE_CLOSE"
            continue
        fields = ("close",) if initial else ("open", "high", "low", "close")
        values_now = tuple(row[key] for key in fields)
        if not all(price(value) for value in values_now) or (
            not initial
            and not values_now[2]
            <= min(values_now[0], values_now[3])
            <= max(values_now[0], values_now[3])
            <= values_now[1]
        ):
            statuses[n], reasons[n] = INVALID, "INVALID_PRICE_OR_CONTAINMENT"
            continue
        if initial:
            values[n, 3] = values_now[0]
        else:
            values[n, :4] = values_now
            volume = row["volume"]
            if type(volume) is int and 0 <= volume < VOLUME_LIMIT:
                values[n, 4] = volume
                volume_status[n] = AVAILABLE
            elif volume is not None:
                volume_status[n] = INVALID
        statuses[n], reasons[n], clocks[n] = AVAILABLE, None, known
    return PriceFrame(values, tuple(statuses), tuple(reasons), tuple(clocks), tuple(volume_status))
