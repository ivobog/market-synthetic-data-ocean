"""Compact deterministic source-to-consumer qualification shared with the wheel smoke."""

from collections import Counter
from pathlib import Path

from compatibility_case import ROOT, generate_fixture

from sdo._contracts import canonical_json, digest
from sdo.compatibility.verification import verify_dataset
from sdo.core import EARNINGS, EARNINGS_EVENTS
from sdo.earnings.model import Mechanism
from sdo.earnings.qualification import audit_contributions
from sdo.finance.history import CompanyInput, history_records
from sdo.finance.qualification import audit_history
from sdo.information.observations import as_of
from sdo.information.qualification import audit_expected, audit_tape
from sdo.public_data import json_rows
from sdo.qualification import check_portfolios, check_technical, require
from sdo.technical import Catalogue


def check_chain(books, engine, market_path, config, cutoff):
    ledger = Counter()
    releases = 0
    projected = 0
    for i, book in enumerate(books):
        # The explicit published-distress case has a forced terminal fixture.
        if i != 1:
            entries = list(history_records(book))
            ledger.update(audit_history(entries, CompanyInput(book.issuer, book.sector)))
        for report in engine.report_history(book.issuer, cutoff):
            statement = report.disclosure.statement
            values = report.public_values
            for key in ("income", "cash_flow", "balance", "shares"):
                require(
                    values[key] == statement[key], f"Released {key} differs from source accounts"
                )
            releases += 1
        scoped = engine.public_rows(cutoff, book.issuer)
        qualified = as_of(engine, book.issuer, cutoff)
        projected += audit_expected(
            qualified["projection_blocks"], qualified["expected"], scoped, cutoff
        )
    tape = audit_tape(engine.public_rows(cutoff), engine.calendar)
    observed = audit_contributions(
        json_rows(market_path / EARNINGS_EVENTS),
        json_rows(market_path / EARNINGS),
        config.initial_index + 1,
        config.stop_index,
        mode=Mechanism.PEAD.value,
    )
    return {
        "independent_economy": dict(ledger),
        "disclosed_statements_reconciled": releases,
        "independent_projection_blocks": projected,
        "public_tape": tape,
        "response_oracle": observed,
        "portfolio_oracle": check_portfolios(market_path),
        "technical_oracle": check_technical(market_path),
        "forced_terminal_fixture_issuers": 1,
    }


def integrated_control(output, *, revision="a" * 40, lock="b" * 64):
    observations = {}

    def capture(*inputs):
        observations.update(check_chain(*inputs))

    case = generate_fixture(
        output,
        mechanism=Mechanism.PEAD,
        observe=capture,
        revision=revision,
        lock=lock,
    )
    catalogue = Catalogue.load(ROOT / "contracts")
    manifest, shapes = verify_dataset(case, catalogue)
    discrete, numeric = [], []
    for item in manifest["snapshot_metadata"]:
        directory = Path(case) / item["prefix"]
        for layout in ("stock", "etf"):
            for row in json_rows(directory / f"{layout}.jsonl"):
                discrete.append([item["date"], row["identity"]])
                for native in row["fields"]:
                    value = native[0]
                    number = type(value) in (int, float)
                    discrete.append([None if number else value, native[1:6], native[7]])
                    if number:
                        numeric.append(value)
    return case, {
        "independent": observations,
        "snapshots": len(shapes),
        "stock_rows": sum(row["stock"]["rows"] for row in shapes.values()),
        "discrete_sha256": digest(canonical_json(discrete)),
        "numeric": numeric,
        "diagnostic_sha256": manifest["manifest_sha256"],
    }
