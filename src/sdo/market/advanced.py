"""Versioned variance, innovation and regime mechanisms for the advanced models."""

from dataclasses import dataclass
from math import sqrt

import numpy as np

from .._contracts import fields, integer
from .spec import REGIME_MODELS, MarketError, number

T_DEGREES = 7
T_STANDARDIZE = sqrt(5 / 7)
T_WINSOR_SECOND_MOMENT = 0.9991600979968667
T_NORMALIZE = sqrt(T_WINSOR_SECOND_MOMENT)
T_BOUND = 8 / T_NORMALIZE
STRESS_PROBABILITY = 0.015 / 0.115
STRESS_RATIOS = np.array([2.5, 1.7, 1.25])
QUIET_SCALE = 1 / np.sqrt(1 - STRESS_PROBABILITY + STRESS_PROBABILITY * STRESS_RATIOS**2)
REGIME_SCALES = np.stack((QUIET_SCALE, QUIET_SCALE * STRESS_RATIOS))
REGIME_KEY = ("regime", "market:F0", "quiet-stress-v1")
LOG_SV_PHI = 0.96
LOG_SV_TAU = 0.18
LOG_SV_RHO = -0.55


def bounded_student_t(draws):
    """Standardize t7, winsorize its tails, and apply its fixed second moment."""
    if not np.all(np.isfinite(draws)):
        raise MarketError("Nonfinite Student-t draw")
    return np.clip(draws * T_STANDARDIZE, -8, 8) / T_NORMALIZE


def bounded_standard_uniform(draws):
    """A standardized uniform draw with support inside the advanced gap bound."""
    return sqrt(3) * (2 * draws - 1)


def next_regime(current, uniform):
    """State zero is quiet. Boundary uniforms belong to the upper interval."""
    return int(uniform >= (0.985 if current == 0 else 0.1))


@dataclass(frozen=True, slots=True)
class VarianceRecurrence:
    alpha: float
    beta: float
    gamma: float

    def __post_init__(self):
        for key in ("alpha", "beta", "gamma"):
            object.__setattr__(self, key, number(getattr(self, key), key, 0))
        if self.alpha + self.beta + self.gamma / 2 >= 1:
            raise MarketError("Variance recurrence persistence must be below one")

    def candidate(self, state, residual, omega):
        """Compute the uncapped update from fixed, unscaled residuals."""
        with np.errstate(over="ignore", invalid="ignore", under="ignore"):
            candidate = (
                omega + self.beta * state + (self.alpha + self.gamma * (residual < 0)) * residual**2
            )
        if not np.all(np.isfinite(candidate) & (candidate > 0)):
            raise MarketError("Variance candidate must be finite and positive before capping")
        return candidate

    def step(self, state, residual, omega, cap):
        candidate = self.candidate(state, residual, omega)
        if cap is None:
            return candidate, candidate, False
        return candidate, np.minimum(candidate, cap), candidate > cap


SYMMETRIC = VarianceRecurrence(0.09, 0.87, 0)
ASYMMETRIC = VarianceRecurrence(0.06, 0.87, 0.06)


@dataclass(frozen=True, slots=True)
class AdvancedBlock:
    variance: np.ndarray
    latent: np.ndarray
    candidate: np.ndarray
    next_variance: np.ndarray
    cap_active: np.ndarray
    regime: np.ndarray | None
    range_volatility: np.ndarray | None


