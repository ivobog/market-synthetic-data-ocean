import math
from itertools import product

import numpy as np
import pytest
from test_f0_helpers import config

from sdo.market import MarketEngine, MarketError
from sdo.market.engine import daily_bar


def test_one_issuer_one_sector_zero_innovation_hand_case(monkeypatch):
    keep = {"exchange:XNYS", "sector:XLK", "issuer:SYN000001", "listing:SYN000001:XNYS"}

    def single_issuer(data):
        world = data["experiment"]
        world["universe"] = [row for row in world["universe"] if row["entity_id"] in keep]

    engine = MarketEngine(config(horizon=1, change=single_issuer))
    monkeypatch.setattr(engine, "_draw", lambda key, method, count: np.zeros(count))
    block = engine.advance(1)
    (row,) = block.bars
    assert engine.sectors == ("sector:XLK",) and len(engine.listings) == 1
    assert block.indices == range(0, 1)
    assert engine.initial_closes.tolist() == [100.0]
    opened = 100.0 * math.exp(0.00005)
    closed = 100.0 * math.exp(0.0002)
    np.testing.assert_allclose(
        [row.open[0], row.high[0], row.low[0], row.close[0]],
        [opened, closed, opened, closed],
        atol=1e-10,
        rtol=1e-10,
    )
    assert row.volume.tolist() == [100300]
    assert block.log_returns[0, 0] == pytest.approx(0.0002)


def test_reference_covariance_from_exhaustive_orthogonal_signs(monkeypatch):
    engine = MarketEngine(config(horizon=64))
    signs = np.array(list(product((-1.0, 1.0), repeat=6)))
    keys = [("market", "market:F0", "innovation")]
    keys += [("sector", name, "innovation") for name in engine.sectors]
    keys += [("issuer", row.issuer_id, "innovation") for row in engine.listings]
    draws = dict(zip(keys, signs.T, strict=True))
    monkeypatch.setattr(engine, "_draw", lambda key, method, count: draws.get(key, np.zeros(count)))
    returns = engine.advance(len(signs)).log_returns
    observed = np.cov(returns, ddof=0)
    independent = np.array(
        [
            [0.000438, 0.000149, 0.000100],
            [0.000149, 0.000438, 0.000100],
            [0.000100, 0.000100, 0.000438],
        ]
    )
    np.testing.assert_allclose(returns.mean(axis=1), 0.0002, atol=1e-10, rtol=1e-10)
    np.testing.assert_allclose(observed, independent, atol=1e-10, rtol=1e-10)
    np.testing.assert_allclose(np.sqrt(observed[0, 0]), math.sqrt(0.000438))
    np.testing.assert_allclose(
        np.corrcoef(returns)[0, 1:], [0.000149 / 0.000438, 0.000100 / 0.000438]
    )


def test_fixed_nonunit_path_ohlcv_and_return_components(monkeypatch):
    f0 = {
        "issuer_overrides": {
            "issuer:SYN000001": {
                "beta_market": 0.50,
                "beta_sector": -1.5,
                "sigma_issuer": 0.025,
                "daily_log_drift": 0.003,
            }
        }
    }
    engine = MarketEngine(config(horizon=3, f0=f0))
    paths = {
        ("market", "market:F0", "innovation"): [0, 1, -1],
        ("sector", "sector:XLK", "innovation"): [0, -1, 0.5],
        ("issuer", "issuer:SYN000001", "innovation"): [0, 0.4, -0.8],
    }
    obs = {"gap": 0.5, "upper-range": 0.4, "lower-range": 0.7, "volume": -0.2}

    def draw(key, method, count):
        if key[0] == "listing":
            return np.full(count, obs[key[2]])
        return np.array(paths.get(key, [0, 0, 0]), dtype=np.float64)

    monkeypatch.setattr(engine, "_draw", draw)
    np.testing.assert_array_equal(engine.initial_closes, [100.0, 100.0, 100.0])
    block = engine.advance(3)
    previous = 100.0
    sigma = math.sqrt((0.5 * 0.010) ** 2 + (-1.5 * 0.007) ** 2 + 0.025**2)
    explicitly = [0.003, 0.003 + 0.005 + 0.0105 + 0.010, 0.003 - 0.005 - 0.00525 - 0.020]
    for i, (r, step) in enumerate(zip(explicitly, block.bars, strict=True)):
        gap = 0.25 * r + 0.002 * 0.5
        opened = previous * math.exp(gap)
        closed = previous * math.exp(r)
        high = max(opened, closed) * math.exp(0.25 * sigma * 0.4)
        low = min(opened, closed) * math.exp(-0.25 * sigma * 0.7)
        volume = round(100_000 * math.exp(-0.06) * (1 + 15 * abs(r)))
        calculated = [
            step.open[0],
            step.close[0],
            step.high[0],
            step.low[0],
            step.overnight[0],
            step.intraday[0],
            block.log_returns[0, i],
        ]
        np.testing.assert_allclose(
            calculated, [opened, closed, high, low, gap, r - gap, r], rtol=1e-10, atol=1e-10
        )
        assert step.volume[0] == volume
        assert step.overnight[0] + step.intraday[0] == pytest.approx(r)
        previous = closed


