"""Versioned immutable information inputs and causal temporal queue."""

import math
from dataclasses import dataclass, field
from datetime import date, datetime
from heapq import heappop, heappush

from .._contracts import canonical_json, strict_json
from ..finance.model import BASIS, FiscalQuarter, company, identifier, stamp, utc
from ..rng import MAX_SEED, SemanticKey, SemanticStream

METHOD = "sdo-information-v1"
FORECAST_BASIS = "sdo-basic-fixed-share-forecast-v1"
UNITS = {
    "revenue": "USD_thousands",
    "net_income": "USD_thousands",
    "ebitda": "USD_thousands",
    "basic_eps": "USD_per_share",
}
PHASES = {
    "fiscal": 0,
    "schedule": 1,
    "opening_shares": 2,
    "distress": 3,
    "early": 4,
    "late": 4,
    "forecast": 5,
    "release": 6,
    "revision": 7,
}


class InformationError(ValueError):
    """The information input violates a causal or native contract."""


def finite(value, *, positive=False):
    if type(value) not in (float, int):
        raise InformationError("Expected a native finite numeric value")
    try:
        valid = math.isfinite(value)
    except OverflowError as exc:
        raise InformationError("Numeric value exceeds finite presentation") from exc
    if not valid or (positive and value <= 0):
        raise InformationError("Numeric value outside its admitted domain")
    return value


def quarter(value):
    if type(value) is not date or value.day != 1 or value.month not in (1, 4, 7, 10):
        raise InformationError("Expected a calendar fiscal-quarter start")
    return FiscalQuarter.from_start(value)


@dataclass(frozen=True, slots=True)
class InformationModel:
    seed: int
    world: str
    public_growth: float = 0.025
    late_revenue_sd: float = 0.025
    late_margin_sd: float = 0.015

    def __post_init__(self):
        company(self.world, "issuer:SYNMODEL")
        if type(self.seed) is not int or not 0 <= self.seed <= MAX_SEED:
            raise InformationError("Invalid information seed")
        if abs(finite(self.public_growth)) > 0.30 or any(
            not 0 <= finite(sd) <= 0.30 for sd in (self.late_revenue_sd, self.late_margin_sd)
        ):
            raise InformationError("Information signal parameters outside the supported domain")

    def stream(self, component, entity, purpose):
        return SemanticStream(
            SemanticKey(self.seed, f"{METHOD}:{self.world}", component, entity, purpose)
        ).generator


@dataclass(frozen=True, slots=True)
class LateBasis:
    """The only private input accepted by the late signal transformation."""

    planned_sales: float
    gross_target: float
    operating_cost_ratio: float

    def __post_init__(self):
        finite(self.planned_sales, positive=True)
        if not 0.05 <= finite(self.gross_target) <= 0.85 or not (
            0 <= finite(self.operating_cost_ratio) <= 0.80
        ):
            raise InformationError("Unqualified pre-demand operating targets")