class AdvancedState:
    """One variance state per stable factor and one independent market regime."""

    def __init__(self, engine, factor_keys, scales):
        self.model = engine.config.experiment.model.id
        parameters = engine.config.advanced
        self.scaling = parameters.regime_scaling
        self.factor_keys = factor_keys
        self.sector_end = 1 + len(engine.sectors)
        self.listing_sector = np.asarray(engine._listing_sector) + 1
        self.recurrence = SYMMETRIC if self.model in {"F1", "F2"} else ASYMMETRIC
        with np.errstate(over="ignore", under="ignore", invalid="ignore"):
            self.nominal = np.square(scales)
            self.omega = 0.04 * self.nominal
            self.cap = (
                None
                if parameters.cap_multiplier is None
                else parameters.cap_multiplier * self.nominal
            )
        for value in (self.nominal, self.omega, self.cap):
            if value is not None and not np.all(np.isfinite(value) & (value > 0)):
                raise MarketError(
                    "Advanced nominal variance, omega and cap must be finite and positive"
                )
        self.regime = 0 if self.model in REGIME_MODELS else None
        if self.regime is not None:
            engine._add(REGIME_KEY)
        self.cap_counts = np.zeros(len(scales), dtype=np.int64)
        self.state = self.nominal.copy()
        if self.model == "F6":
            self.log_mean = np.log(self.nominal) - 0.5 * LOG_SV_TAU**2 / (1 - LOG_SV_PHI**2)
            self.state = self.log_mean.copy()
            self.sv_keys = tuple(
                (component, entity, "log-sv-shock-v1") for component, entity, _ in factor_keys
            )
            for key in self.sv_keys:
                engine._add(key)
            self._valid_log_variance(self.state)

    @staticmethod
    def _valid_log_variance(value):
        with np.errstate(over="ignore", under="ignore", invalid="ignore"):
            variance = np.exp(value)
        if not np.all(np.isfinite(variance) & (variance > 0)):
            raise MarketError("Log-SV variance must be finite and positive")
        return variance

    def block(self, engine, count):
        if self.model in {"F1", "F6"}:
            draws = np.stack(
                [engine._draw(key, "standard_normal", count) for key in self.factor_keys]
            )
        else:
            draws = bounded_student_t(
                np.stack([engine._draw(key, "standard_t", count) for key in self.factor_keys])
            )
        noise = (
            np.stack([engine._draw(key, "standard_normal", count) for key in self.sv_keys])
            if self.model == "F6"
            else None
        )
        uniforms = None if self.regime is None else engine._draw(REGIME_KEY, "random", count)
        labels = None if uniforms is None else np.empty(count, dtype=np.int8)
        variance, latent, candidate, following, output = (np.empty_like(draws) for _ in range(5))
        active = np.zeros(draws.shape, dtype=bool)
        ranges = np.empty((len(engine.listings), count)) if engine.config.mode == "bars" else None
        for slot in range(count):
            z = draws[:, slot]
            if noise is None:
                h = self.state
                shock = np.sqrt(h) * z
                raw_h, next_h, active[:, slot] = self.recurrence.step(
                    h, shock, self.omega, self.cap
                )
                self.state = next_h
            else:
                h = self._valid_log_variance(self.state)
                shock = np.sqrt(h) * z
                self.state = (
                    self.log_mean
                    + LOG_SV_PHI * (self.state - self.log_mean)
                    + LOG_SV_TAU * (LOG_SV_RHO * z + sqrt(1 - LOG_SV_RHO**2) * noise[:, slot])
                )
                raw_h = next_h = self._valid_log_variance(self.state)
            variance[:, slot], latent[:, slot] = h, shock
            candidate[:, slot], following[:, slot] = raw_h, next_h

            market_scale = sector_scale = issuer_scale = 1.0
            if labels is not None:
                labels[slot] = self.regime
                if self.scaling:
                    market_scale, sector_scale, issuer_scale = REGIME_SCALES[self.regime]
                self.regime = next_regime(self.regime, uniforms[slot])
            with np.errstate(over="ignore", invalid="ignore", under="ignore"):
                output[0, slot] = shock[0] * market_scale
                output[1 : self.sector_end, slot] = shock[1 : self.sector_end] * sector_scale
                output[self.sector_end :, slot] = shock[self.sector_end :] * issuer_scale
                if ranges is not None:
                    ranges[:, slot] = np.hypot(
                        np.hypot(
                            engine.beta_market * market_scale * np.sqrt(h[0]),
                            engine.beta_sector * sector_scale * np.sqrt(h[self.listing_sector]),
                        ),
                        issuer_scale * np.sqrt(h[self.sector_end :]),
                    )
        self.cap_counts += np.sum(active, axis=1)
        truth = AdvancedBlock(variance, latent, candidate, following, active, labels, ranges)
        return output[0], output[1 : self.sector_end], output[self.sector_end :], truth

    def checkpoint(self):
        return {
            "regime": self.regime,
            "state": self.state.tolist(),
            "cap_counts": self.cap_counts.tolist(),
        }

    def restore(self, value, transitions):
        data = fields(value, {"regime", "state", "cap_counts"})
        if self.regime is None:
            if data["regime"] is not None:
                raise MarketError("Unexpected checkpoint regime")
        else:
            self.regime = integer(data["regime"], "checkpoint regime", 0, 1)
        sizes = []
        for key in ("state", "cap_counts"):
            row = data[key]
            if type(row) is not list or len(row) != len(self.nominal):
                raise MarketError("Advanced checkpoint state shape mismatch")
            sizes.append(row)
        state, counts = sizes
        restored = np.array([number(x, "checkpoint variance state") for x in state])
        maximum = 0 if self.cap is None else transitions
        cap_counts = np.array([integer(x, "checkpoint cap count", 0, maximum) for x in counts])
        if self.model == "F6":
            self._valid_log_variance(restored)
        elif np.any(restored < self.omega) or (
            self.cap is not None and np.any(restored > self.cap)
        ):
            raise MarketError("Checkpoint variance outside its domain")
        if not transitions and (not np.array_equal(self.state, restored) or self.regime == 1):
            raise MarketError("Checkpoint changed initial advanced state")
        self.state, self.cap_counts = restored, cap_counts
