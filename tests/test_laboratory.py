"""Qualification controls for the immutable laboratory procedure."""

import math
import os
from pathlib import Path

import pytest
from compatibility_case import LOCK, REVISION
from laboratory_case import NEGATIVE, POSITIVE, build, declaration

from sdo._contracts import canonical_json
from sdo.artifacts import ArtifactError
from sdo.compatibility.research import PROJECTION, ResearchView, open_research
from sdo.isolation import IsolationUnavailable
from sdo.lab import outcomes, runner
from sdo.lab.contracts import read, receipt_from, register_dataset, register_protocol
from sdo.lab.methods import describe, score, score_worker
from sdo.lab.outcomes import Outcomes, evaluate_world, paired_worlds
from sdo.lab.runner import execute
from sdo.predictions import _rank_integrated, _research_eligible, _worker, score_integrated

DAYS = ("2021-05-06", "2021-05-07", "2021-05-10", "2021-05-11")
RULES = declaration()["evaluation"]


@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    return build(tmp_path_factory.mktemp("lab"))


def test_independent_hand_calculated_metrics():
    sessions = {i: (day, day + "T13:30:00Z", day + "T20:00:00Z") for i, day in enumerate(DAYS)}
    clocks = [day + "T20:30:00Z" for day in DAYS]
    cutoffs = {clock: (POSITIVE, NEGATIVE) for clock in clocks}
    bar = {
        (POSITIVE, 0): (99.0, 100.0),
        (POSITIVE, 1): (100.0, 102.0),
        (POSITIVE, 2): (112.2, 110.0),
        (POSITIVE, 3): (110.0, 121.0),
        (NEGATIVE, 1): (10.0, 9.0),
        (NEGATIVE, 2): (9.0, 8.0),
        (NEGATIVE, 3): (8.0, 8.0),
    }
    hidden = Outcomes(
        sessions,
        bar,
        (("emergence", POSITIVE, 2), ("overlap", POSITIVE, 2), ("missed", NEGATIVE, 3)),
    )
    selection = [(POSITIVE, NEGATIVE), (POSITIVE,), (POSITIVE,), (NEGATIVE,)]
    predictions = {
        when: [{"listing_id": who, "alert_time": when} for who in listings]
        for when, listings in zip(clocks, selection, strict=True)
    }
    m = evaluate_world(hidden, cutoffs, predictions, RULES)
    assert (m["eligible_stock_days"], m["positive_stock_days"], m["negative_stock_days"]) == (
        8,
        5,
        1,
    )
    assert (m["eligible_events"], m["true_alerts"], m["missed_events"]) == (3, 1, 2)
    assert (m["false_alerts"], m["repeated_alerts"], m["censored_forward"]) == (1, 2, 2)
    assert (m["early"], m["on_time"], m["late"], m["delay_sessions"]) == (1, 0, 0, [-1])
    assert (m["precision"], m["recall"], m["coverage"], m["false_per_stock_day"]) == (
        1 / 4,
        1 / 3,
        5 / 8,
        1 / 8,
    )
    assert (m["daily_alert_p50"], m["daily_alert_p95"], m["daily_alert_max"]) == (1, 2, 2)
    early, failed, opening, censored, final = m["details"]
    assert early["event_id"] == "emergence"
    assert early["activation_open_gap_log_return"] == pytest.approx(math.log(1.1))
    assert early["activation_intraday_log_return"] == pytest.approx(math.log(110 / 112.2))
    assert opening["entry_log_return"] == pytest.approx(math.log(121 / 112.2))
    assert failed["entry_log_return"] == pytest.approx(math.log(0.8))
    assert censored["forward_censor"] == "INCOMPLETE_FORWARD_WINDOW"
    assert final["forward_censor"] == "NO_QUALIFIED_NEXT_OPEN"
    zero = evaluate_world(Outcomes(sessions, bar, ()), {}, {}, RULES)
    assert m["unassessable_stock_days"] == 2 and m["unassessable_alerts"] == 1
    assert m["precision_denominator"] == 4
    assert zero["precision"] is zero["recall"] is zero["coverage"] is None
    assert zero["false_per_stock_day"] is zero["daily_alert_p95"] is None


