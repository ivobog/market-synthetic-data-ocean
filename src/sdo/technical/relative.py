"""Basis-qualified endpoint and relative performance observations."""

import math
from datetime import UTC

from .indicators import RETURN_FIELDS
from .inputs import (
    AVAILABLE,
    FUND_BASIS,
    INVALID,
    MISSING,
    PRICE_BASIS,
    RETURN_BASIS,
    parse_stamp,
    price,
    stamp,
)

_RELATIVE_RETURNS = frozenset(RETURN_FIELDS.values())
_CONTEXT = ("world_id", "mic", "currency", "calendar_version", "return_basis")
_ANCHORS = ("window_start", "window_start_index", "window_end", "window_end_index")


def _matches(a, b, keys):
    return all(a.get(key) is not None and a[key] == b.get(key) for key in keys)


def _known(row, cutoff):
    return (
        row.get("status") == AVAILABLE
        and row.get("available_at") is not None
        and (cutoff is None or parse_stamp(row["available_at"]) <= cutoff)
    )


def _gross(value):
    return type(value) in (int, float) and math.isfinite(value) and value > -1


def _last_clock(a, b):
    return stamp(max(parse_stamp(a["available_at"]), parse_stamp(b["available_at"])))


def endpoint_return(first, last, *, adjacent=False, cutoff=None):
    """A gap is documented as an endpoint interval. Adjacent comparison is explicit."""
    result = last | {
        "field_id": "endpoint_price_return",
        "value": None,
        "unit": "decimal",
        "method_version": "sdo-price-endpoint-v1",
        "window_start": first.get("session_date"),
        "window_start_index": first.get("session_index"),
        "window_end": last.get("session_date"),
        "window_end_index": last.get("session_index"),
        "source_refs": first.get("source_refs", []) + last.get("source_refs", []),
        "available_at": None,
        "status": MISSING,
        "reason_code": "ENDPOINT_UNAVAILABLE",
        "valid_support": 0,
        "minimum_support": 2,
        "interval_kind": None,
    }
    if not _known(first, cutoff) or not _known(last, cutoff):
        return result
    if not (
        _matches(first, last, _CONTEXT + ("entity_id", "basis_id", "field_id"))
        and first["field_id"] == "close"
        and first["return_basis"] == RETURN_BASIS
        and first["basis_id"] in (PRICE_BASIS, FUND_BASIS)
        and first["currency"] == "USD"
        and type(first.get("session_index")) is int
        and type(last.get("session_index")) is int
        and first.get("session_date", "") < last.get("session_date", "")
    ):
        return result | {"status": INVALID, "reason_code": "INCOMPATIBLE_ENDPOINTS"}
    distance = last["session_index"] - first["session_index"]
    if distance < 1 or (adjacent and distance != 1):
        return result | {"status": INVALID, "reason_code": "REQUIRED_EXCHANGE_ADJACENCY"}
    if not price(first.get("value")) or not price(last.get("value")):
        return result | {"status": INVALID, "reason_code": "INVALID_ENDPOINT_PRICE"}
    value = last["value"] / first["value"] - 1
    if not _gross(value):
        return result | {"status": INVALID, "reason_code": "INVALID_GROSS_RETURN"}
    available_at = _last_clock(first, last)
    observed_at = parse_stamp(available_at)
    for endpoint in (first, last):
        if endpoint.get("observed_at") is not None:
            observed_at = max(observed_at, parse_stamp(endpoint["observed_at"]))
    if cutoff is not None:
        observed_at = max(observed_at, cutoff.astimezone(UTC))
    return result | {
        "value": value,
        "status": AVAILABLE,
        "reason_code": None,
        "available_at": available_at,
        "observed_at": stamp(observed_at),
        "valid_support": 2,
        "interval_kind": "ADJACENT_EXCHANGE_SESSIONS" if distance == 1 else "ENDPOINT_INTERVAL",
    }


