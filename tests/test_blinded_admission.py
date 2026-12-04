"""Exercise full scoring admission, sealed future mutations and actual process reads."""

import os
from datetime import timedelta
from secrets import token_bytes
from time import perf_counter

import pytest
from compatibility_case import RELEASED, ROOT, generate_fixture

from sdo._contracts import canonical_json, digest, strict_json
from sdo.artifacts import ArtifactError
from sdo.compatibility.blinded import MANIFEST, QualifiedCompatibility, handoff, verify_view
from sdo.compatibility.research import open_research, prepare_research
from sdo.identity import new_invocation_id
from sdo.isolation import IsolationUnavailable
from sdo.predictions import (
    PREDICTIONS,
    _worker,
    freeze_integrated,
    score_integrated,
    verify_integrated_predictions,
)
from sdo.public_data import seal_manifest

CONTRACTS = ROOT / "contracts"
CUTOFF = "2021-05-06T20:30:00Z"
REVISION, LOCK = "a" * 40, "b" * 64


@pytest.fixture(scope="module")
def diagnostic(tmp_path_factory):
    root = tmp_path_factory.mktemp("diagnostic")
    original = generate_fixture(root / "original")
    changed = generate_fixture(root / "changed", released=RELEASED + timedelta(days=3))
    return original, changed


def publish(source, destination, **options):
    ref = QualifiedCompatibility.admit(source, CONTRACTS)
    return handoff(ref, CONTRACTS, destination, treatment="reference", cutoff=CUTOFF, **options)


def export_prediction(view, output, experiment, *, method="reported-revenue", restricted=False):
    return freeze_integrated(
        view,
        output,
        experiment=experiment,
        method=method,
        revision=REVISION,
        lock=LOCK,
        restricted=restricted,
    )


def test_future_only_mutation_preserves_earlier_admission_and_frozen_predictions(
    diagnostic, tmp_path
):
    original, changed = diagnostic
    assert (original / MANIFEST).read_bytes() != (changed / MANIFEST).read_bytes()
    assert (original / "information/release.jsonl").read_bytes() != (
        changed / "information/release.jsonl"
    ).read_bytes()
    children = [tmp_path / name for name in ("a", "b", "predictions_a", "predictions_b")]
    for child in children:
        child.mkdir()
    opaque, experiment = new_invocation_id(), new_invocation_id()
    pair_identity = {"dataset_id": opaque, "lineage_key": token_bytes(32)}
    first = publish(original, children[0], **pair_identity)
    second = publish(changed, children[1], **pair_identity)
    manifest = verify_view(first)
    assert manifest == verify_view(second)
    for entry in manifest["files"]:
        payload = (first / entry["path"]).read_bytes()
        assert payload == (second / entry["path"]).read_bytes()
        if entry["path"].startswith(("inputs", "information")):
            assert not any(
                label in payload for label in (b"SYNTECH", b'"treatment"', b"run_context")
            )
    assert [item["date"] for item in manifest["sessions"]] == ["2021-05-06"]
    a = export_prediction(first, children[2], experiment)
    b = export_prediction(second, children[3], experiment)
    assert (a / PREDICTIONS).read_bytes() == (b / PREDICTIONS).read_bytes()
    protocol, rows = verify_integrated_predictions(a, first)
    assert rows and protocol["dataset_sha256"] == manifest["manifest_sha256"]
    assert protocol["cutoff"] == CUTOFF
    prepared = [
        prepare_research(root, children[i], ["reported-revenue"], revision=REVISION, lock=LOCK)
        for i, root in enumerate((first, second), 2)
    ]
    assert prepared[0][1] == prepared[1][1]
    past_predictions = [
        score_integrated(
            open_research(root, receipt, revision=REVISION, lock=LOCK, cutoff=CUTOFF),
            experiment,
            "reported-revenue",
        )["predictions"]
        for root, receipt in prepared
    ]
    assert past_predictions[0] == past_predictions[1] == rows
    print(
        "SDO05A_FUTURE_PAIR "
        + canonical_json(
            {
                "status": "PASS",
                "cutoff": CUTOFF,
                "sessions": len(manifest["sessions"]),
                "view_sha256": manifest["manifest_sha256"],
                "predictions": len(rows),
                "prediction_sha256": digest((a / PREDICTIONS).read_bytes()),
                "later_release_changed": True,
                "earlier_inputs_and_output_equal": True,
            }
        ).decode()
    )


def test_immutable_view_reopens_for_multiple_methods(diagnostic, tmp_path):
    view = publish(diagnostic[0], tmp_path)
    token = new_invocation_id()
    a = export_prediction(view, tmp_path, token)
    b = export_prediction(view, tmp_path, token, method="observed-close")
    assert (
        verify_integrated_predictions(a, view)[0]["dataset_sha256"]
        == (verify_integrated_predictions(b, view)[0]["dataset_sha256"])
    )
    assert (a / PREDICTIONS).read_bytes() != (b / PREDICTIONS).read_bytes()
    with pytest.raises(ArtifactError, match="already exists"):
        publish(diagnostic[0], tmp_path, dataset_id=view.name)


