"""Select point-in-time inputs from admitted native sources."""

from collections import defaultdict
from itertools import groupby

from .._contracts import digest
from ..artifacts import ArtifactError
from ..finance.model import stamp
from ..finance.observations import ClosingQuote
from ..information.observations import as_of, observation_clocks
from ..public_data import OBS, json_rows
from .mapping import BASIS_IDENTITY, absent, finance_cells, identification, observation, value


def by_session(path):
    for index, rows in groupby(json_rows(path), key=lambda row: row["session_index"]):
        yield index, tuple(rows)


def technical_rows(rows, session, cutoff):
    selected = defaultdict(dict)
    for row in rows:
        entity, field = row["entity_id"], row["field_id"]
        if (
            field in selected[entity]
            or row["session_date"] != session.date.isoformat()
            or row["observed_at"] > stamp(cutoff)
            or row["available_at"]
            and row["available_at"] > stamp(cutoff)
        ):
            raise ArtifactError("Incompatible technical observation clock or identity")
        selected[entity][field] = row
    return selected


def select(engine, listing, session, cutoff, bar, technical):
    stock_clock, _ = observation_clocks(session)
    identity = identification(listing)
    cells = {
        key: value(item, "text", BASIS_IDENTITY, None, (listing.entity_id,))
        if item
        else absent("CLASSIFICATION_NOT_REQUIRED")
        for key, item in identity.items()
    }
    cells.update({key: observation(row) for key, row in technical.items()})
    if listing.kind == "fund":
        return cells, None
    quote = None
    quote_row = technical.get("close")
    if bar and bar["status"] == "AVAILABLE":
        if (
            not quote_row
            or quote_row["value"] != bar["close"]
            or quote_row["available_at"] != stamp(stock_clock)
            or bar["available_at"] != stamp(session.close_utc)
            or bar["session_date"] != session.date.isoformat()
        ):
            raise ArtifactError("Treated bar and qualified closing observation disagree")
        quote = ClosingQuote(
            engine.model.world,
            listing,
            session,
            bar["close"],
            stock_clock,
            "quote:" + digest(quote_row["source_refs"][0].encode("utf-8")),
        )
    issuer = listing.issuer_id
    view = as_of(engine, issuer, cutoff, quote=quote)
    state = engine.issuers[issuer]
    reports = engine.report_history(issuer, cutoff)
    planned = view["upcoming"]
    clocks = {}
    if planned:
        from datetime import date

        clocks = {
            row.id: stamp(row.public_at)
            for row in state.forecasts[date.fromisoformat(planned["target"])]
        }
    cells.update(
        finance_cells(
            view, reports[-1] if reports else None, state.shares, clocks, cutoff, session.close_utc
        )
    )
    return cells, {
        key: view[key] for key in ("quote", "upcoming", "distress_ref", "latest_release_ref")
    }


def sessions(root, config, indices):
    """Read one selected session at a time from the sealed market publication."""
    calendar = config.calendar()
    technical = by_session(root / OBS)
    bars = by_session(root / "native/market_bars.jsonl")
    for (index, tech), (bar_index, bar_rows) in zip(technical, bars, strict=True):
        if index != bar_index:
            raise ArtifactError("Market bars and technical observations are misaligned")
        if index not in indices:
            continue
        session = calendar.at(index)
        yield session, tech, {row["listing_id"]: row for row in bar_rows}
