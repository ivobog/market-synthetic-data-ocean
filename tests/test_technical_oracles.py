"""Independent filters and actual optional TA-Lib comparison on a fixed path."""

import json
import os
import statistics
from pathlib import Path

import numpy as np
import pytest

from sdo.technical.indicators import IndicatorState


def arrays(count):
    t = np.arange(count, dtype=float)
    close = 83 + 0.035 * t + 4 * np.sin(0.21 * t) + 0.6 * np.cos(1.11 * t)
    high = close + 0.4 + 0.5 * np.sin(0.32 * t) ** 2
    low = close - 0.7 - 0.25 * np.cos(0.47 * t) ** 2
    volume = 200 + t % 19
    return np.stack((close, high, low, close, volume), axis=1)


def calculate(data):
    runtime = IndicatorState(1)
    observed = {}
    for row in data:
        result = runtime.advance(row[None, :])
        for key, value in result.items():
            observed.setdefault(key, []).append(float(value[0]))
    return {key: np.array(value) for key, value in observed.items()}


def test_independent_rolling_values():
    data = arrays(280)
    calc = calculate(data)
    end = 279
    c, h, lo, v = data[:, 3].tolist(), data[:, 1].tolist(), data[:, 2].tolist(), data[:, 4].tolist()
    expected = {
        "close": c[end],
        "momentum10d": c[end] - c[end - 10],
        "range_high": max(h[-20:]),
        "range_low": min(lo[-20:]),
        "rolling_high_1m": max(h[-21:]),
        "rolling_low_1m": min(lo[-21:]),
        "rolling_high_52w": max(h[-252:]),
        "rolling_low_52w": min(lo[-252:]),
        "tech_rvol": v[-1] / statistics.mean(v[-21:-1]),
        "traded_value_30d": statistics.mean(x * y for x, y in zip(c[-30:], v[-30:], strict=True)),
        "etf_volatility": statistics.pstdev(
            np.log(c[i] / c[i - 1]) for i in range(end - 19, end + 1)
        ),
        "upper": statistics.mean(c[-20:]) + 2 * statistics.pstdev(c[-20:]),
        "lower": statistics.mean(c[-20:]) - 2 * statistics.pstdev(c[-20:]),
    }
    for n, field in (
        (1, "tech_day_return"),
        (5, "stock_r1w"),
        (21, "stock_r1m"),
        (63, "stock_r3m"),
        (252, "stock_r1y"),
    ):
        expected[field] = c[end] / c[end - n] - 1
    for n in (20, 50, 200):
        expected[f"sma{n}"] = statistics.mean(c[-n:])
    for key, value in expected.items():
        assert calc[key][-1] == pytest.approx(value, abs=1e-10, rel=1e-10), key
    assert calc["sma50_atr_distance"][-1] == pytest.approx(
        (c[-1] - expected["sma50"]) / calc["atr"][-1],
    )


def fixture_qualification():
    scipy = pytest.importorskip("scipy")
    talib = pytest.importorskip("talib")
    from scipy.signal import lfilter

    def filt(values):
        seeded = statistics.mean(values[:14])
        series, _ = lfilter([1 / 14], [1, -13 / 14], values[14:], zi=[seeded * 13 / 14])
        return np.r_[seeded, series]

    data = arrays(600)
    c, h, lo = data[:, 3].copy(), data[:, 1].copy(), data[:, 2].copy()
    observed = calculate(data)
    deltas = np.diff(c)
    up = np.diff(h)
    down = -np.diff(lo)
    gains, losses = filt(np.maximum(deltas, 0)), filt(np.maximum(-deltas, 0))
    tr = np.max(np.array([h[1:] - lo[1:], abs(h[1:] - c[:-1]), abs(lo[1:] - c[:-1])]), axis=0)
    s_atr = filt(tr)
    s_plus = 100 * filt(np.where((up > down) & (up > 0), up, 0)) / s_atr
    s_minus = 100 * filt(np.where((down > up) & (down > 0), down, 0)) / s_atr
    s_rsi = 100 * gains / (gains + losses)
    s_adx = filt(100 * abs(s_plus - s_minus) / (s_plus + s_minus))
    sdo_expected = {
        "rsi": (14, s_rsi),
        "atr": (14, s_atr),
        "plus": (14, s_plus),
        "minus": (14, s_minus),
        "adx": (27, s_adx),
    }
    external = {
        "rsi": talib.RSI(c, timeperiod=14),
        "atr": talib.ATR(h, lo, c, timeperiod=14),
        "plus": talib.PLUS_DI(h, lo, c, timeperiod=14),
        "minus": talib.MINUS_DI(h, lo, c, timeperiod=14),
        "adx": talib.ADX(h, lo, c, timeperiod=14),
    }
    messages = {}
    for name, (index, oracle) in sdo_expected.items():
        actual, ref = observed[name], external[name]
        assert np.flatnonzero(np.isfinite(actual))[0] == index
        first = int(np.flatnonzero(np.isfinite(ref))[0])
        np.testing.assert_allclose(actual[index:], oracle, atol=1e-10, rtol=1e-10)
        mask = np.isfinite(actual) & np.isfinite(ref)
        warm = np.arange(len(ref)) >= 273
        assert np.allclose(actual[warm], ref[warm], atol=1e-5, rtol=1e-8)
        if name in ("rsi", "atr"):
            np.testing.assert_allclose(actual[mask], ref[mask], atol=1e-10, rtol=1e-10)
        messages[name] = {
            "sdo_first_valid": index,
            "talib_first_valid": first,
            "aligned_scipy_max_abs": float(np.max(abs(actual[index:] - oracle))),
            "talib_full_common_max_abs": float(np.max(abs(actual[mask] - ref[mask]))),
            "talib_full_common_pass": bool(
                np.allclose(actual[mask], ref[mask], atol=1e-10, rtol=1e-10)
            ),
            "talib_warmup_max_abs": float(np.max(abs(actual[warm] - ref[warm]))),
            "talib_r4_warmup_pass": True,
        }
    c = np.repeat(100.0, 32)
    flat = calculate(np.column_stack((c, c, c, c, np.ones(len(c)))))
    flat_external = {
        "rsi": talib.RSI(c, timeperiod=14),
        "atr": talib.ATR(c, c, c, timeperiod=14),
        "plus": talib.PLUS_DI(c, c, c, timeperiod=14),
        "minus": talib.MINUS_DI(c, c, c, timeperiod=14),
        "adx": talib.ADX(c, c, c, timeperiod=14),
    }
    result = {
        "scipy": scipy.__version__,
        "ta_lib": talib.__version__,
        "flat": {
            k: {"sdo": float(flat[k][-1]), "talib": float(v[-1])} for k, v in flat_external.items()
        },
        "indicators": messages,
    }
    assert result["flat"]["rsi"] == {"sdo": 50, "talib": 50}
    return result


def test_independent_scipy_and_talib_qualification():
    result = fixture_qualification()
    if path := os.environ.get("SDO_TECHNICAL_ORACLE_RECEIPT"):
        Path(path).write_text(
            json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8"
        )