@pytest.mark.parametrize("challenge", ["unknown", "future", "label", "traversal", "unexpected"])
def test_resealed_blinded_inputs_rejected(diagnostic, tmp_path, challenge):
    view = publish(diagnostic[0], tmp_path)
    manifest = strict_json((view / MANIFEST).read_bytes())
    if challenge in ("unknown", "future", "label"):
        name = "inputs/2021-05-06/stock.jsonl"
        path = view / name
        rows = path.read_bytes().splitlines(keepends=True)
        row = strict_json(rows[0])
        if challenge == "unknown":
            row["private_state"] = {"latent": 5}
        elif challenge == "future":
            row["fields"][6][5] = "2021-05-07T20:30:00Z"
        else:
            row["fields"][0][6] = ["efficient"]
        rows[0] = canonical_json(row) + b"\n"
        payload = b"".join(rows)
        path.write_bytes(payload)
        for item in manifest["files"]:
            if item["path"] == name:
                item.update(sha256=digest(payload), size=len(payload))
    elif challenge == "traversal":
        manifest["files"][0]["path"] = "../private.json"
    else:
        (view / "unapproved.txt").write_text("unexpected", encoding="utf-8")
    manifest.pop("manifest_sha256")
    (view / MANIFEST).write_bytes(seal_manifest(manifest))
    with pytest.raises(ArtifactError):
        verify_view(view)


def test_changed_selected_bytes_invalidate_qualified_reference(tmp_path):
    source = generate_fixture(tmp_path / "source")
    reference = QualifiedCompatibility.admit(source, CONTRACTS)
    path = source / "snapshots/reference/2021-05-06/stock.csv"
    path.write_bytes(path.read_bytes().replace(b"SYN000001", b"SYN000002", 1))
    with pytest.raises(ArtifactError, match="Qualified input bytes changed"):
        handoff(reference, CONTRACTS, tmp_path, treatment="reference", cutoff=CUTOFF)


def test_actual_integrated_isolation(diagnostic, tmp_path):
    original, altered = diagnostic
    start = perf_counter()
    ref = QualifiedCompatibility.admit(original, CONTRACTS)
    admitted = perf_counter()
    selected = handoff(ref, CONTRACTS, tmp_path, treatment="reference", cutoff=CUTOFF)
    handed = perf_counter()
    manifest = verify_view(selected)
    reopened = perf_counter()
    twin = publish(altered, tmp_path)
    assert selected.name != twin.name
    output = tmp_path / "frozen"
    output.mkdir()
    token = new_invocation_id()
    if os.name == "nt":
        with pytest.raises(IsolationUnavailable):
            export_prediction(selected, output, token, restricted=True)
        print(
            "SDO05A_C11 "
            + canonical_json({"status": "BLOCKED", "backend": "native Windows"}).decode()
        )
        return

    started = perf_counter()
    scored = _worker("integrated", selected, token, "reported-revenue")
    score_s = perf_counter() - started
    started = perf_counter()
    frozen = export_prediction(selected, output, token, restricted=True)
    freeze_s = perf_counter() - started
    protocol, rows = verify_integrated_predictions(frozen, selected)
    assert rows == scored["predictions"] and rows
    assert protocol["access_mode"] == "linux-landlock"
    assert protocol["dataset_sha256"] == manifest["manifest_sha256"]
    # The evaluator opens its private inputs only after sealing the output.
    private = tmp_path / "evaluator"
    private.mkdir()
    (private / "truth").mkdir()
    for name in (
        "truth/accounting.json",
        "truth/assignments.json",
        "run_manifest.json",
        "config.json",
    ):
        (private / name).write_text("fictional isolation control", encoding="utf-8")
    targets = {
        "permitted observable": selected / MANIFEST,
        "private truth": private / "truth/accounting.json",
        "future snapshot": original / "snapshots/reference/2021-05-07/stock.csv",
        "evaluator manifest": private / "run_manifest.json",
        "private configuration": private / "config.json",
        "private assignment": private / "truth/assignments.json",
        "alternate treatment": twin / MANIFEST,
        "parent traversal": selected / ".." / private.name / "run_manifest.json",
    }
    result = _worker(
        "probe",
        selected,
        payload=canonical_json([("read", str(path)) for path in targets.values()]),
    )
    reads = dict(zip(targets, result["results"], strict=True))
    assert list(reads.values()) == ["ALLOWED", *(["DENIED"] * (len(targets) - 1))]
    receipt = {
        "status": "PASS",
        "backend": "linux-landlock",
        "abi": result["abi"],
        "reads": reads,
        "cutoff": CUTOFF,
        "view_sha256": manifest["manifest_sha256"],
        "predictions": len(rows),
        "prediction_sha256": digest((frozen / PREDICTIONS).read_bytes()),
        "admission_s": admitted - start,
        "handoff_s": handed - admitted,
        "reopen_s": reopened - handed,
        "score_and_verify_s": score_s,
        "freeze_s": freeze_s,
    }
    from resource import RUSAGE_SELF, getrusage

    receipt["evaluator_peak_mib"] = getrusage(RUSAGE_SELF).ru_maxrss / 1024
    print("SDO05A_C11 " + canonical_json(receipt).decode())
