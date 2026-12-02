"""Versioned F0 parameters and an immutable private experiment request."""

import math
import re
from dataclasses import asdict, dataclass
from typing import Literal

from .._contracts import canonical_json, digest, fields, integer, strict_json
from ..calendar import SessionCalendar
from ..config import ExperimentConfig
from ..identity import RunIdentity

MODEL_ID = "F0"
MODEL_VERSION = "1"
CALCULATION = "f0-v1"
PRICE_BASIS = "synthetic_unadjusted_usd_v1"
BASE_VOLUME = 100_000
VOLUME_LIMIT = 2**63  # exclusive


class MarketError(ValueError):
    """Invalid F0 inputs, state, or numerical results."""


def number(value, name, minimum=None):
    """Validate native real inputs and normalize them to float64 precision."""
    if type(value) not in (float, int):
        raise MarketError(f"{name} must be a finite number")
    try:
        result = float(value)
    except OverflowError as exc:
        raise MarketError(f"{name} must be a finite number") from exc
    if not math.isfinite(result) or (minimum is not None and result < minimum):
        raise MarketError(f"{name} is outside its finite domain")
    return result


@dataclass(frozen=True, slots=True)
class IssuerParameters:
    sigma_issuer: float = 0.017
    beta_market: float = 1.0
    beta_sector: float = 1.0
    daily_log_drift: float = 0.0002

    def __post_init__(self):
        for name in ("sigma_issuer", "beta_market", "beta_sector", "daily_log_drift"):
            minimum = 0 if name == "sigma_issuer" else None
            object.__setattr__(self, name, number(getattr(self, name), name, minimum))


@dataclass(frozen=True, slots=True)
class F0Parameters:
    sigma_market: float = 0.010
    sigma_sector: float = 0.007
    issuer_defaults: IssuerParameters = IssuerParameters()
    issuer_overrides: tuple[tuple[str, IssuerParameters], ...] = ()
    initial_close: float = 100.0
    initial_uniform: bool = False

    def __post_init__(self):
        for name in ("sigma_market", "sigma_sector"):
            object.__setattr__(self, name, number(getattr(self, name), name, 0))
        object.__setattr__(self, "initial_close", number(self.initial_close, "initial_close"))
        if self.initial_close <= 0:
            raise MarketError("Initial close must be positive")
        if type(self.initial_uniform) is not bool:
            raise MarketError("initial_uniform must be Boolean")
        if self.initial_uniform and self.initial_close != 100.0:
            raise MarketError("Choose either a fixed close or the approved uniform price range")
        if type(self.issuer_defaults) is not IssuerParameters:
            raise MarketError("Expected validated issuer defaults")
        identifiers = []
        for issuer, params in self.issuer_overrides:
            if type(issuer) is not str or type(params) is not IssuerParameters:
                raise MarketError("Expected typed issuer overrides")
            identifiers.append(issuer)
        if len(set(identifiers)) != len(identifiers):
            raise MarketError("Duplicate issuer override")
        object.__setattr__(self, "issuer_overrides", tuple(sorted(self.issuer_overrides)))

    @classmethod
    def from_mapping(cls, value):
        allowed = {
            "sigma_market",
            "sigma_sector",
            "issuer_defaults",
            "issuer_overrides",
            "initial_close",
            "initial_uniform",
        }
        raw = fields(value, set(), allowed).copy()
        names = set(IssuerParameters.__dataclass_fields__)
        defaults = IssuerParameters(**fields(raw.pop("issuer_defaults", {}), set(), names))
        overrides = raw.pop("issuer_overrides", {})
        if type(overrides) is not dict:
            raise MarketError("Issuer overrides must be keyed by issuer ID")
        return cls(
            **raw,
            issuer_defaults=defaults,
            issuer_overrides=tuple(
                (entity, IssuerParameters(**(asdict(defaults) | fields(params, set(), names))))
                for entity, params in overrides.items()
            ),
        )

    def as_dict(self):
        return {
            "sigma_market": self.sigma_market,
            "sigma_sector": self.sigma_sector,
            "issuer_defaults": asdict(self.issuer_defaults),
            "issuer_overrides": {entity: asdict(p) for entity, p in self.issuer_overrides},
            "initial_close": self.initial_close,
            "initial_uniform": self.initial_uniform,
        }


@dataclass(frozen=True, slots=True)
class MarketConfig:
    """Private F0 request. world_id is caller-supplied fictional lineage."""

    experiment: ExperimentConfig
    world_id: str
    parameters: F0Parameters = F0Parameters()
    mode: Literal["bars", "returns"] = "bars"

    def __post_init__(self):
        if (
            type(self.experiment) is not ExperimentConfig
            or type(self.parameters) is not F0Parameters
            or self.mode not in ("bars", "returns")
        ):
            raise MarketError("Expected validated F0 configuration and mode")
        if type(self.world_id) is not str or not re.fullmatch(
            r"world:SYN[A-Z0-9][A-Z0-9_-]*", self.world_id
        ):
            raise MarketError("Expected a fictional world ID independent of the seed")
        if (self.experiment.model.id, self.experiment.model.version) != (MODEL_ID, MODEL_VERSION):
            raise MarketError("Unsupported F0 model identity")
        listings = self.listings
        issuers = {listing.issuer_id for listing in listings}
        if not listings or len(issuers) != len(listings):
            raise MarketError("F0 requires listings and allows one listing per modeled issuer")
        if any(
            listing.exchange_id != f"exchange:{self.experiment.calendar.mic}"
            for listing in listings
        ):
            raise MarketError("F0 listings must use the configured venue")
        if any(issuer not in issuers for issuer, _ in self.parameters.issuer_overrides):
            raise MarketError("Coefficient overrides must reference a modeled issuer")

    @classmethod
    def from_json(cls, payload):
        try:
            raw = fields(
                strict_json(payload), {"schema_version", "experiment", "world_id"}, {"f0", "mode"}
            )
            integer(raw["schema_version"], "schema_version", 1, 1)
            return cls(
                ExperimentConfig.from_mapping(raw["experiment"]),
                raw["world_id"],
                F0Parameters.from_mapping(raw.get("f0", {})),
                raw.get("mode", "bars"),
            )
        except (TypeError, ValueError) as exc:
            raise MarketError(str(exc)) from exc

    @property
    def listings(self):
        return tuple(e for e in self.experiment.universe if e.kind == "listing")

    @property
    def initial_index(self):
        return -self.experiment.warmup.sessions

    @property
    def stop_index(self):
        return self.experiment.horizon

    def calendar(self):
        calendar = SessionCalendar(self.experiment.calendar)
        initial = calendar.at(self.initial_index).date
        last = calendar.at(max(self.initial_index, self.stop_index - 1)).date
        for listing in self.listings:
            if listing.exists_from > initial or (
                listing.exists_to is not None and listing.exists_to <= last
            ):
                raise MarketError("F0 listing must exist across the complete requested path")
        return calendar

    def canonical_bytes(self):
        return canonical_json(
            {
                "schema_version": 1,
                "experiment": self.experiment.as_dict(),
                "world_id": self.world_id,
                "f0": self.parameters.as_dict(),
                "mode": self.mode,
            }
        )

    @property
    def config_sha256(self):
        return digest(self.canonical_bytes())

    def run_identity(self, *, generator_revision, dependency_lock_sha256):
        return RunIdentity(self.config_sha256, generator_revision, dependency_lock_sha256)