@dataclass(frozen=True, slots=True)
class Forecast:
    world: str
    issuer: str
    analyst: str
    target: date
    vintage: str
    issued_at: datetime
    public_at: datetime
    revenue: float | None
    net_income: float | None
    basic_eps: float | None
    assumed_shares: int
    sources: tuple[str, ...]
    supersedes: str | None = None
    withdrawn: bool = False
    basis: str = FORECAST_BASIS
    currency: str = "USD"

    def __post_init__(self):
        company(self.world, self.issuer)
        identifier(self.analyst, "analyst identity")
        identifier(self.vintage, "forecast vintage")
        quarter(self.target)
        if utc(self.issued_at) > utc(self.public_at):
            raise InformationError("A forecast cannot be public before it is issued")
        if self.currency != "USD":
            raise InformationError("Only scoped USD forecast units are supported")
        identifier(self.basis, "forecast basis")
        if type(self.assumed_shares) is not int or not 1 <= self.assumed_shares <= 10**12:
            raise InformationError("Invalid assumed weighted shares")
        if type(self.sources) is not tuple or not self.sources:
            raise InformationError("Forecast source references required")
        for ref in self.sources:
            identifier(ref, "forecast source")
        if self.supersedes is not None:
            identifier(self.supersedes, "superseded forecast")
        if type(self.withdrawn) is not bool:
            raise InformationError("Invalid withdrawal indicator")
        if self.withdrawn:
            if any(x is not None for x in (self.revenue, self.net_income, self.basic_eps)):
                raise InformationError("Withdrawals carry no estimates")
        else:
            finite(self.revenue, positive=True)
            finite(self.net_income)
            finite(self.basic_eps)
            if not math.isclose(
                self.net_income / self.assumed_shares, self.basic_eps, rel_tol=1e-12, abs_tol=1e-14
            ):
                raise InformationError("Joint basic EPS disagrees with weighted-share basis")

    @property
    def id(self):
        return f"forecast:{self.issuer}:{self.analyst}:{self.target}:{self.vintage}"

    def payload(self):
        return {
            "analyst_id": self.analyst,
            "target": self.target.isoformat(),
            "vintage": self.vintage,
            "issued_at": stamp(self.issued_at),
            "revenue": self.revenue,
            "net_income": self.net_income,
            "basic_eps": self.basic_eps,
            "assumed_shares": self.assumed_shares,
            "source_refs": list(self.sources),
            "supersedes": self.supersedes,
            "withdrawn": self.withdrawn,
            "basis": self.basis,
            "currency": self.currency,
            "accounting_basis": BASIS,
            "units": {k: UNITS[k] for k in ("revenue", "net_income", "basic_eps")},
        }


@dataclass(order=True, frozen=True, slots=True)
class Event:
    at: datetime
    phase: int
    id: str
    kind: str = field(compare=False)
    issuer: str = field(compare=False)
    payload: object = field(compare=False, default=None)

    @classmethod
    def make(cls, at, kind, issuer, key, payload=None):
        code = identifier(f"{kind}:{issuer}:{key}", "event ID")
        return cls(utc(at), PHASES[kind], code, kind, issuer, payload)


class TimestampQueue:
    """One global ordering across all issuer event sources, with explicit UTC cutoff."""

    def __init__(self):
        self._events = []
        self._ids = set()
        self._last = None

    def add(self, event):
        if event.id in self._ids or (self._last is not None and event <= self._last):
            raise InformationError("Duplicate event or retroactive phase")
        self._ids.add(event.id)
        heappush(self._events, event)

    def consume(self, cutoff):
        utc(cutoff)
        while self._events and self._events[0].at <= cutoff:
            self._last = heappop(self._events)
            yield self._last


class PublicTape:
    """Append-only publication storage. Canonical encoded rows back reproducible views."""

    def __init__(self, world):
        self.world = world
        self._rows = {}
        self._issuer = {}

    def put(self, kind, rid, issuer, public_at, payload):
        identifier(rid, "record ID")
        company(self.world, issuer)
        if rid in self._rows:
            raise InformationError("Duplicate public vintage")
        common = {
            "kind": kind,
            "record_id": rid,
            "issuer_id": issuer,
            "world_id": self.world,
            "public_at": stamp(public_at),
            "method": METHOD,
        }
        if common.keys() & payload.keys():
            raise InformationError("Public record cannot override its envelope")
        self._rows[rid] = (public_at, issuer, canonical_json(common | payload))
        self._issuer.setdefault(issuer, []).append(rid)

    def eligible_source(self, rid, issuer, cutoff):
        source = self._rows.get(rid)
        return source is not None and source[1] == issuer and source[0] <= cutoff

    def at(self, cutoff, issuer=None):
        utc(cutoff)
        keys = self._rows if issuer is None else self._issuer.get(issuer, ())
        return tuple(
            sorted(
                payload for key in keys for when, _, payload in (self._rows[key],) if when <= cutoff
            )
        )

    def rows(self, cutoff, issuer=None):
        return tuple(strict_json(row) for row in self.at(cutoff, issuer))