def test_bootstrap_pairs_worlds_and_excludes_null_support():
    def world(a, b):
        names = ("precision", "recall", "false_per_stock_day", "mean_entry_log_return")
        return {"a": dict.fromkeys(names, a), "b": dict.fromkeys(names, b)}

    worlds = [world(1, 0), world(0.5, 0), world(None, 0)]
    pairs = paired_worlds(worlds, "a", "b", declaration()["uncertainty"])
    assert pairs["precision"] == {
        "mean_paired_difference": 0.75,
        "interval": [0.5, 1.0],
        "support_worlds": 2,
        "excluded_worlds": 1,
    }
    assert pairs == paired_worlds(worlds, "a", "b", declaration()["uncertainty"])


def test_registry_rejects_leaky_methods_missing_observations_and_holdout(lab, monkeypatch):
    root, protocol, entries = lab
    missing = read(protocol, "protocol")[0]
    altered = declaration() | {
        "methods": declaration()["methods"]
        + [
            {"id": "future-earnings", "parameters": {"path": "private"}},
        ]
    }
    with pytest.raises(ArtifactError, match="allowlist"):
        register_protocol(root, altered, REVISION, LOCK)
    holdout = register_dataset(root, entries[0][1] | {"designation": "holdout"}, REVISION, LOCK)
    with pytest.raises(ArtifactError, match="designation"):
        execute(root, protocol.name, [holdout.name], REVISION, LOCK, illustrative=True)
    historical = declaration() | {
        "methods": declaration()["methods"]
        + [
            {"id": "close-return-30", "parameters": {}},
        ]
    }
    requested = register_protocol(root, historical, REVISION, LOCK)
    with pytest.raises(ArtifactError, match="projection scope"):
        execute(root, requested.name, [entries[0][0].name], REVISION, LOCK, illustrative=True)
    blocked = register_protocol(
        root,
        declaration()
        | {
            "methods": declaration()["methods"]
            + [
                {"id": "tvie-frozen", "parameters": {}},
            ]
        },
        REVISION,
        LOCK,
    )
    monkeypatch.setattr(
        outcomes, "_truth", lambda *args: pytest.fail("Hidden outcome opened in an invalid run")
    )
    assert execute(root, blocked.name, [entries[0][0].name], REVISION, LOCK)["status"] == "BLOCKED"
    assert missing["methods"][0]["basis"] == "synthetic_unadjusted_usd_v1"
    assert missing["methods"][1]["unit"] == "USD_thousands"
    dataset = read(entries[0][0], "dataset")[0]
    assert dataset["observation_interval"] == [DAYS[0], DAYS[-1]]
    assert dataset["supported_observables"]["observed-close"] == {
        "field": "close",
        "unit": "USD/share",
        "basis": "synthetic_unadjusted_usd_v1",
        "sessions": 1,
    }


@pytest.mark.parametrize("evidence_exists", [False, True])
def test_confirmatory_execution_blocks_relabelled_development(
    lab, tmp_path, monkeypatch, evidence_exists
):
    _, _, entries = lab
    declared = declaration()
    protocol = register_protocol(
        tmp_path,
        declared
        | {
            "scope": "confirmatory",
            "purpose": "research",
            "replications": declared["replications"] | {"count": len(entries)},
        },
        REVISION,
        LOCK,
    )
    datasets = []
    checks = dict.fromkeys(("PROJECTION", "NATIVE", "G1", "G2", "G3", "G4", "G5"), "PASS")
    for _, spec, _ in entries:
        evidence = spec["outcomes"]["manifest_sha256"] if evidence_exists else "0" * 64
        asset = register_dataset(
            tmp_path,
            spec
            | {
                "designation": "holdout",
                "limitations": [],
                "qualification": {"evidence_sha256": evidence, "checks": checks},
            },
            REVISION,
            LOCK,
        )
        datasets.append(asset.name)

    def unexpected(*args, **kwargs):
        pytest.fail("Confirmatory execution attempted data access, scoring, or publication")

    for operation in ("open_research", "score", "_invoke", "_prediction", "_same"):
        monkeypatch.setattr(runner, operation, unexpected)
    monkeypatch.setattr(outcomes, "_truth", unexpected)

    for illustrative in (False, True):
        assert execute(
            tmp_path, protocol.name, datasets, REVISION, LOCK, illustrative=illustrative
        ) == {
            "status": "BLOCKED",
            "reason": (
                "Confirmatory execution requires independently qualified "
                "evidence-bound holdout admission"
            ),
        }
    assert {path.name for path in tmp_path.iterdir()} == {"datasets", "protocols"}


