from copy import deepcopy
from pathlib import Path

import pytest
from compatibility_case import PUBLIC, ROOT, generate_fixture
from qualification_case import integrated_control
from test_tvie_compatibility import as_csv, reseal

from sdo._contracts import canonical_json, strict_json
from sdo.artifacts import ArtifactError
from sdo.compatibility.verification import verify_dataset
from sdo.core import EARNINGS, EARNINGS_EVENTS
from sdo.earnings.model import Mechanism, ResponseError
from sdo.earnings.qualification import audit_contributions
from sdo.public_data import json_rows
from sdo.qualification import PROFILE_REQUIREMENTS, integrated_results
from sdo.technical import Catalogue


def test_integrated_chain_receipt(tmp_path):
    _, receipt = integrated_control(tmp_path)
    independent = receipt["independent"]
    assert receipt["stock_rows"] == 33
    assert independent["disclosed_statements_reconciled"] > 0
    assert independent["independent_projection_blocks"] > 0
    assert independent["response_oracle"]["qualified_events"] > 0
    assert independent["portfolio_oracle"]["reconstructed_fund_rows"] == 42
    receipt.pop("diagnostic_sha256")
    print("SDO05A_PORTABILITY " + canonical_json(receipt).decode())


def test_treated_valuation_uses_the_actual_market_path(tmp_path):
    import csv
    import io

    treated = generate_fixture(tmp_path / "treated", mechanism=Mechanism.PEAD)
    untreated = generate_fixture(tmp_path / "untreated")
    catalogue = Catalogue.load(ROOT / "contracts")
    assert verify_dataset(treated, catalogue)
    assert verify_dataset(untreated, catalogue)
    fields = {col["canonical_binding"]: i for i, col in enumerate(catalogue.mappings["stock"])}
    prefix = f"snapshots/reference/{PUBLIC}/stock"
    source = list(json_rows(untreated / f"{prefix}.jsonl"))
    idx = fields["equity_value"]

    def change(files):
        target = [strict_json(row) for row in files[f"{prefix}.jsonl"].splitlines()]
        assert [row["identity"] for row in source] == [row["identity"] for row in target]
        row = next(
            i
            for i, (a, b) in enumerate(zip(target, source, strict=True))
            if a["fields"][idx][0] != b["fields"][idx][0] and a["fields"][idx][0] is not None
        )
        untreated_cap = source[row]["fields"][idx][0]
        assert untreated_cap == pytest.approx(
            source[row]["native_bar"]["close"]
            * source[row]["fields"][fields["shares_outstanding"]][0]
        )
        target[row]["fields"][idx][0] = untreated_cap
        lines = list(csv.reader(io.StringIO(files[f"{prefix}.csv"].decode(), newline="")))
        lines[row + 1][idx] = format(untreated_cap * 1000, ".15g")
        files[f"{prefix}.csv"] = as_csv(lines)
        files[f"{prefix}.jsonl"] = b"".join(canonical_json(row) + b"\n" for row in target)

    with pytest.raises(ArtifactError, match="market capitalization"):
        verify_dataset(reseal(treated, tmp_path / "corrupted", change), catalogue)


def test_missing_contribution_in_actual_chain_detected(tmp_path):
    market = []

    def capture(_, __, path, cfg, ___):
        market.extend([Path(path), cfg])

    generate_fixture(tmp_path, mechanism=Mechanism.PEAD, observe=capture)
    path, config = market
    events = list(json_rows(path / EARNINGS_EVENTS))
    contributions = list(json_rows(path / EARNINGS))
    method = dict(mode=Mechanism.PEAD.value)
    first, stop = config.initial_index + 1, config.stop_index
    assert audit_contributions(events, contributions, first, stop, **method)
    edited = deepcopy(contributions)
    idx = next(i for i, row in enumerate(edited) if abs(row["own"]) > 1e-8)
    del edited[idx]
    with pytest.raises(ResponseError, match="applied own kernel"):
        audit_contributions(events, edited, first, stop, **method)


@pytest.fixture
def synthetic_provenance():
    return dict.fromkeys(
        "purpose scope population generator_revision generator_tree qualification_revision "
        "qualification_tree config_digest input_digests dependency_lock model_family".split(),
        "test provenance",
    )


