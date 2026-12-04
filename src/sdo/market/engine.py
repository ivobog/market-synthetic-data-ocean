"""Direct factors, daily price state and bounded market continuation."""

import math
from dataclasses import dataclass

import numpy as np

from .._contracts import canonical_json, digest, fields, integer, strict_json
from ..rng import SemanticStream
from .advanced import T_DEGREES, AdvancedBlock, AdvancedState, bounded_standard_uniform
from .spec import BASE_VOLUME, VOLUME_LIMIT, MarketConfig, MarketError, number

MAX_BLOCK = 256
MARKET_STREAM = ("market", "market:F0", "innovation")
OBSERVATION_PURPOSES = ("gap", "upper-range", "lower-range", "volume")


def _finite(values, name):
    if not np.all(np.isfinite(values)):
        raise MarketError(f"Nonfinite {name}")


@dataclass(frozen=True, slots=True)
class BarStep:
    previous_close: np.ndarray
    log_close: np.ndarray
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    volume: np.ndarray
    overnight: np.ndarray
    intraday: np.ndarray


def daily_bar(
    previous_close,
    previous_log,
    returns,
    gap_draw,
    upper,
    lower,
    volume_draw,
    sigma_ref,
    *,
    background_returns=None,
    earnings_opening=None,
    earnings_volume=None,
):
    """Keep scenario effects intraday and allow qualified pre-open price contributions."""
    gap_returns = returns if background_returns is None else background_returns
    for values, name in (
        (previous_close, "prior close"),
        (previous_log, "prior log close"),
        (returns, "return"),
        (gap_draw, "gap innovation"),
        (upper, "upper uniform"),
        (lower, "lower uniform"),
        (volume_draw, "volume innovation"),
        (sigma_ref, "reference volatility"),
    ):
        _finite(values, name)
    if background_returns is not None:
        _finite(background_returns, "background return")
    if earnings_opening is not None:
        _finite(earnings_opening, "pre-open earnings return")
    if earnings_volume is not None and not np.all(
        np.isfinite(earnings_volume) & (earnings_volume >= 1) & (earnings_volume <= 10)
    ):
        raise MarketError("Earnings volume multiplier outside [1, 10]")
    if np.any(previous_close <= 0) or np.any(sigma_ref < 0):
        raise MarketError("Invalid prior close or range volatility")
    if np.any((upper < 0) | (upper > 1) | (lower < 0) | (lower > 1)):
        raise MarketError("Range innovations must be in [0, 1]")
    with np.errstate(over="ignore", invalid="ignore", under="ignore"):
        overnight = 0.25 * gap_returns + 0.002 * gap_draw
        if earnings_opening is not None:
            np.add(overnight, earnings_opening, out=overnight, where=earnings_opening != 0)
        intraday = returns - overnight
        log_close = previous_log + returns
        opened = previous_close * np.exp(overnight)
        closed = np.exp(log_close)
        close_from_return = previous_close * np.exp(returns)
        high = np.maximum(opened, closed) * np.exp(0.25 * sigma_ref * upper)
        low = np.minimum(opened, closed) * np.exp(-0.25 * sigma_ref * lower)
        raw_volume = BASE_VOLUME * np.exp(0.30 * volume_draw) * (1 + 15 * np.abs(returns))
        if earnings_volume is not None:
            np.multiply(raw_volume, earnings_volume, out=raw_volume, where=earnings_volume != 1)
        volume = np.rint(raw_volume)
    for prices in (opened, closed, close_from_return, high, low):
        if not np.all(np.isfinite(prices) & (prices > 0)):
            raise MarketError("Price overflow, underflow to zero or invalid price")
    if not np.allclose(closed, close_from_return, rtol=1e-10, atol=0.0):
        raise MarketError("Log-price recurrence does not reconcile with close-to-close return")
    if not np.all((high >= np.maximum(opened, closed)) & (low <= np.minimum(opened, closed))):
        raise MarketError("Invalid OHLC containment")
    if not np.all(np.isfinite(raw_volume) & (raw_volume > 0) & (volume < VOLUME_LIMIT)):
        raise MarketError("Volume is outside the signed 64-bit share-count domain")
    _finite(np.stack((overnight, intraday)), "return decomposition")
    return BarStep(
        previous_close,
        log_close,
        opened,
        high,
        low,
        closed,
        volume.astype(np.int64),
        overnight,
        intraday,
    )


