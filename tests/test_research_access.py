"""Qualification of immutable method-scoped research input and scoring."""

import os
from pathlib import Path

import pytest
from compatibility_case import RELEASED, ROOT, generate_fixture

from sdo._contracts import canonical_json, strict_json
from sdo.artifacts import ArtifactError, publish_artifact
from sdo.compatibility.blinded import QualifiedCompatibility, handoff, verify_view
from sdo.compatibility.research import PROJECTION, open_research, prepare_research
from sdo.identity import RunIdentity
from sdo.isolation import IsolationUnavailable
from sdo.predictions import (
    PREDICTIONS,
    _worker,
    freeze_integrated,
    score_integrated,
    verify_integrated_predictions,
)

CUTOFF = RELEASED.isoformat().replace("+00:00", "Z")
REVISION, LOCK, INVOCATION = "a" * 40, "b" * 64, "1" * 32
SCOPE = {"revision": REVISION, "lock": LOCK, "cutoff": CUTOFF}
METHODS = ("observed-close", "reported-revenue")


@pytest.fixture(scope="module")
def source(tmp_path_factory):
    root = tmp_path_factory.mktemp("research")
    diagnostic = generate_fixture(root / "diagnostic")
    ref = QualifiedCompatibility.admit(diagnostic, ROOT / "contracts")
    return handoff(ref, ROOT / "contracts", root, treatment="reference", cutoff=CUTOFF, sessions=2)


def prepare(source, root):
    return prepare_research(
        source,
        root,
        METHODS,
        revision=REVISION,
        lock=LOCK,
        expected_view_sha256=verify_view(source)["manifest_sha256"],
    )


def test_two_methods_reuse_immutable_inputs_and_freeze_unchanged_predictions(source, tmp_path):
    projection, receipt = prepare(source, tmp_path)
    view = open_research(projection, receipt, **SCOPE)
    assert view.receipt.methods == METHODS
    assert set(view.sessions[0][2]) == {"close", "revenue_ttm"}
    for method in METHODS:
        original = score_integrated(source, INVOCATION, method)
        optimized = score_integrated(view, INVOCATION, method)
        assert optimized["predictions"] == original["predictions"]
        assert optimized["protocol"] == original["protocol"] | {
            "research_sha256": receipt.projection_sha256
        }
        frozen = freeze_integrated(
            view,
            tmp_path,
            experiment=INVOCATION,
            method=method,
            revision=REVISION,
            lock=LOCK,
            restricted=False,
        )
        _, verified = verify_integrated_predictions(frozen, view)
        assert verified == original["predictions"]
    with pytest.raises(ArtifactError, match="outside this admitted research scope"):
        score_integrated(view, INVOCATION, "close-return-30")
    with pytest.raises(ArtifactError, match="Required historical"):
        prepare_research(source, tmp_path, ["close-return-30"], revision=REVISION, lock=LOCK)


def test_projected_receipt_rejects_foreign_source_cutoff_validator_and_resealed_inputs(
    source, tmp_path
):
    from dataclasses import replace

    with pytest.raises(ArtifactError, match="Changed source view"):
        prepare_research(
            source, tmp_path, METHODS, revision=REVISION, lock=LOCK, expected_view_sha256="0" * 64
        )
    projection, receipt = prepare(source, tmp_path)
    for field, value in (
        ("cutoff", "2025-01-06T21:30:00Z"),
        ("revision", "f" * 40),
        ("lock", "f" * 64),
    ):
        with pytest.raises(ArtifactError, match="scope, cutoff or validator"):
            open_research(projection, receipt, **(SCOPE | {field: value}))
    with pytest.raises(ArtifactError, match="scope, cutoff or validator"):
        open_research(projection, replace(receipt, representation="other"), **SCOPE)
    with pytest.raises(ArtifactError, match="admitted scope"):
        open_research(projection, replace(receipt, source_view_sha256="f" * 64), **SCOPE)
    payload = strict_json((projection / PROJECTION).read_bytes())
    payload["sessions"][0][2]["close"][0][1][6] = ["0" * 64]
    raw = canonical_json(payload)
    from sdo._contracts import digest

    resealed = publish_artifact(
        tmp_path, RunIdentity(digest(raw), REVISION, LOCK), {PROJECTION: raw}
    )
    with pytest.raises(ArtifactError, match="trusted admission"):
        open_research(resealed, receipt, **SCOPE)