def test_profile_ledgers_keep_required_blockers_and_scope(synthetic_provenance):
    provenance = synthetic_provenance
    for name in PROFILE_REQUIREMENTS:
        result = integrated_results(name, provenance, {})
        checks = {row["check_id"]: row for row in result["results"]}
        assert all(f"C{i:02}" in checks for i in range(1, 15))
        assert not result["certified"]
        assert result["gates"]["G6"] == ("NOT_RUN" if name == "INVEST-LAB" else "NOT_APPLICABLE")
    blocked = {"status": "BLOCKED", "reason": "Native Windows isolation unavailable"}
    ledger = integrated_results("INTEGRATED-TVIE", provenance, {"C11": blocked})
    assert ledger["gates"]["G3"] == "BLOCKED" and not ledger["certified"]
    with pytest.raises(ArtifactError, match="bound independent evidence"):
        integrated_results("FIXTURE", provenance, {"C02": {"status": "PASS"}})


@pytest.fixture
def passing_proof():
    return {
        "status": "PASS",
        "reason": "Synthetic proof for gate aggregation",
        "evidence_path": "synthetic-proof.json",
        "evidence_digest": "b" * 64,
        "oracle_version": "fixture",
    }


@pytest.mark.parametrize(("check", "affected"), [("C12", {"G2", "G3"}), ("C14", {"G1", "G5"})])
@pytest.mark.parametrize("status", ["FAIL", "BLOCKED", "INCONCLUSIVE", "NOT_RUN", None])
def test_shared_obligations_reach_each_gate(
    synthetic_provenance, passing_proof, check, affected, status
):
    profile = "INTEGRATED-TVIE"
    evidence = dict.fromkeys(PROFILE_REQUIREMENTS[profile].split(), passing_proof)
    if status is None:
        del evidence[check]
    else:
        evidence[check] = passing_proof | {"status": status}
    ledger = integrated_results(profile, synthetic_provenance, evidence)
    verdict = status or "NOT_RUN"
    assert not ledger["certified"]
    assert ledger["gates"] == {
        gate: "NOT_APPLICABLE" if gate == "G6" else verdict if gate in affected else "PASS"
        for gate in ("G1", "G2", "G3", "G4", "G5", "G6")
    }
    rows = [row for row in ledger["results"] if row["check_id"] == check]
    assert {row["gate_id"] for row in rows} == affected
    assert all(row["required"] and row["applicable"] and row["status"] == verdict for row in rows)
    assert all(
        row["evidence_digest"] == (evidence.get(check) or {}).get("evidence_digest") for row in rows
    )


@pytest.mark.parametrize("profile", PROFILE_REQUIREMENTS)
def test_complete_applicable_proofs_certify_each_profile(
    synthetic_provenance, passing_proof, profile
):
    required = PROFILE_REQUIREMENTS[profile].split()
    evidence = dict.fromkeys(required, passing_proof)
    if "C12" not in required:
        evidence["C12"] = passing_proof | {"status": "FAIL"}
    ledger = integrated_results(profile, synthetic_provenance, evidence)
    assert ledger["certified"]
    assert set(ledger["gates"].values()) <= {"PASS", "NOT_APPLICABLE"}
    for check, expected in (("C12", {"G2", "G3"}), ("C14", {"G1", "G5"})):
        rows = [row for row in ledger["results"] if row["check_id"] == check]
        assert {row["gate_id"] for row in rows} == expected
        assert all(
            row["applicable"] == row["required"] == (check in required)
            and row["status"] == ("PASS" if check in required else "NOT_APPLICABLE")
            for row in rows
        )
    evidence["C14"] = passing_proof | {"status": "FAIL"}
    failed = integrated_results(profile, synthetic_provenance, evidence)
    assert not failed["certified"]
    assert failed["gates"]["G1"] == failed["gates"]["G5"] == "FAIL"


def test_required_open_checks_and_gate_precedence_are_preserved(
    synthetic_provenance, passing_proof
):
    profile = "INTEGRATED-TVIE"
    proof = dict.fromkeys(PROFILE_REQUIREMENTS[profile].split(), passing_proof)
    proof.update(
        {
            "C08": passing_proof | {"status": "INCONCLUSIVE"},
            "C10": passing_proof | {"status": "INCONCLUSIVE"},
            "C11": passing_proof | {"status": "BLOCKED"},
            "C12": passing_proof | {"status": "FAIL"},
        }
    )
    ledger = integrated_results(profile, synthetic_provenance, proof)
    assert not ledger["certified"]
    assert ledger["gates"]["G3"] == "FAIL"
    assert {
        row["check_id"]: row["status"]
        for row in ledger["results"]
        if row["check_id"] in ("C08", "C10", "C11")
    } == {"C08": "INCONCLUSIVE", "C10": "INCONCLUSIVE", "C11": "BLOCKED"}
