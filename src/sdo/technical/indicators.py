"""Bounded rolling windows and true-change Wilder state on complete bars."""

from dataclasses import dataclass

import numpy as np

METHOD = "sdo-technical-v1"
RETURN_FIELDS = {
    1: "tech_day_return",
    5: "stock_r1w",
    21: "stock_r1m",
    63: "stock_r3m",
    252: "stock_r1y",
}


@dataclass(frozen=True, slots=True)
class Field:
    minimum: int
    unit: str
    history: str = "price"


FIELDS = {
    "close": Field(1, "USD/share"),
    **{name: Field(n + 1, "decimal") for n, name in RETURN_FIELDS.items()},
    **{f"sma{n}": Field(n, "USD/share") for n in (20, 50, 200)},
    "momentum10d": Field(11, "USD/share"),
    **{
        name: Field(20, "USD/share")
        for name in ("range_high", "range_low", "upper", "lower", "basis")
    },
    **{
        f"rolling_{side}_{period}": Field(n, "USD/share")
        for side in ("high", "low")
        for period, n in (("1m", 21), ("52w", 252))
    },
    "prior_breakout_high": Field(21, "flag"),
    "prior_breakout_low": Field(21, "flag"),
    "tech_rvol": Field(21, "ratio", "volume"),
    "traded_value_30d": Field(30, "USD", "volume"),
    "etf_volatility": Field(21, "decimal", "fund"),
    "rsi": Field(15, "points", "wilder"),
    "atr": Field(15, "USD/share", "wilder"),
    "atrp": Field(15, "decimal", "wilder"),
    "plus": Field(15, "points", "wilder"),
    "minus": Field(15, "points", "wilder"),
    "adx": Field(28, "points", "wilder"),
    "dmi_balance": Field(15, "ratio", "wilder"),
    "sma50_atr_distance": Field(50, "ATR", "wilder"),
    "aum": Field(1, "USD", "fund"),
    "flow_1m": Field(21, "USD", "fund"),
    "flow_3m": Field(63, "USD", "fund"),
    "nav_performance": Field(22, "decimal", "fund"),
}


def _ratio(num, den):
    return np.divide(num, den, out=np.full(np.shape(num), np.nan), where=den > 0)


class IndicatorState:
    """One ring and per-entity recursive states, growing only with the universe size."""

    def __init__(self, entities):
        self.ring = np.full((253, entities, 5), np.nan)
        self.position = -1
        self.age = np.zeros(entities, dtype=int)
        self.volume_age = np.zeros(entities, dtype=int)
        self.sums = np.zeros((5, entities))
        self.smooth = np.full((5, entities), np.nan)
        self.dx_sum = np.zeros(entities)
        self.adx = np.full(entities, np.nan)

    def tail(self, count, field):
        end = self.position
        return self.ring[np.arange(end - count + 1, end + 1) % len(self.ring), :, field]

    def advance(self, current, *, emit=True):
        prev = self.ring[self.position]
        valid = np.isfinite(current[:, 3])
        paired = valid & np.isfinite(prev[:, 3])
        self.age = np.where(valid, self.age + 1, 0)
        self.volume_age = np.where(valid & np.isfinite(current[:, 4]), self.volume_age + 1, 0)
        close, past = current[:, 3], prev[:, 3]
        with np.errstate(over="ignore", invalid="ignore", divide="ignore", under="ignore"):
            change = close - past
            up, down = current[:, 1] - prev[:, 1], prev[:, 2] - current[:, 2]
            true_range = np.maximum.reduce(
                (
                    current[:, 1] - current[:, 2],
                    np.abs(current[:, 1] - past),
                    np.abs(current[:, 2] - past),
                )
            )
            incoming = np.stack(
                (
                    np.maximum(change, 0),
                    np.maximum(-change, 0),
                    true_range,
                    np.where((up > down) & (up > 0), up, 0),
                    np.where((down > up) & (down > 0), down, 0),
                )
            )
            self.sums[:, ~paired] = 0
            self.smooth[:, ~paired] = np.nan
            seeding = paired & (self.age <= 15)
            self.sums[:, seeding] += incoming[:, seeding]
            seeded = self.age == 15
            self.smooth[:, seeded] = self.sums[:, seeded] / 14
            rolling = paired & (self.age > 15)
            before = self.smooth[:, rolling]
            self.smooth[:, rolling] = before + (incoming[:, rolling] - before) / 14
            gain, loss, atr, dm_plus, dm_minus = self.smooth
            plus, minus = _ratio(dm_plus, atr) * 100, _ratio(dm_minus, atr) * 100
            plus[atr == 0], minus[atr == 0] = 0, 0
            balance = _ratio(plus - minus, plus + minus)
            balance[plus + minus == 0] = 0
            dx = 100 * np.abs(balance)
            self.dx_sum[~paired] = 0
            self.adx[~paired] = np.nan
            accumulating = (self.age >= 15) & (self.age <= 28)
            self.dx_sum[accumulating] += dx[accumulating]
            self.adx[self.age == 28] = self.dx_sum[self.age == 28] / 14
            established = self.age > 28
            self.adx[established] += (dx[established] - self.adx[established]) / 14
            rsi = 100 * _ratio(gain, gain + loss)
            rsi[gain + loss == 0] = 50
        self.position = (self.position + 1) % len(self.ring)
        self.ring[self.position] = current
        if not emit:
            return None
        with np.errstate(over="ignore", invalid="ignore", divide="ignore", under="ignore"):
            result = self._rolling(close, current[:, 4])
            result.update(
                rsi=rsi,
                atr=atr.copy(),
                atrp=_ratio(atr, close),
                plus=plus,
                minus=minus,
                adx=self.adx.copy(),
                dmi_balance=balance,
                sma50_atr_distance=_ratio(close - result["sma50"], atr),
            )
        return result

    def _rolling(self, close, volume):
        values = {"close": close.copy()}
        for n, name in RETURN_FIELDS.items():
            p = self.ring[(self.position - n) % len(self.ring), :, 3]
            values[name] = _ratio(close, p) - 1
        for n in (20, 50, 200):
            values[f"sma{n}"] = self.tail(n, 3).mean(axis=0)
        values["momentum10d"] = close - self.ring[(self.position - 10) % len(self.ring), :, 3]
        for n, hi, lo in (
            (20, "range_high", "range_low"),
            (21, "rolling_high_1m", "rolling_low_1m"),
            (252, "rolling_high_52w", "rolling_low_52w"),
        ):
            values[hi], values[lo] = self.tail(n, 1).max(axis=0), self.tail(n, 2).min(axis=0)
        sd = self.tail(20, 3).std(axis=0)
        values["basis"] = values["sma20"]
        values["upper"], values["lower"] = values["basis"] + 2 * sd, values["basis"] - 2 * sd
        values["prior_breakout_high"] = (close > self.tail(21, 1)[:-1].max(axis=0)).astype(float)
        values["prior_breakout_low"] = (close < self.tail(21, 2)[:-1].min(axis=0)).astype(float)
        values["tech_rvol"] = _ratio(volume, self.tail(21, 4)[:-1].mean(axis=0))
        values["traded_value_30d"] = (self.tail(30, 3) * self.tail(30, 4)).mean(axis=0)
        values["etf_volatility"] = np.diff(np.log(self.tail(21, 3)), axis=0).std(axis=0)
        values["nav_performance"] = values["stock_r1m"]
        return values
