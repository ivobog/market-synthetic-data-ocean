"""Versioned hypotheses, scores and evaluator-only contributions."""

import math
from dataclasses import dataclass
from enum import StrEnum

from ..rng import MAX_SEED, SemanticKey, SemanticStream

METHOD = "sdo-earnings-response-v1"
SUPPORT = 60


class ResponseError(ValueError):
    """The earnings-response request is outside its qualified domain."""


class Mechanism(StrEnum):
    DISABLED = "disabled"
    EFFICIENT = "efficient"
    PEAD = "pead"
    REVERSAL = "reversal"
    RISK = "risk"
    ATTENTION = "attention"
    REVISION = "revision"
    PEER = "peer"
    VOL_VOLUME = "vol_volume"


@dataclass(frozen=True, slots=True)
class ResponsePolicy:
    seed: int
    mechanism: Mechanism = Mechanism.EFFICIENT

    def __post_init__(self):
        if type(self.mechanism) is not Mechanism:
            raise ResponseError("Specify one supported earnings-response mechanism")
        if type(self.seed) is not int or not 0 <= self.seed <= MAX_SEED:
            raise ResponseError("Invalid private earnings-response seed")

    def stream(self, world, component, entity, purpose):
        key = SemanticKey(self.seed, f"{METHOD}:{world}", component, entity, purpose)
        return SemanticStream(key).generator


def score(eps_delta, eps_baseline, sales_relative, guidance_delta, forward_eps):
    values = (eps_delta, eps_baseline, sales_relative, guidance_delta, forward_eps)
    if any(value is None for value in values):
        return None
    if any(type(value) not in (int, float) or not math.isfinite(value) for value in values):
        raise ResponseError("Nonfinite earnings score input")
    return (
        0.45 * math.tanh(eps_delta / max(0.25, abs(eps_baseline)))
        + 0.25 * math.tanh(sales_relative / 0.10)
        + 0.30 * math.tanh(guidance_delta / max(0.25, abs(forward_eps)))
    )


def kernel(half_life=10):
    if type(half_life) not in (int, float) or not math.isfinite(half_life) or half_life <= 0:
        raise ResponseError("Invalid response half-life")
    weights = (1.0,) + tuple(2.0 ** (-k / half_life) for k in range(1, SUPPORT))
    total = math.fsum(weights)
    return tuple(weight / total for weight in weights)


@dataclass(frozen=True, slots=True)
class Contribution:
    event_id: str
    source_ref: str
    issuer: str
    listing: str
    session_index: int
    lag: int
    own: float = 0.0
    overnight: float = 0.0
    risk: float = 0.0
    revision: float = 0.0
    peer: float = 0.0
    noise: float = 0.0
    volume: float = 1.0

    @property
    def total(self):
        return math.fsum((self.own, self.risk, self.revision, self.peer, self.noise))
