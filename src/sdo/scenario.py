"""Versioned causal session schedules for the core market models."""

import re
from dataclasses import asdict, dataclass
from types import MappingProxyType

from ._contracts import canonical_json, digest, fields, integer
from .calendar import CalendarError
from .market.spec import MarketError, number


@dataclass(frozen=True, slots=True)
class Mechanism:
    id: str
    version: int
    models: tuple[str, ...]
    scopes: tuple[str, ...]
    minimum: float
    maximum: float
    anchor: str
    maximum_duration: int
    activation: str
    composition: str
    exclusive_state: str | None
    predicate: str
    outcome: str
    censoring: str


SCHEDULED = Mechanism(
    "scheduled-return",
    1,
    ("F0", "F4-R"),
    ("market", "sector", "issuer"),
    -0.03,
    0.03,
    "regular-session-date",
    63,
    "at-declared-regular-session-open",
    "additive-in-instance-id-order",
    None,
    "exact-target-session-and-log-contribution",
    "sign-of-equal-weight-mean-target-cumulative-realized-log-return",
    "pending-before-start-or-right-censored-before-last-scheduled-close",
)
MECHANISMS = MappingProxyType({(SCHEDULED.id, SCHEDULED.version): SCHEDULED})
MAX_ASSIGNMENTS = 32
MAX_COMBINED = 0.06


@dataclass(frozen=True, slots=True)
class Assignment:
    id: str
    mechanism: str
    version: int
    scope: str
    target: str
    start: str
    duration: int
    log_return: float
    enabled: bool

    def __post_init__(self):
        if type(self.id) is not str or not re.fullmatch(r"[a-z][a-z0-9-]{0,47}", self.id):
            raise MarketError("Invalid scenario instance ID")
        if type(self.mechanism) is not str or type(self.version) is not int:
            raise MarketError("Invalid scenario mechanism identity")
        mechanism = MECHANISMS.get((self.mechanism, self.version))
        if mechanism is None:
            raise MarketError("Unsupported scenario mechanism or version")
        if self.scope not in mechanism.scopes or type(self.target) is not str:
            raise MarketError("Unsupported scenario target scope")
        if type(self.start) is not str or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}", self.start
        ):
            raise MarketError("Expected an absolute ISO regular-session date")
        integer(self.duration, "scenario duration", 1, mechanism.maximum_duration)
        contribution = number(self.log_return, "scenario log contribution")
        if not mechanism.minimum <= contribution <= mechanism.maximum:
            raise MarketError("Scenario contribution outside mechanism bounds")
        object.__setattr__(self, "log_return", contribution)
        if type(self.enabled) is not bool:
            raise MarketError("Scenario enabled must be boolean")


