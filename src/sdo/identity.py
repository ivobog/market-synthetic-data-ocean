"""Immutable fictional universe keys and private run lineage."""

import re
from dataclasses import dataclass
from datetime import date
from uuid import uuid4

from ._contracts import canonical_json, digest, fields, hex_digest, iso_date, text
from .calendar import VENUES

_ID = re.compile(r"[A-Z0-9][A-Z0-9_-]*")
_FICTIONAL = re.compile(r"SYN[A-Z0-9][A-Z0-9_-]*")
_SECTOR_ROLES = frozenset("XLK XLF XLE XLV XLI XLY XLP XLC XLB XLU XLRE".split())
_ROLES = _SECTOR_ROLES | {"SPY", "QQQ", "IWM"}
_ENTITY_FIELDS = {
    "issuer": {"exists_from", "exists_to"},
    "listing": {
        "issuer_id",
        "exchange_id",
        "sector_id",
        "symbol",
        "currency",
        "exists_from",
        "exists_to",
    },
    "exchange": set(),
    "sector": set(),
    "fund": {"sector_id"},
}


class IdentityError(ValueError):
    """A fictional entity or run identity is invalid."""


@dataclass(frozen=True, slots=True)
class Entity:
    entity_id: str
    kind: str
    description: str
    issuer_id: str | None = None
    exchange_id: str | None = None
    sector_id: str | None = None
    symbol: str | None = None
    currency: str | None = None
    exists_from: date | None = None
    exists_to: date | None = None

    def as_dict(self):
        row = {"entity_id": self.entity_id, "kind": self.kind, "description": self.description}
        for name in _ENTITY_FIELDS[self.kind]:
            value = getattr(self, name)
            row[name] = value.isoformat() if isinstance(value, date) else value
        return row


def _entity(record):
    if type(record) is not dict or type(record.get("kind")) is not str:
        raise ValueError("Entity kind is required")
    kind = record["kind"]
    if kind not in _ENTITY_FIELDS:
        raise ValueError(f"Unsupported entity kind {kind!r}")
    data = fields(record, {"entity_id", "kind", "description"} | _ENTITY_FIELDS[kind]).copy()
    identifier = text(data["entity_id"], "entity_id")
    text(data["description"], "description")
    prefix, _, name = identifier.partition(":")
    if prefix != kind:
        raise ValueError("Entity ID namespace does not match kind")
    if kind == "listing":
        code, _, mic = name.partition(":")
        if not _FICTIONAL.fullmatch(code) or mic not in VENUES:
            raise ValueError("Invalid fictional listing ID")
        if data["exchange_id"] != f"exchange:{mic}" or data["currency"] != "USD":
            raise ValueError("Listing requires its declared MIC and USD")
        if not _FICTIONAL.fullmatch(text(data["symbol"], "symbol")):
            raise ValueError("Listing symbol must be fictional")
        for field in ("issuer_id", "sector_id"):
            text(data[field], field)
    elif kind == "issuer" and not _FICTIONAL.fullmatch(name):
        raise ValueError("Invalid fictional issuer ID")
    elif kind == "exchange" and name not in VENUES:
        raise ValueError("Unsupported exchange MIC")
    elif kind == "sector" and not _ID.fullmatch(name):
        raise ValueError("Invalid sector ID")
    elif kind == "fund":
        if name not in _ROLES:
            raise ValueError("Unsupported fictional benchmark role")
        sector = f"sector:{name}" if name in _SECTOR_ROLES else None
        if data["sector_id"] != sector:
            raise ValueError("Benchmark role has inconsistent sector reference")
    if kind in ("issuer", "listing"):
        start = iso_date(data["exists_from"])
        end = None if data["exists_to"] is None else iso_date(data["exists_to"])
        if end is not None and end <= start:
            raise ValueError("Expected a nonempty half-open existence interval")
        data.update(exists_from=start, exists_to=end)
    return Entity(**data)


def resolve_universe(records):
    """Validate and freeze a universe with explicit issuer, MIC and sector references."""
    try:
        if type(records) is not list:
            raise ValueError("Universe must be a list of entities")
        by_id = {}
        for row in records:
            entity = _entity(row)
            if entity.entity_id in by_id:
                raise ValueError(f"Duplicate entity ID {entity.entity_id!r}")
            by_id[entity.entity_id] = entity
        for entity in by_id.values():
            for reference, kind in (
                (entity.issuer_id, "issuer"),
                (entity.exchange_id, "exchange"),
                (entity.sector_id, "sector"),
            ):
                if reference is not None and (
                    reference not in by_id or by_id[reference].kind != kind
                ):
                    raise ValueError(f"Expected a {kind} reference for {entity.entity_id}")
            if entity.kind == "listing":
                issuer = by_id[entity.issuer_id]
                if entity.exists_from < issuer.exists_from or (
                    issuer.exists_to is not None
                    and (entity.exists_to is None or entity.exists_to > issuer.exists_to)
                ):
                    raise ValueError("Listing existence must be within issuer existence")
        return tuple(by_id[key] for key in sorted(by_id))
    except ValueError as exc:
        raise IdentityError(str(exc)) from exc


@dataclass(frozen=True, slots=True)
class RunIdentity:
    """Evaluator-only identity of a logical run, independent of repeated invocations."""

    config_sha256: str
    generator_revision: str
    dependency_lock_sha256: str

    def __post_init__(self):
        try:
            hex_digest(self.config_sha256)
            hex_digest(self.dependency_lock_sha256)
            if not re.fullmatch(
                r"(?:[0-9a-f]{40}|[0-9a-f]{64})",
                text(self.generator_revision, "generator_revision"),
            ):
                raise ValueError("Expected a full lowercase Git revision")
        except ValueError as exc:
            raise IdentityError(str(exc)) from exc

    def as_dict(self):
        return {
            "config_sha256": self.config_sha256,
            "generator_revision": self.generator_revision,
            "dependency_lock_sha256": self.dependency_lock_sha256,
        }

    @property
    def run_id(self):
        # The config digest binds the versioned schema, model, seed and calendar convention.
        return digest(canonical_json({"schema_version": 1, **self.as_dict()}))


def new_invocation_id():
    """Identify one execution without changing its deterministic run identity."""
    return uuid4().hex
