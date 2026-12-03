"""Native JSONL projection and verification for the fictional F0 reference."""

import math

from .._contracts import canonical_json
from ..artifacts import publish_artifact
from .engine import MarketEngine
from .spec import PRICE_BASIS, VOLUME_LIMIT, MarketError

UNIVERSE = "native/universe.jsonl"
SESSIONS = "native/sessions.jsonl"
QUOTES = "native/initial_quotes.jsonl"
BARS = "native/market_bars.jsonl"
FACTORS = "private/factor_contributions.jsonl"
VOLATILITY = "private/volatility_state.jsonl"


def utc_text(timestamp):
    return timestamp.isoformat().replace("+00:00", "Z")


def canonical_line(record):
    return canonical_json(record) + b"\n"


def _session(engine, session):
    return {
        "world_id": engine.config.world_id,
        "mic": session.mic,
        "session_date": session.date.isoformat(),
        "session_index": session.index,
        "open_utc": utc_text(session.open_utc),
        "close_utc": utc_text(session.close_utc),
        "calendar_version": session.calendar_version,
        "regular_session": True,
        "early_close": session.early_close,
    }


def opening_records(engine, include_warmup=False, *, unfiltered=False):
    """Project the universe and any visible initial quote, without consuming randomness."""
    config = engine.config
    for entity in config.experiment.universe:
        row = entity.as_dict()
        if entity.kind == "listing":
            row["exchange_mic"] = entity.exchange_id.split(":")[1]
            row["industry_id"] = None
        yield UNIVERSE, {"world_id": config.world_id, **row}
    if config.mode != "bars":
        return
    quote_visible = unfiltered or _visible(config, config.initial_index, include_warmup)
    if not quote_visible and not _visible(config, config.initial_index + 1, include_warmup):
        return
    session = engine.calendar.at(config.initial_index)
    yield SESSIONS, _session(engine, session)
    if not quote_visible:
        return
    for listing, close in zip(engine.listings, engine.initial_closes, strict=True):
        yield (
            QUOTES,
            {
                "world_id": config.world_id,
                "listing_id": listing.entity_id,
                "mic": session.mic,
                "session_date": session.date.isoformat(),
                "session_index": session.index,
                "basis_id": PRICE_BASIS,
                "currency": "USD",
                "close": float(close),
                "status": "AVAILABLE",
                "available_at": utc_text(session.close_utc),
                "model_version": config.model_version,
            },
        )


def _visible(config, index, warmup):
    if index < 0:
        return warmup
    window = config.experiment.export_window
    return index < config.stop_index and (window is None or window.start <= index < window.stop)


def _bar_context(engine, session, listing_id=None):
    previous = engine.calendar.at(session.index - 1)
    return {
        "world_id": engine.config.world_id,
        "mic": session.mic,
        "session_date": session.date.isoformat(),
        "session_index": session.index,
        "basis_id": PRICE_BASIS,
        "currency": "USD",
        "status": "AVAILABLE",
        "available_at": utc_text(session.close_utc),
        "previous_session_date": previous.date.isoformat(),
        "model_version": engine.config.model_version,
        "listing_id": listing_id,
    }


def validate_bar(record, engine, index, listing_id):
    """Verify observable bar domains, exact identifiers, provenance and close availability."""
    if type(index) is not int or not engine.config.initial_index < index < engine.config.stop_index:
        raise MarketError("Bar is outside the configured transition range")
    metadata = _bar_context(engine, engine.calendar.at(index), listing_id)
    if type(record) is not dict or record.keys() != {
        *metadata,
        "open",
        "high",
        "low",
        "close",
        "volume",
    }:
        raise MarketError("Unexpected native bar fields")
    if not any(row.entity_id == listing_id for row in engine.listings):
        raise MarketError("Bar references an unknown listing")
    if any(
        type(record[name]) is not type(value) or record[name] != value
        for name, value in metadata.items()
    ):
        raise MarketError("Bar session, identity, basis, model or availability does not match")
    prices = [record[name] for name in ("open", "high", "low", "close")]
    if not all(type(price) is float and math.isfinite(price) and price > 0 for price in prices):
        raise MarketError("Native prices must be finite positive float64 values")
    opened, high, low, closed = prices
    if high < max(opened, closed) or low > min(opened, closed) or high < low:
        raise MarketError("Invalid native OHLC containment")
    if type(record["volume"]) is not int or not 0 <= record["volume"] < VOLUME_LIMIT:
        raise MarketError("Native share volume is outside its integer domain")