def compare_returns(stock, benchmark, *, cutoff=None):
    """Compare matching stock/fund return anchors under the declared price-only basis."""
    field = stock.get("field_id")
    result = {
        "world_id": stock.get("world_id"),
        "entity_id": stock.get("entity_id"),
        "benchmark_id": benchmark.get("entity_id"),
        "field_id": field,
        "method_version": "sdo-relative-price-v1",
        "kind": ("DIRECT_ENDPOINT" if field == "endpoint_price_return" else "ROLLING"),
        "mic": stock.get("mic"),
        "calendar_version": stock.get("calendar_version"),
        "session_index": stock.get("session_index"),
        "session_date": stock.get("session_date"),
        **{key: stock.get(key) for key in _ANCHORS},
        "stock_basis_id": stock.get("basis_id"),
        "benchmark_basis_id": benchmark.get("basis_id"),
        "currency": stock.get("currency"),
        "return_basis": stock.get("return_basis"),
        "relative_return": None,
        "log_spread": None,
        "unit": "decimal",
        "source_refs": stock.get("source_refs", []) + benchmark.get("source_refs", []),
        "status": MISSING,
        "qualification": MISSING,
        "reason_code": "COMPARISON_INPUT_UNAVAILABLE",
        "available_at": None,
    }
    if not _known(stock, cutoff) or not _known(benchmark, cutoff):
        reasons = [row.get("status") for row in (stock, benchmark)]
        propagated = next(
            (status for status in ("INVALID", "CONFLICT", "WITHHELD") if status in reasons), MISSING
        )
        return result | {"status": propagated, "qualification": propagated}
    if not (
        _matches(
            stock, benchmark, _CONTEXT + _ANCHORS + ("field_id", "session_index", "session_date")
        )
        and (field in _RELATIVE_RETURNS or field == "endpoint_price_return")
        and stock["currency"] == "USD"
        and stock["return_basis"] == RETURN_BASIS
        and stock.get("basis_id") == PRICE_BASIS
        and benchmark.get("basis_id") == FUND_BASIS
        and str(stock.get("entity_id")).startswith("listing:")
        and str(benchmark.get("entity_id")).startswith("fund:")
        and stock.get("window_end_index") == stock.get("session_index")
        and stock.get("window_end") == stock.get("session_date")
        and type(stock.get("window_start_index")) is int
        and type(stock.get("window_end_index")) is int
        and stock["window_start_index"] < stock["window_end_index"]
    ):
        return result | {
            "status": INVALID,
            "qualification": INVALID,
            "reason_code": "INCOMPATIBLE_BASIS_IDENTITY_OR_ANCHORS",
        }
    a, b = stock.get("value"), benchmark.get("value")
    if not _gross(a) or not _gross(b):
        return result | {
            "status": INVALID,
            "qualification": INVALID,
            "reason_code": "INVALID_GROSS_RETURN",
        }
    spread = math.log1p(a) - math.log1p(b)
    try:
        relative = math.expm1(spread)
    except OverflowError:
        return result | {
            "status": INVALID,
            "qualification": INVALID,
            "reason_code": "NONFINITE_RELATIVE_RETURN",
        }
    return result | {
        "relative_return": relative,
        "log_spread": spread,
        "available_at": _last_clock(stock, benchmark),
        "status": AVAILABLE,
        "qualification": "QUALIFIED",
        "reason_code": None,
    }


def rolling_change(first, last):
    """Changes in rolling relative return and log spread have separate units."""
    result = last | {
        "kind": "ROLLING_CHANGE",
        "relative_return": None,
        "log_spread": None,
        "relative_change_pp": None,
        "log_spread_change": None,
        "previous_session_index": first.get("session_index"),
        "status": MISSING,
        "qualification": MISSING,
        "available_at": None,
        "reason_code": "ROLLING_COMPARISON_UNAVAILABLE",
    }
    if any(row.get("qualification") != "QUALIFIED" for row in (first, last)):
        return result
    if not (
        _matches(
            first,
            last,
            _CONTEXT
            + (
                "entity_id",
                "benchmark_id",
                "field_id",
                "stock_basis_id",
                "benchmark_basis_id",
                "kind",
            ),
        )
        and first["kind"] == "ROLLING"
        and first["session_index"] < last["session_index"]
        and first["window_end_index"] - first["window_start_index"]
        == last["window_end_index"] - last["window_start_index"]
    ):
        return result | {
            "status": INVALID,
            "qualification": INVALID,
            "reason_code": "INCOMPATIBLE_ROLLING_COMPARISONS",
        }
    relative_change = 100 * (last["relative_return"] - first["relative_return"])
    spread_change = last["log_spread"] - first["log_spread"]
    if not math.isfinite(relative_change) or not math.isfinite(spread_change):
        return result | {
            "status": INVALID,
            "qualification": INVALID,
            "reason_code": "NUMERIC_DOMAIN",
        }
    return result | {
        "relative_change_pp": relative_change,
        "log_spread_change": spread_change,
        "status": AVAILABLE,
        "qualification": "QUALIFIED",
        "reason_code": None,
        "available_at": _last_clock(first, last),
        "source_refs": first["source_refs"] + last["source_refs"],
    }


def relative_rows(snapshot, *, extra_roles=(), horizons=(21, 63), cutoff=None):
    funds = {
        entity.entity_id: i for i, entity in enumerate(snapshot.entities) if entity.kind == "fund"
    }
    for i, entity in enumerate(snapshot.entities):
        if entity.kind != "listing":
            continue
        sector = entity.sector_id.replace("sector:", "fund:", 1)
        roles = dict.fromkeys(("fund:SPY", sector, *extra_roles))
        for n in horizons:
            field = RETURN_FIELDS[n]
            stock = snapshot.observation(i, field)
            for role in roles:
                benchmark = (
                    snapshot.observation(funds[role], field)
                    if role in funds
                    else {"entity_id": role, "status": MISSING}
                )
                yield compare_returns(stock, benchmark, cutoff=cutoff)