def test_resume_and_freeze_before_opening_truth(lab, monkeypatch):
    root, protocol, entries = lab
    ids = [entry[0].name for entry in entries]
    actual = outcomes._truth
    accesses = []

    def gate(*args):
        plans = [p for p in (root / "runs").iterdir() if (p / "seal").exists()]
        assert len(plans) == 1
        seal = next((plans[0] / "seal").iterdir())
        assert len(read(seal, "prediction-set")[0]["ordered_prediction_artifacts"]) == 18
        accesses.append(args[0]["world"])
        return actual(*args)

    monkeypatch.setattr(outcomes, "_truth", gate)
    options = dict(illustrative=True)
    one = execute(root, protocol.name, ids, REVISION, LOCK, max_new=1, **options)
    assert one["status"] == "PARTIAL" and one["frozen_score_units"] == 1
    assert accesses == []
    full = execute(root, protocol.name, ids, REVISION, LOCK, **options)
    assert full["status"] == "COMPLETE" and full["new_score_units"] == 17
    report, _ = read(full["report"], "report")
    assert report["profile_certified"] is False
    assert len(set(accesses)) == report["independent_worlds"] == 2
    controls = {w["world"]: w["methods"] for w in report["worlds"]}
    candidate = controls[entries[0][1]["world"]]["observed-close"]
    efficient = controls[entries[1][1]["world"]]["observed-close"]
    assert candidate["true_alerts"] == 1
    assert candidate["false_alerts"] > 0 and candidate["censored_forward"] > 0
    assert efficient["eligible_events"] == 0 and efficient["recall"] is None
    again = execute(root, protocol.name, ids[::-1], REVISION, LOCK, **options)
    assert again["new_score_units"] == 0 and again["report"] == full["report"]
    print("SDO06A_PROCEDURE 18 frozen predictions; two generated worlds; immutable resume")


def test_baseline_reuse_and_independent_ties(lab):
    _, protocol, entries = lab
    projection = entries[0][1]["projections"][0]
    receipt = receipt_from(projection["receipt"])
    view = open_research(
        projection["root"], receipt, revision=REVISION, lock=LOCK, cutoff=receipt.cutoff
    )
    methods = read(protocol, "protocol")[0]["methods"]
    opaque = "1" * 32
    for method in methods:
        method_arg = canonical_json({k: method[k] for k in ("id", "parameters")}).decode("utf-8")
        wire = score_worker(
            projection["root"],
            opaque,
            method_arg,
            receipt.projection_sha256,
            rank_integrated=_rank_integrated,
            research_eligible=_research_eligible,
        )
        assert wire["rows"] == score(view, method, opaque)
        assert wire["method_sha256"] == method["sha256"]
        assert wire["cutoff"] == receipt.cutoff
    for method in methods[:2]:
        baseline = score_integrated(view, opaque, method["id"])["predictions"]
        assert score(view, method, opaque) == [
            {
                key: row[key]
                for key in ("listing_id", "alert_time", "rank", "signal", "observation_refs")
            }
            for row in baseline
        ]
    seeded = score(view, methods[2], opaque)
    assert seeded == score(view, methods[2], "2" * 32)
    assert [row["signal"] for row in seeded] != [
        row["signal"]
        for row in score(
            view,
            describe({"id": "independent-random", "parameters": {"seed": 777}}),
            opaque,
        )
    ]

    same = (
        100.0,
        "AVAILABLE",
        None,
        "USD/share",
        methods[0]["basis"],
        receipt.cutoff,
        ("a",),
        None,
    )
    tied = ResearchView(
        view.root,
        view.receipt,
        view.dataset_id,
        ((receipt.cutoff[:10], receipt.cutoff, {"close": ((NEGATIVE, same), (POSITIVE, same))}),),
    )
    assert [row["listing_id"] for row in score(tied, methods[0], opaque)] == [POSITIVE, NEGATIVE]