def block_records(
    engine,
    block,
    include_warmup=False,
    private_factors=False,
    *,
    truth_indices=None,
    unfiltered=False,
):
    """Project one already-generated block in session and listing-ID order."""
    for offset, index in enumerate(block.indices):
        session = engine.calendar.at(index)
        if not unfiltered and not _visible(engine.config, index, include_warmup):
            if _visible(engine.config, index + 1, include_warmup):
                yield SESSIONS, _session(engine, session)
            continue
        yield SESSIONS, _session(engine, session)
        metadata = _bar_context(engine, session)
        step = block.bars[offset] if block.bars else None
        reveal = private_factors and (truth_indices is None or index in truth_indices)
        for position, listing in enumerate(engine.listings):
            if step is not None:
                yield (
                    BARS,
                    metadata
                    | {
                        "listing_id": listing.entity_id,
                        "open": float(step.open[position]),
                        "high": float(step.high[position]),
                        "low": float(step.low[position]),
                        "close": float(step.close[position]),
                        "volume": int(step.volume[position]),
                    },
                )
            if reveal:
                sector = engine._sector_index[listing.sector_id]
                yield (
                    FACTORS,
                    {
                        "world_id": engine.config.world_id,
                        "issuer_id": listing.issuer_id,
                        "sector_id": listing.sector_id,
                        "session_date": metadata["session_date"],
                        "session_index": index,
                        "market": float(engine.beta_market[position] * block.market_factor[offset]),
                        "sector": float(
                            engine.beta_sector[position] * block.sector_factors[sector, offset]
                        ),
                        "issuer_residual": float(block.issuer_residuals[position, offset]),
                        "drift": float(engine.drift[position]),
                        "log_return": float(block.log_returns[position, offset]),
                        "overnight": None if step is None else float(step.overnight[position]),
                        "intraday": None if step is None else float(step.intraday[position]),
                        "model_version": engine.config.model_version,
                    },
                )

        if reveal and block.advanced is not None:
            truth = block.advanced
            regime = None if truth.regime is None else int(truth.regime[offset])
            for component_index, (component, entity, _) in enumerate(engine._advanced.factor_keys):
                position = (component_index, offset)
                yield (
                    VOLATILITY,
                    {
                        "world_id": engine.config.world_id,
                        "session_date": metadata["session_date"],
                        "session_index": index,
                        "component": component,
                        "entity_id": entity,
                        "market_regime": regime,
                        "variance": float(truth.variance[position]),
                        "latent_shock": float(truth.latent[position]),
                        "candidate_variance": float(truth.candidate[position]),
                        "next_variance": float(truth.next_variance[position]),
                        "cap_active": bool(truth.cap_active[position]),
                        "model_version": engine.config.model_version,
                    },
                )


def iter_native(
    config, *, include_warmup=False, private_factors=False, chunk_size=32, scenario=None
):
    """Generate bounded blocks and yield (table path, record) for streaming JSONL."""
    engine = MarketEngine(config, scenario=scenario)
    if config.mode == "returns" and not private_factors:
        raise MarketError("Return-only native export requires explicit private factor output")
    yield from opening_records(engine, include_warmup)
    for block in engine.blocks(chunk_size):
        yield from block_records(engine, block, include_warmup, private_factors)


def publish_small_history(
    config, root, identity, *, include_warmup=False, private_factors=False, max_records=20_000
):
    """Publish a small native history through the existing private artifact interface."""
    if identity.config_sha256 != config.config_sha256:
        raise MarketError("Publication run identity does not match the F0 configuration")
    if type(max_records) is not int or max_records < 1:
        raise MarketError("Invalid small artifact record budget")
    buffers = {}
    for count, (table, row) in enumerate(
        iter_native(config, include_warmup=include_warmup, private_factors=private_factors), 1
    ):
        if count > max_records:
            raise MarketError("Small history record budget exceeded; stream iter_native instead")
        buffers.setdefault(table, bytearray()).extend(canonical_line(row))
    return publish_artifact(root, identity, {table: bytes(data) for table, data in buffers.items()})
