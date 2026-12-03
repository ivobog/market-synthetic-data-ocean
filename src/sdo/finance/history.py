"""Immutable evaluator-only company histories and per-issuer streaming reuse."""

from contextlib import ExitStack
from dataclasses import asdict, dataclass
from pathlib import Path

from .._contracts import canonical_json, digest
from ..artifacts import StreamPublication, verify_artifact
from ..identity import RunIdentity
from .artifacts import _companies
from .economics import MAX_QUARTERS, WARMUP_QUARTERS, AnnualRevenue, CompanyHistory, Economy
from .ledger import OPENING, TABLES
from .model import LedgerError, bounded, company, identifier, stamp

MODEL_TABLE = "truth/company/traits.jsonl"
QUARTER_TABLE = "truth/company/quarter.jsonl"
CONFIG = "truth/company/config.json"


@dataclass(frozen=True, slots=True)
class CompanyInput:
    issuer: str
    sector: str
    disclosures: tuple = ()

    def __post_init__(self):
        company("world:SYNVALIDATION", self.issuer)
        identifier(self.sector, "economic sector")
        if type(self.disclosures) is not tuple or any(
            type(row) is not AnnualRevenue or row.issuer != self.issuer for row in self.disclosures
        ):
            raise LedgerError("Expected immutable issuer revenue inputs")

    def record(self):
        return {
            "issuer": self.issuer,
            "sector": self.sector,
            "disclosures": [
                {
                    "fiscal_year": row.fiscal_year,
                    "revenue": row.revenue,
                    "available_at": stamp(row.available_at),
                    "source_ref": row.source_ref,
                }
                for row in self.disclosures
            ],
        }


@dataclass(frozen=True, slots=True)
class HistoryRequest:
    model: Economy
    companies: tuple
    quarters: int = WARMUP_QUARTERS

    def __post_init__(self):
        if (
            type(self.model) is not Economy
            or type(self.companies) is not tuple
            or not (self.companies and all(type(row) is CompanyInput for row in self.companies))
        ):
            raise LedgerError("Expected a nonempty immutable company population")
        bounded(self.quarters, "requested quarters", 1, MAX_QUARTERS)
        if len({row.issuer for row in self.companies}) != len(self.companies):
            raise LedgerError("Duplicate company identity")
        object.__setattr__(self, "companies", tuple(sorted(self.companies, key=lambda x: x.issuer)))

    @property
    def canonical(self):
        return canonical_json(
            {
                "model": self.model.record(),
                "quarters": self.quarters,
                "companies": [row.record() for row in self.companies],
            }
        )

    def identity(self, revision, lock):
        return RunIdentity(digest(self.canonical), revision, lock)

    def generate(self):
        for row in self.companies:
            company = CompanyHistory(self.model, row.issuer, row.sector, row.disclosures)
            company.advance(self.quarters)
            yield company


def history_records(history):
    world, issuer = history.config.world, history.issuer
    yield (
        MODEL_TABLE,
        {
            "world_id": world,
            "issuer_id": issuer,
            "sector_id": history.sector,
            "method": history.config.record()["method"],
            "traits": asdict(history.traits),
        },
    )
    for row in history.results:
        yield QUARTER_TABLE, row.record(world, issuer)
    yield from history.ledger.records()


def publish_histories(root, request, revision, lock, *, observe=None):
    """Write truth only. The optional observer can collect timings without changing bytes."""
    with StreamPublication(root, request.identity(revision, lock)) as publisher:
        publisher.append(CONFIG, request.canonical + b"\n")
        for history in request.generate():
            if observe:
                observe(history)
            for table, record in history_records(history):
                publisher.append(table, canonical_json(record) + b"\n")
        return publisher.publish()


def iter_history_records(directory, request, revision, lock):
    """Re-admit a sealed generation request and stream records without regeneration."""
    directory = Path(directory)
    manifest = verify_artifact(directory, expected_identity=request.identity(revision, lock))
    tables = {entry.path for entry in manifest.files}
    expected = {CONFIG, MODEL_TABLE, QUARTER_TABLE, OPENING}
    if not expected <= tables <= TABLES | expected or (
        directory.joinpath(CONFIG).read_bytes() != request.canonical + b"\n"
    ):
        raise LedgerError("Incompatible company history artifact")
    with ExitStack() as stack:
        readers = {}
        for table in sorted(tables - {CONFIG}):
            reader = _companies(directory / table)
            stack.callback(reader.close)
            readers[table] = reader
        held = {table: next(reader, None) for table, reader in readers.items()}
        for item in request.companies:
            key = (request.model.world, item.issuer)
            records = []
            for table, reader in readers.items():
                pending = held[table]
                if pending is None or pending[0] > key:
                    if table in expected:
                        raise LedgerError("Required company history rows are missing")
                    continue
                if pending[0] < key:
                    raise LedgerError("Unrequested company history rows")
                records.extend((table, row) for row in pending[1])
                held[table] = next(reader, None)
            yield key, tuple(records)
        if any(row is not None for row in held.values()):
            raise LedgerError("Unrequested company history rows")