def test_actual_research_isolation_denies_siblings_and_replaced_inputs(source, tmp_path):
    projection, receipt = prepare(source, tmp_path)
    admitted = open_research(projection, receipt, **SCOPE)
    private = tmp_path / "oracle.json"
    private.write_bytes(b"private truth")
    kwargs = dict(experiment=INVOCATION, method=METHODS[0], revision=REVISION, lock=LOCK)
    if os.name == "nt":
        with pytest.raises(IsolationUnavailable):
            freeze_integrated(admitted, tmp_path, **kwargs)
        print("SDO05B_RESEARCH_ISOLATION BLOCKED native Windows")
        return
    successful = freeze_integrated(admitted, tmp_path, **kwargs)
    expected = score_integrated(admitted, INVOCATION, METHODS[0])["predictions"]
    assert verify_integrated_predictions(successful, admitted)[1] == expected
    assert (successful / PREDICTIONS).is_file()
    verdict = _worker(
        "probe",
        projection,
        payload=canonical_json(
            [
                ["read", str(projection / PROJECTION)],
                ["read", str(private)],
                ["read", str(source / "information.jsonl")],
                ["read", str(projection / ".." / private.name)],
            ]
        ),
    )
    assert verdict["results"] == ["ALLOWED", "DENIED", "DENIED", "DENIED"]
    print("SDO05B_RESEARCH_ISOLATION " + canonical_json(verdict).decode())
    path = projection / PROJECTION
    before = path.read_bytes()
    path.write_bytes(before.replace(b'"cutoff"', b'"fakout"', 1))
    with pytest.raises(ArtifactError, match="digest"):
        open_research(projection, receipt, **SCOPE)
    with pytest.raises(ArtifactError, match="digest"):
        freeze_integrated(admitted, tmp_path, **kwargs)
    assert score_integrated(admitted, INVOCATION, METHODS[0])["predictions"] == expected


def test_historical_method_requires_complete_unbroken_qualified_prices():
    from datetime import UTC, datetime, timedelta
    from types import MappingProxyType

    from sdo.compatibility.research import ResearchReceipt, ResearchView

    clocks = tuple(
        (datetime(2020, 1, 1, tzinfo=UTC) + timedelta(days=i)).isoformat().replace("+00:00", "Z")
        for i in range(30)
    )
    days = tuple(clock[:10] for clock in clocks)

    def cells(i, clock):
        def cell(price, name):
            status = "MISSING" if price is None else "AVAILABLE"
            return name, (price, status, None, "USD", None, clock, (name,), None)

        return MappingProxyType(
            {
                "close": (
                    cell(10 + i, "listing:A"),
                    cell(50 if i != 13 else None, "listing:B"),
                    cell(20 + 2 * i, "listing:C"),
                )
            }
        )

    receipt = ResearchReceipt(
        "c" * 64,
        "d" * 64,
        (),
        REVISION,
        LOCK,
        clocks[-1],
        (days[0], days[-1]),
        ("close-return-30",),
    )
    view = ResearchView(
        Path("."),
        receipt,
        INVOCATION,
        tuple(
            (day, clock, cells(i, clock))
            for i, (day, clock) in enumerate(zip(days, clocks, strict=True))
        ),
    )
    rows = score_integrated(view, INVOCATION, "close-return-30")["predictions"]
    assert [row["listing_id"] for row in rows] == ["listing:A", "listing:C"]
    assert [row["signal"] for row in rows] == pytest.approx([2.9, 2.9])