def test_actual_lab_isolation(lab):
    root, protocol, entries = lab
    asset, spec, original = entries[0]
    projection = spec["projections"][0]
    current = Path(projection["root"])
    later = Path(spec["projections"][1]["root"])
    alternative = Path(entries[1][1]["projections"][0]["root"])
    receipt = receipt_from(projection["receipt"])
    method = declaration()["methods"][0]
    method_json = canonical_json(method).decode()
    arguments = ("1" * 32, method_json, receipt.projection_sha256)
    if os.name == "nt":
        with pytest.raises(IsolationUnavailable):
            _worker("laboratory", current, *arguments)
        print("SDO06A_LAB_ISOLATION BLOCKED native Windows")
        return

    report = execute(root, protocol.name, [asset.name], REVISION, LOCK)
    assert report["status"] == "COMPLETE"
    assert report["new_score_units"] == 9
    assert report["timing_s"]["restricted_startup_and_transport_s"] > 0
    admitted = open_research(current, receipt, revision=REVISION, lock=LOCK, cutoff=receipt.cutoff)
    truth = Path(spec["outcomes"]["root"]) / "truth/attribution.jsonl"
    evaluator = asset / "laboratory.json"
    files = (
        current / PROJECTION,
        original[0] / "information.jsonl",
        truth,
        later / PROJECTION,
        alternative / PROJECTION,
        evaluator,
        current / ".." / alternative.name / PROJECTION,
    )
    assert all(p.is_file() for p in files)
    result = _worker(
        "probe", current, payload=canonical_json([["read", str(path)] for path in files])
    )
    assert result["results"] == ["ALLOWED"] + ["DENIED"] * 6
    disk = current / PROJECTION
    payload = disk.read_bytes()
    expected = score(admitted, describe(method), arguments[0])
    try:
        disk.write_bytes(payload.replace(b'"cutoff"', b'"fakout"', 1))
        with pytest.raises(ArtifactError, match="digest"):
            _worker("laboratory", current, *arguments)
        with pytest.raises(ArtifactError, match="digest"):
            open_research(current, receipt, revision=REVISION, lock=LOCK, cutoff=receipt.cutoff)
        assert score(admitted, describe(method), arguments[0]) == expected
    finally:
        disk.write_bytes(payload)
    print(
        "SDO06A_LAB_ISOLATION "
        + canonical_json(
            {
                "score_units": report["new_score_units"],
                "filesystem": result["results"],
                "changed_disk_rejected": True,
                "immutable_snapshot_reused": True,
                "restricted_seconds": report["timing_s"]["restricted_startup_and_transport_s"],
            }
        ).decode()
    )


def test_efficient_earnings_activation_reads_native_qualified_event(lab):
    _, _, entries = lab
    spec = entries[1][1]
    truth = outcomes._truth(spec, RULES | {"truth": "earnings"}, 2**24)
    tape = Path(spec["outcomes"]["root"]) / "truth/earnings_events.jsonl"
    from sdo._contracts import strict_json

    rows = [strict_json(line) for line in tape.read_bytes().splitlines()]
    selected = [
        (row["event_id"], row["listing"], row["index"])
        for row in rows
        if row["status"] == "QUALIFIED"
        and row["index"] in truth.sessions
        and row["observable_z"] > 0
    ]
    assert rows
    assert truth.events == tuple(sorted(selected))


def test_same_open_is_ineligible_before_public_release_and_missing_bar():
    sessions = {i: (day, day + "T13:30:00Z", day + "T20:00:00Z") for i, day in enumerate(DAYS)}
    before = DAYS[0] + "T20:30:00Z"
    at = DAYS[1] + "T20:30:00Z"
    events = (("report", POSITIVE, 2),)
    hidden = Outcomes(
        sessions,
        {
            (POSITIVE, 1): (100.0, 101.0),
            (POSITIVE, 2): (101.0, 102.0),
            (POSITIVE, 3): (102.0, 103.0),
        },
        events,
        releases={events[0][:2]: at},
    )
    cutoffs = {before: [POSITIVE, NEGATIVE], at: [POSITIVE]}
    predictions = {
        t: [{"listing_id": listing, "alert_time": t} for listing in roster]
        for t, roster in cutoffs.items()
    }
    first, missing, later = evaluate_world(hidden, cutoffs, predictions, RULES)["details"]
    assert first["detection"] == "FALSE" and first["event_id"] is None
    assert missing["next_open"] is not None and missing["first_eligible_execution"] is None
    assert missing["forward_censor"] == "NO_EXECUTABLE_LISTING_BAR"
    assert later["detection"] == "ON_TIME" and later["event_public_at"] == at