@dataclass(frozen=True, slots=True)
class MarketBlock:
    indices: range
    log_returns: np.ndarray  # listing x session, listing order fixed by ID
    market_factor: np.ndarray  # one row for the entire world
    sector_factors: np.ndarray  # sorted sector ID x session
    issuer_residuals: np.ndarray  # listing order, one listing per modeled issuer
    bars: tuple[BarStep, ...]  # session order, empty for return-only mode
    advanced: AdvancedBlock | None = None
    background_returns: np.ndarray | None = None
    earnings: tuple = ()


class MarketEngine:
    """Sequential state. Advance a complete block before reading its checkpoint."""

    def __init__(self, config: MarketConfig, *, scenario=None, response=None):
        if type(config) is not MarketConfig:
            raise MarketError("Expected a validated MarketConfig")
        self.config = config
        self.calendar = config.calendar()
        if scenario is not None:
            from ..scenario import Scenario

            if type(scenario) is not Scenario:
                raise MarketError("Expected a validated Scenario")
        self.scenario_identity = None if scenario is None else scenario.identity
        self.schedules = () if scenario is None else scenario.resolve(config, self.calendar)
        if response is not None:
            from ..earnings.plan import ResponsePlan

            if type(response) is not ResponsePlan:
                raise MarketError("Expected a qualified earnings response plan")
            response.validate_for(config)
        self.response = response if response is not None and response.enabled else None
        self.listings = config.listings
        self.sectors = tuple(sorted({listing.sector_id for listing in self.listings}))
        overrides = dict(config.parameters.issuer_overrides)
        weights = [
            overrides.get(row.issuer_id, config.parameters.issuer_defaults) for row in self.listings
        ]
        self._specific_scale = np.array([p.sigma_issuer for p in weights])
        self.beta_market = np.array([p.beta_market for p in weights])
        self.beta_sector = np.array([p.beta_sector for p in weights])
        self.drift = np.array([p.daily_log_drift for p in weights])
        self.sigma_ref = np.array(
            [
                math.hypot(
                    p.beta_market * config.parameters.sigma_market,
                    p.beta_sector * config.parameters.sigma_sector,
                    p.sigma_issuer,
                )
                for p in weights
            ]
        )
        _finite(self.sigma_ref, "model-implied range volatility")
        self._sector_index = {name: slot for slot, name in enumerate(self.sectors)}
        self._listing_sector = [self._sector_index[row.sector_id] for row in self.listings]
        self._streams = {}
        self._next = config.initial_index + 1
        self._failed = False
        self._initial = self._close = self._log = None
        self._add(MARKET_STREAM)
        for sector in self.sectors:
            self._add(("sector", sector, "innovation"))
        for row in self.listings:
            self._add(("issuer", row.issuer_id, "innovation"))
        self._advanced = None
        if config.advanced is not None:
            keys = tuple(self._streams)
            scales = [config.parameters.sigma_market]
            scales += [config.parameters.sigma_sector] * len(self.sectors)
            scales += self._specific_scale.tolist()
            self._advanced = AdvancedState(self, keys, scales)
        if config.mode == "bars":
            self._initialize_bars()

    def _add(self, name):
        stream = SemanticStream(self.config.experiment.random_key(*name))
        self._streams[name] = stream
        return stream.generator

    def _initialize_bars(self):
        prices = []
        for listing in self.listings:
            identifier = listing.entity_id
            prices.append(
                self._add(("listing", identifier, "initial-price")).uniform(20.0, 125.0)
                if self.config.parameters.initial_uniform
                else self.config.parameters.initial_close
            )
            for purpose in OBSERVATION_PURPOSES:
                self._add(("listing", identifier, purpose))
        self._initial = self._close = np.array(prices)
        self._log = np.log(self._close)

    @property
    def initial_closes(self):
        return None if self._initial is None else self._initial.copy()

    @property
    def next_index(self):
        return self._next

    @property
    def remaining(self):
        return max(0, self.config.stop_index - self._next)

    def _draw(self, key, method, count):
        generator = self._streams[key].generator
        if method == "standard_t":
            return generator.standard_t(T_DEGREES, size=count)
        return getattr(generator, method)(count)

    def _factor_block(self, count):
        p = self.config.parameters
        with np.errstate(over="ignore", invalid="ignore", under="ignore"):
            market = p.sigma_market * self._draw(MARKET_STREAM, "standard_normal", count)
            sector = p.sigma_sector * np.stack(
                [
                    self._draw(("sector", key, "innovation"), "standard_normal", count)
                    for key in self.sectors
                ]
            )
            residual = self._specific_scale[:, None] * np.stack(
                [
                    self._draw(("issuer", row.issuer_id, "innovation"), "standard_normal", count)
                    for row in self.listings
                ]
            )
            total = (
                self.drift[:, None]
                + self.beta_market[:, None] * market
                + self.beta_sector[:, None] * sector[self._listing_sector]
                + residual
            )
        for name, values in (
            ("market", market),
            ("sector", sector),
            ("issuer residual", residual),
            ("total return", total),
        ):
            _finite(values, name)
        return market, sector, residual, total

    def _bars(self, total, count, ranges=None, background=None, earnings=None):
        draws = []
        for purpose in OBSERVATION_PURPOSES:
            normal_purpose = purpose in {"gap", "volume"}
            method = "standard_normal" if normal_purpose and ranges is None else "random"
            values = np.stack(
                [
                    self._draw(("listing", row.entity_id, purpose), method, count)
                    for row in self.listings
                ]
            )
            draws.append(
                bounded_standard_uniform(values)
                if normal_purpose and ranges is not None
                else values
            )
        steps = []
        for offset in range(count):
            try:
                row = daily_bar(
                    self._close,
                    self._log,
                    total[:, offset],
                    *(values[:, offset] for values in draws),
                    self.sigma_ref if ranges is None else ranges[:, offset],
                    background_returns=None if background is None else background[:, offset],
                    earnings_opening=None if earnings is None else earnings[0][:, offset],
                    earnings_volume=None if earnings is None else earnings[1][:, offset],
                )
            except MarketError as exc:
                raise MarketError(f"Session index {self._next + offset}: {exc}") from exc
            self._log, self._close = row.log_close, row.close
            steps.append(row)
        # Results may be transformed by callers; stop them from mutating live price state.
        self._log, self._close = self._log.copy(), self._close.copy()
        return tuple(steps)

    def advance(self, count):
        """Generate the next bounded block in chronological order."""
        if self._failed:
            raise MarketError("A failed F0 run cannot be continued")
        if type(count) is not int or not 1 <= count <= min(self.remaining, MAX_BLOCK):
            raise MarketError("Block size exceeds the range of available F0 transitions")
        indices = range(self._next, self._next + count)
        try:
            truth = None
            if self._advanced is None:
                market, sector, residual, total = self._factor_block(count)
            else:
                market, sector, residual, truth = self._advanced.block(self, count)
                with np.errstate(over="ignore", invalid="ignore", under="ignore"):
                    total = (
                        self.drift[:, None]
                        + self.beta_market[:, None] * market
                        + self.beta_sector[:, None] * sector[self._listing_sector]
                        + residual
                    )
                _finite(total, "advanced total return")
            background, effects, attribution = None, None, ()
            scenario_delta = self._scenario_delta(indices)
            if scenario_delta is not None or self.response is not None:
                background = total
                total = total.copy()
            if scenario_delta is not None:
                self._add_returns(total, scenario_delta)
            if self.response is not None:
                change, opening, volume, attribution = self.response.block(indices)
                self._add_returns(total, change)
                effects = opening, volume
            ranges = None if truth is None else truth.range_volatility
            bars = (
                self._bars(total, count, ranges, background, effects)
                if self.config.mode == "bars"
                else ()
            )
        except MarketError:
            self._failed = True
            raise
        self._next += count
        return MarketBlock(
            indices, total, market, sector, residual, bars, truth, background, attribution
        )

    @staticmethod
    def _add_returns(total, delta):
        with np.errstate(over="ignore", invalid="ignore", under="ignore"):
            np.add(total, delta, out=total, where=delta != 0)
        _finite(total, "combined market return")

    def _scenario_delta(self, indices):
        delta = None
        for schedule in self.schedules:
            first = max(indices.start, schedule.start)
            stop = min(indices.stop, schedule.stop)
            rule = schedule.assignment
            if rule.enabled and rule.log_return != 0 and first < stop:
                if delta is None:
                    delta = np.zeros((len(self.listings), len(indices)))
                delta[list(schedule.positions), first - indices.start : stop - indices.start] += (
                    rule.log_return
                )
        return delta

    def blocks(self, chunk_size=32):
        integer(chunk_size, "F0 chunk size", 1, MAX_BLOCK)
        while self.remaining:
            yield self.advance(min(self.remaining, chunk_size))

    def _cursor(self, name):
        return 1 if name[2] == "initial-price" else self._next - self.config.initial_index - 1

    def checkpoint(self):
        """Serialize actual streams, cursor and, for bar mode, the last close state."""
        if self._failed:
            raise MarketError("A failed F0 run cannot be checkpointed")
        streams = {}
        for name, stream in self._streams.items():
            key = self.config.experiment.random_key(*name)
            streams[key.key_sha256] = strict_json(stream.checkpoint(cursor=self._cursor(name)))
        payload = {
            "schema_version": 1,
            "calculation": self.config.calculation,
            "config_sha256": self.config.config_sha256,
            "next_index": self._next,
            "streams": streams,
            "close": None if self._close is None else self._close.tolist(),
            "log_close": None if self._log is None else self._log.tolist(),
        }
        if self._advanced is not None:
            payload["schema_version"] = 2
            payload["advanced"] = self._advanced.checkpoint()
        if self.scenario_identity is not None:
            payload["scenario_sha256"] = self.scenario_identity
        if self.response is not None:
            payload["earnings_sha256"] = self.response.identity
        return canonical_json(payload | {"integrity_sha256": digest(canonical_json(payload))})

    @classmethod
    def restore(cls, config, checkpoint, *, scenario=None, response=None):
        """Resume the same run, validating the full stream population and price cursor."""
        try:
            schema = 1 if config.advanced is None else 2
            engine = cls(config, scenario=scenario, response=response)
            data = fields(
                strict_json(checkpoint),
                {
                    "schema_version",
                    "calculation",
                    "config_sha256",
                    "next_index",
                    "streams",
                    "close",
                    "log_close",
                    "integrity_sha256",
                }
                | ({"advanced"} if schema == 2 else set())
                | ({"scenario_sha256"} if scenario is not None else set()),
                {"earnings_sha256"} if engine.response is not None else set(),
            )
            if data.pop("integrity_sha256") != digest(canonical_json(data)):
                raise MarketError("F0 checkpoint integrity mismatch")
            integer(data["schema_version"], "schema_version", schema, schema)
            if (
                data["calculation"] != config.calculation
                or data["config_sha256"] != config.config_sha256
            ):
                raise MarketError("F0 checkpoint configuration mismatch")
            if data.get("scenario_sha256") != engine.scenario_identity:
                raise MarketError("F0 checkpoint scenario mismatch")
            if data.get("earnings_sha256") != (
                None if engine.response is None else engine.response.identity
            ):
                raise MarketError("Market checkpoint earnings plan mismatch")
            engine._next = integer(
                data["next_index"], "next_index", engine._next, max(engine._next, config.stop_index)
            )
            if config.mode == "bars":
                for name in ("close", "log_close"):
                    row = data[name]
                    if type(row) is not list or len(row) != len(engine.listings):
                        raise MarketError("F0 checkpoint has invalid price shape")
                    data[name] = np.array([number(x, name) for x in row])
                engine._close, engine._log = data["close"], data["log_close"]
                with np.errstate(over="ignore", invalid="ignore", under="ignore"):
                    expected = np.exp(engine._log)
                if not np.all(
                    np.isfinite(expected) & (expected > 0) & (engine._close > 0)
                ) or not np.allclose(engine._close, expected, rtol=1e-10, atol=0.0):
                    raise MarketError("F0 checkpoint price state does not reconcile")
                if engine._next == config.initial_index + 1 and (
                    not np.array_equal(engine._close, engine._initial)
                    or not np.array_equal(engine._log, np.log(engine._initial))
                ):
                    raise MarketError("F0 checkpoint altered the initial quote state")
            elif data["close"] is not None or data["log_close"] is not None:
                raise MarketError("Return-only checkpoints cannot carry price state")
            if engine._advanced is not None:
                transitions = engine._next - config.initial_index - 1
                engine._advanced.restore(data["advanced"], transitions)
            keys = {name: config.experiment.random_key(*name) for name in engine._streams}
            streams = fields(data["streams"], {key.key_sha256 for key in keys.values()})
            for name, key in keys.items():
                engine._streams[name], _ = SemanticStream.restore(
                    key,
                    canonical_json(streams[key.key_sha256]),
                    expected_cursor=engine._cursor(name),
                )
            return engine
        except (ValueError, TypeError) as exc:
            raise MarketError(str(exc)) from exc
