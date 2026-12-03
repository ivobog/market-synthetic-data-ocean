"""Evaluator-only publication and bounded issuer-by-issuer artifact verification."""

from collections import Counter
from itertools import groupby
from pathlib import Path

from .._contracts import canonical_json, strict_json
from ..artifacts import StreamPublication, verify_artifact
from .ledger import OPENING, TABLES, Ledger
from .model import LedgerError
from .oracle import audit_company


def publish_ledgers(root, identity, ledgers):
    """Stream pre-sorted issuers. The portfolio of ledgers never needs to be materialized."""
    prior = None
    with StreamPublication(root, identity) as publisher:
        for ledger in ledgers:
            if type(ledger) is not Ledger:
                raise LedgerError("Expected a ledger")
            key = ledger.world, ledger.issuer
            if prior is not None and key <= prior:
                raise LedgerError("Ledger issuers must be unique and sorted by world and issuer")
            prior = key
            for table, payload in ledger.canonical_records():
                publisher.append(table, payload + b"\n")
        if prior is None:
            raise LedgerError("Cannot publish an empty ledger collection")
        return publisher.publish()


def _companies(path):
    def rows(stream):
        for line in stream:
            record = strict_json(line)
            if type(record) is not dict or canonical_json(record) + b"\n" != line:
                raise LedgerError("Noncanonical native ledger row")
            yield record

    with path.open("rb") as stream:
        prior = None
        for key, records in groupby(
            rows(stream), key=lambda row: (row["world_id"], row["issuer_id"])
        ):
            if prior is not None and key <= prior:
                raise LedgerError("Native ledger issuer order or uniqueness")
            prior = key
            yield key, list(records)


def audit_artifact(directory):
    """Verify seals, schemas and journal semantics without loading all issuers at once."""
    root = Path(directory)
    manifest = verify_artifact(root)
    tables = {entry.path for entry in manifest.files}
    if OPENING not in tables or not tables <= TABLES:
        raise LedgerError("Not an evaluator-only finance artifact")
    streams = {table: iter(_companies(root / table)) for table in sorted(tables - {OPENING})}
    held = {table: next(stream, None) for table, stream in streams.items()}
    totals = Counter()
    try:
        for company, openings in _companies(root / OPENING):
            records = [(OPENING, row) for row in openings]
            for table, stream in streams.items():
                pending = held[table]
                if pending is None or pending[0] > company:
                    continue
                if pending[0] < company:
                    raise LedgerError("Native records lack a matching issuer opening")
                records.extend((table, row) for row in pending[1])
                held[table] = next(stream, None)
            totals.update(audit_company(records))
            totals["issuers"] += 1
        if not totals or any(value is not None for value in held.values()):
            raise LedgerError("Native records lack a matching issuer opening")
    finally:
        for stream in streams.values():
            stream.close()
    return dict(totals)