@pytest.mark.parametrize("initial_close", [1e-200, 2 * math.ulp(0.0)], ids=["tiny", "subnormal"])
def test_zero_scale_with_extreme_finite_loading_and_tiny_close(initial_close):
    f0 = {
        "sigma_market": 0,
        "sigma_sector": 0,
        "initial_close": initial_close,
        "issuer_defaults": {"sigma_issuer": 0, "beta_market": 1e250, "daily_log_drift": 0},
    }
    engine = MarketEngine(config(horizon=2, f0=f0))
    block = engine.advance(2)
    assert not np.any(block.log_returns)
    for bar in block.bars:
        np.testing.assert_allclose(bar.close, [initial_close] * 3, atol=0, rtol=1e-10)
        np.testing.assert_array_equal(bar.high, np.maximum(bar.open, bar.close))
        np.testing.assert_array_equal(bar.low, np.minimum(bar.open, bar.close))


@pytest.mark.parametrize(
    "parameters",
    [
        {"sigma_market": -1},
        {"sigma_sector": float("inf")},
        {"sigma_market": True},
        {"initial_close": 0},
        {"initial_close": -15},
        {"initial_uniform": 1},
        {"initial_uniform": True, "initial_close": 20},
        {"issuer_defaults": {"daily_log_drift": float("nan")}},
        {"issuer_defaults": {"beta_market": []}},
        {"issuer_defaults": {"sigma_issuer": -1}},
        {"issuer_overrides": {"issuer:SYNNO": {"beta_sector": 0}}},
        {"stress": True},
    ],
)
def test_invalid_parameters(parameters):
    with pytest.raises(MarketError):
        config(f0=parameters)


@pytest.mark.parametrize(
    ("field", "invalid"),
    [
        ("previous_close", -2),
        ("returns", 1000),
        ("returns", -1000),
        ("returns", float("nan")),
        ("volume_draw", 1e4),
        ("volume_draw", -1e4),
        ("upper", 1.01),
    ],
)
def test_bar_numerical_boundary(field, invalid):
    args = {
        name: np.array([0.0])
        for name in ("returns", "gap_draw", "upper", "lower", "volume_draw", "sigma_ref")
    }
    args.update(previous_close=np.array([100.0]), previous_log=np.array([math.log(100.0)]))
    args[field] = np.array([invalid])
    with pytest.raises(MarketError):
        daily_bar(**args)


@pytest.mark.parametrize(
    ("previous_close", "log_basis"),
    [(1e-100, 1e-200), (3 * math.ulp(0.0), 2 * math.ulp(0.0))],
    ids=["tiny", "adjacent-subnormal"],
)
def test_daily_bar_rejects_relative_price_disagreement(previous_close, log_basis):
    close = np.array([previous_close])
    log_close = np.array([math.log(log_basis)])
    zero = np.zeros(1)
    with pytest.raises(MarketError, match="Log-price recurrence does not reconcile"):
        daily_bar(close, log_close, zero, zero, zero, zero, zero, zero)


def test_overflow_poisoned_run_is_not_resumed_or_checkpointed():
    engine = MarketEngine(config(f0={"issuer_defaults": {"daily_log_drift": 1000}}))
    with pytest.raises(MarketError, match="Session index 0"):
        engine.advance(2)
    with pytest.raises(MarketError, match="failed"):
        engine.advance(1)
    with pytest.raises(MarketError, match="failed"):
        engine.checkpoint()


def test_zero_drift_return_only_and_separated_initial_price_streams():
    zero = {"issuer_defaults": {"daily_log_drift": 0}}
    got = MarketEngine(config(horizon=3, mode="returns", f0=zero))
    bars = MarketEngine(config(horizon=3, f0=zero | {"initial_uniform": True}))
    prices = bars.initial_closes
    assert all(20 <= close <= 125 for close in prices)
    np.testing.assert_array_equal(
        prices, MarketEngine(config(horizon=3, f0=zero | {"initial_uniform": True})).initial_closes
    )
    raw = got.advance(3)
    assert got.initial_closes is None and not raw.bars
    np.testing.assert_array_equal(raw.log_returns, bars.advance(3).log_returns)


def test_multiple_listings_per_issuer_rejected():
    def extra(data):
        row = next(e for e in data["experiment"]["universe"] if e["kind"] == "listing")
        data["experiment"]["universe"].append(
            row
            | {
                "entity_id": "listing:SYNNEW:XNYS",
                "symbol": "SYNNEW",
            }
        )

    with pytest.raises(MarketError, match="one listing per modeled issuer"):
        config(change=extra)