@dataclass(frozen=True, slots=True)
class Scenario:
    assignments: tuple[Assignment, ...] = ()

    def __post_init__(self):
        if type(self.assignments) is not tuple or len(self.assignments) > MAX_ASSIGNMENTS:
            raise MarketError("Invalid scenario assignment population")
        if any(type(rule) is not Assignment for rule in self.assignments):
            raise MarketError("Unvalidated scenario assignment")
        if len({rule.id for rule in self.assignments}) != len(self.assignments):
            raise MarketError("Duplicate scenario instance ID")
        keys = {
            (r.mechanism, r.version, r.scope, r.target, r.start, r.duration)
            for r in self.assignments
        }
        if len(keys) != len(self.assignments):
            raise MarketError("Duplicate scenario assignment")
        object.__setattr__(self, "assignments", tuple(sorted(self.assignments, key=lambda r: r.id)))

    @classmethod
    def from_mapping(cls, value):
        try:
            raw = fields(value, {"schema_version", "assignments"})
            integer(raw["schema_version"], "scenario schema", 1, 1)
            if type(raw["assignments"]) is not list or len(raw["assignments"]) > MAX_ASSIGNMENTS:
                raise MarketError("Expected a bounded scenario assignments array")
            keys = set(Assignment.__dataclass_fields__)
            return cls(tuple(Assignment(**fields(row, keys)) for row in raw["assignments"]))
        except (TypeError, ValueError) as exc:
            raise MarketError(str(exc)) from exc

    def as_dict(self):
        return {"schema_version": 1, "assignments": [asdict(rule) for rule in self.assignments]}

    @property
    def identity(self):
        return digest(canonical_json(self.as_dict()))

    def resolve(self, config, calendar):
        if self.assignments and config.mode != "bars":
            raise MarketError("Schedules require a full-price market")
        resolved = []
        overlap = {}
        for rule in self.assignments:
            mechanism = MECHANISMS[rule.mechanism, rule.version]
            if config.experiment.model.id not in mechanism.models:
                raise MarketError("Scenario mechanism does not support this market model")
            try:
                start = calendar.on(rule.start).index
                calendar.at(start + rule.duration - 1)
            except CalendarError as exc:
                raise MarketError(
                    "Scenario requires exact sessions within the declared calendar"
                ) from exc
            if start <= config.initial_index:
                raise MarketError("Scenario must start after the initial close")
            positions = tuple(
                i
                for i, listing in enumerate(config.listings)
                if (
                    (rule.scope == "market" and rule.target == "market")
                    or (rule.scope == "sector" and rule.target == listing.sector_id)
                    or (rule.scope == "issuer" and rule.target == listing.issuer_id)
                )
            )
            if not positions:
                raise MarketError("Unknown or empty scenario target")
            item = Resolved(rule, start, start + rule.duration, positions)
            resolved.append(item)
            if rule.enabled:
                for position in positions:
                    for index in range(item.start, item.stop):
                        key = (position, index)
                        absolute, owners = overlap.setdefault(key, (0.0, set()))
                        owner = mechanism.exclusive_state
                        if owner is not None:
                            if owner in owners:
                                raise MarketError("Competing exclusive scenario states")
                            owners.add(owner)
                        absolute += abs(rule.log_return)
                        if absolute > MAX_COMBINED:
                            raise MarketError(
                                "Combined absolute scenario contribution exceeds bounds"
                            )
                        overlap[key] = (absolute, owners)
        return tuple(resolved)


@dataclass(frozen=True, slots=True)
class Resolved:
    assignment: Assignment
    start: int
    stop: int
    positions: tuple[int, ...]


def named_scenario(name, *, issuer=None, sectors=(), start, turn=None):
    """Construct illustrative schedules. Assignments are supplied by identity, never row number."""

    def leg(identifier, scope, target, on, duration, contribution):
        return Assignment(
            identifier,
            SCHEDULED.id,
            SCHEDULED.version,
            scope,
            target,
            on,
            duration,
            contribution,
            True,
        )

    match name:
        case "control":
            return Scenario()
        case "sustained-advance":
            rules = (leg("advance", "issuer", issuer, start, 6, 0.012),)
        case "failed-advance":
            rules = (
                leg("advance", "issuer", issuer, start, 3, 0.012),
                leg("reversal", "issuer", issuer, turn, 3, -0.018),
            )
        case "pullback-recovery":
            rules = (
                leg("pullback", "issuer", issuer, start, 3, -0.014),
                leg("recovery", "issuer", issuer, turn, 3, 0.016),
            )
        case "failed-recovery":
            rules = (
                leg("pullback", "issuer", issuer, start, 3, -0.018),
                leg("weak-recovery", "issuer", issuer, turn, 3, 0.004),
            )
        case "negative-control":
            rules = (leg("decline", "issuer", issuer, start, 6, -0.012),)
        case "sector-rotation":
            if len(sectors) != 2 or len(set(sectors)) != 2:
                raise MarketError("Sector rotation requires two distinct sectors")
            rules = (
                leg("rotate-in", "sector", sectors[0], start, 5, 0.012),
                leg("rotate-out", "sector", sectors[1], start, 5, -0.012),
            )
        case "market-stress":
            rules = (leg("stress", "market", "market", start, 4, -0.025),)
        case _:
            raise MarketError("Unknown named scenario")
    if turn is not None and turn <= start:
        raise MarketError("Scenario turn must follow its first onset")
    return Scenario(rules)
