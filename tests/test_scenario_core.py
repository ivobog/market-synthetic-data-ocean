import json
import shutil
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from technical_case import config, shares

from sdo._contracts import digest, strict_json
from sdo.adversarial import MUTATIONS, create_adversarial
from sdo.artifacts import ArtifactError, FileRecord, StreamPublication, verify_artifact
from sdo.core import ATTRIBUTION, CONTEXT, generate, handoff, paired, verify_run
from sdo.identity import RunIdentity
from sdo.isolation import IsolationUnavailable
from sdo.market import MarketEngine, MarketError, canonical_line, iter_native
from sdo.predictions import (
    PREDICTIONS,
    evaluate,
    freeze,
    isolation_evidence,
    rank_observations,
    verify_predictions,
)
from sdo.public_data import (
    MANIFEST,
    OBS,
    REL,
    json_rows,
    seal_manifest,
    validate_row,
    verify_public,
)
from sdo.qualification import CHECKS, PROFILES, check_pair, check_repeat, check_schedule, qualify
from sdo.scenario import Assignment, Scenario, named_scenario
from sdo.technical import Catalogue
from sdo.technical.inputs import parse_stamp

CATALOGUE = Catalogue.load(Path(__file__).resolve().parents[1] / "contracts")
LINEAGE = {"revision": "a" * 40, "lock": "b" * 64}


def assignment(
    name,
    start,
    contribution,
    *,
    scope="issuer",
    target="issuer:SYN000005",
    duration=4,
    enabled=True,
):
    return Assignment(
        name, "scheduled-return", 1, scope, target, start, duration, contribution, enabled
    )


def day(case, index):
    return case.calendar().at(index).date.isoformat()


@pytest.mark.parametrize(
    ("name", "legs"),
    [
        ("control", ()),
        ("sustained-advance", (("issuer:SYN000005", 2, 6, 0.012),)),
        ("negative-control", (("issuer:SYN000005", 2, 6, -0.012),)),
        ("failed-advance", (("issuer:SYN000005", 2, 3, 0.012), ("issuer:SYN000005", 5, 3, -0.018))),
        (
            "pullback-recovery",
            (("issuer:SYN000005", 2, 3, -0.014), ("issuer:SYN000005", 5, 3, 0.016)),
        ),
        (
            "failed-recovery",
            (("issuer:SYN000005", 2, 3, -0.018), ("issuer:SYN000005", 5, 3, 0.004)),
        ),
        ("sector-rotation", (("sector:XLK", 2, 5, 0.012), ("sector:XLF", 2, 5, -0.012))),
        ("market-stress", (("market", 2, 4, -0.025),)),
    ],
)
def test_named_scenario_independent_schedule_oracle(name, legs):
    market = config(11, 9)
    schedules = named_scenario(
        name,
        issuer="issuer:SYN000005",
        sectors=("sector:XLK", "sector:XLF"),
        start=day(market, 2),
        turn=day(market, 5),
    )
    base = MarketEngine(market).advance(9)
    experiment = MarketEngine(market, scenario=schedules).advance(9)
    for index in experiment.indices:
        for n, entry in enumerate(market.listings):
            delta = sum(
                v
                for target, start, width, v in legs
                if target in ("market", entry.issuer_id, entry.sector_id)
                and start <= index < start + width
            )
            assert experiment.log_returns[n, index] == pytest.approx(
                base.log_returns[n, index] + delta, abs=2e-16
            )
            bar = experiment.bars[index]
            assert bar.overnight[n] == base.bars[index].overnight[n]
            assert bar.intraday[n] + bar.overnight[n] == pytest.approx(
                experiment.log_returns[n, index], abs=2e-16
            )
            assert bar.close[n] / bar.previous_close[n] == pytest.approx(
                np.exp(experiment.log_returns[n, index]), rel=1e-13
            )


@pytest.mark.parametrize("model", ["F0", "F4-R"])
def test_disabled_exact_prefix_and_checkpoint_schedule_identity(model):
    market = config(11, 10, model=model)
    first = assignment("advance", day(market, 2), 0.01)
    later = assignment("market-stress", day(market, 3), -0.016, scope="market", target="market")
    pending = assignment("pending", day(market, 20), 0.02)
    disabled = replace(first, enabled=False)
    scenario = Scenario((first, later, pending))
    project = dict(include_warmup=True, private_factors=True)
    assert list(iter_native(market, **project)) == list(
        iter_native(market, scenario=Scenario((disabled,)), **project)
    )
    reference = MarketEngine(market, scenario=scenario).advance(10)
    for cursor in (1, 3, 4, 7):
        engine = MarketEngine(market, scenario=scenario)
        engine.advance(cursor)
        checkpoint = engine.checkpoint()
        with pytest.raises(MarketError):
            MarketEngine.restore(market, checkpoint)
        with pytest.raises(MarketError, match="scenario mismatch"):
            MarketEngine.restore(market, checkpoint, scenario=Scenario((pending,)))
        replay = MarketEngine.restore(market, checkpoint, scenario=scenario).advance(10 - cursor)
        np.testing.assert_array_equal(replay.log_returns, reference.log_returns[:, cursor:])
        for tail, full in zip(replay.bars, reference.bars[cursor:], strict=True):
            np.testing.assert_array_equal(tail.close, full.close)
            np.testing.assert_array_equal(tail.volume, full.volume)
    short = MarketEngine(config(11, 4, model=model), scenario=scenario).advance(4)
    np.testing.assert_array_equal(short.log_returns, reference.log_returns[:, :4])
    with pytest.raises(MarketError, match="exact sessions"):
        MarketEngine(market, scenario=Scenario((replace(first, start="2023-11-23"),)))
    with pytest.raises(MarketError, match="Unsupported"):
        replace(first, version=2)
    with pytest.raises((MarketError, ValueError)):
        replace(first, log_return=float("inf"))
    with pytest.raises(MarketError, match="Duplicate"):
        Scenario((first, replace(first, id="clone")))
    independent = [replace(first, id=f"rule-{i}", duration=i, log_return=0.03) for i in (1, 2, 3)]
    with pytest.raises(MarketError, match="Combined"):
        MarketEngine(market, scenario=Scenario(tuple(independent)))


def test_combined_scenario_rejects_unrepresentable_price():
    market = config(1, 3)
    fixed = replace(market.parameters.issuer_defaults, sigma_issuer=0.0, daily_log_drift=0.0)
    market = replace(
        market,
        parameters=replace(
            market.parameters,
            sigma_market=0.0,
            sigma_sector=0.0,
            issuer_defaults=fixed,
            initial_close=1.77e308,
        ),
    )
    scenario = Scenario((assignment("overflow", day(market, 0), 0.03, target="issuer:SYN000001"),))
    assert MarketEngine(market).advance(1).bars[0].close[0] > 0
    attempted = MarketEngine(market, scenario=scenario)
    with pytest.raises(MarketError, match="Price overflow"):
        attempted.advance(1)
    with pytest.raises(MarketError, match="failed"):
        attempted.checkpoint()


def test_unimplemented_exclusive_state_conflict_is_rejected(monkeypatch):
    import sdo.scenario as registry

    exclusive = replace(registry.SCHEDULED, exclusive_state="hypothetical-test-state")
    monkeypatch.setattr(registry, "MECHANISMS", {(exclusive.id, exclusive.version): exclusive})
    market = config(11, 5)
    start = day(market, 2)
    scoped = assignment("scoped", start, 0.01)
    broad = assignment("broad", start, 0.01, scope="market", target="market")
    with pytest.raises(MarketError, match="Competing exclusive"):
        MarketEngine(market, scenario=Scenario((scoped, broad)))


@pytest.fixture(scope="module")
def clean_and_pair(tmp_path_factory):
    root = tmp_path_factory.mktemp("sdo-core")
    results = {}
    for model in ("F0", "F4-R"):
        market = config(11, 25, model=model)
        rules = Scenario(
            (
                assignment("issuer", day(market, 5), 0.012),
                assignment("outside", day(market, 30), 0.020),
                assignment("disabled", day(market, 1), -0.030, enabled=False),
                assignment("censored", day(market, 24), -0.010),
            )
        )
        results[model] = paired(
            market, rules, root, CATALOGUE, history="observed", shares=shares(market), **LINEAGE
        )
    return root, results


def test_external_streamed_pair_prefix_outcomes_and_tampering(clean_and_pair, tmp_path):
    _, results = clean_and_pair
    for _, baseline, treated in results.values():
        verify_run(baseline, CATALOGUE)
        verify_run(treated, CATALOGUE)
        receipt = check_pair(baseline, treated)
        assert receipt["lifecycle"] == {"ACTIVATED": 2, "DISABLED": 1, "PENDING": 1}
        assert receipt["reconciled_attribution_rows"] == 5
        assert receipt["exact_pre_activation_records"]["public/" + OBS] > 0
        assert receipt["post_activation_changes"]["stock_bars"] > 0
    _, baseline, treated = results["F0"]
    clone = tmp_path / treated.name
    shutil.copytree(treated, clone)
    attribution = clone / ATTRIBUTION
    payload = attribution.read_bytes()
    first, remaining = payload.split(b"\n", 1)
    attribution.write_bytes(
        canonical_line(strict_json(first) | {"component_log_return": 0.03}) + remaining
    )
    with pytest.raises(ArtifactError, match="contribution"):
        check_schedule(clone)
    with pytest.raises(ArtifactError, match="size|digest"):
        verify_artifact(clone)
    for path in (baseline, treated):
        verify_artifact(path)


def test_checkpoint_compiler_continuation_and_repeat(clean_and_pair, tmp_path):
    _, results = clean_and_pair
    _, baseline, treated = results["F0"]
    market = config(11, 25)
    context = strict_json((treated / CONTEXT).read_bytes())
    replay = generate(
        market,
        tmp_path,
        CATALOGUE,
        scenario=Scenario.from_mapping(context["scenario"]),
        shares=shares(market),
        history="observed",
        checkpoint_at=7,
        branch=context["branch"],
        **LINEAGE,
    )
    assert check_repeat(treated, replay)["scientific_files"] > 10
    assert check_pair(baseline, replay)["reconciled_attribution_rows"] == 5


def test_incomplete_publication_path_and_opaque_boundary(clean_and_pair, tmp_path):
    _, results = clean_and_pair
    _, baseline, _ = results["F0"]
    identity = RunIdentity("c" * 64, "a" * 40, "b" * 64)
    with StreamPublication(tmp_path, identity) as output:
        output.append("public/native/bar.jsonl", b"partial")
        for bad in ("../market", "C:/data", "/absolute", "public/CON"):
            with pytest.raises(ArtifactError, match="Unsafe"):
                output.append(bad, b"")
    with pytest.raises(ArtifactError, match="incomplete"):
        verify_artifact(output.stage)
    hand = handoff(baseline, tmp_path, CATALOGUE)
    with pytest.raises(ArtifactError, match="already exists"):
        handoff(baseline, tmp_path, CATALOGUE)
    manifest = verify_public(hand, catalogue=CATALOGUE)
    assert hand.name == manifest["dataset_id"] and baseline.name not in str(manifest)
    original = (hand / MANIFEST).read_bytes()
    data = strict_json(original)
    del data["manifest_sha256"]
    (hand / MANIFEST).write_bytes(seal_manifest(data | {"latent_state": "hidden"}))
    with pytest.raises(ArtifactError, match="Expected fields"):
        verify_public(hand, catalogue=CATALOGUE)
    (hand / MANIFEST).write_bytes(original)
    unexpected = hand / "unexpected"
    unexpected.write_bytes(b"")
    with pytest.raises(ArtifactError, match="Unexpected"):
        verify_public(hand, catalogue=CATALOGUE)
    unexpected.unlink()
    (hand / data["files"][0]["path"]).unlink()
    with pytest.raises(ArtifactError, match="missing"):
        verify_public(hand, catalogue=CATALOGUE)


def selectors(run):
    public = run / "public"
    day_file = next(public.glob("snapshots/*/stocks.csv")).relative_to(public).as_posix()
    listing_position = next(
        i
        for i, row in enumerate(json_rows(public / "native/universe.jsonl"))
        if row["kind"] == "listing"
    )
    available_price = rolling = None
    for i, row in enumerate(json_rows(public / OBS)):
        if row["status"] != "AVAILABLE":
            continue
        if available_price is None and row["field_id"] == "close":
            available_price = i
        if rolling is None and row["minimum_support"] > 1:
            rolling = i
        if available_price is not None and rolling is not None:
            break
    assert available_price is not None and rolling is not None
    return day_file, listing_position, available_price, rolling


def test_adversarial_real_responses_and_clean_integrity(tmp_path):
    _, required = PROFILES["ADVERSARIAL"]
    assert {CHECKS[key][0] for key in required} == {"G1", "G2", "G3", "G5"}
    market = config(3, 5)
    source = generate(
        market, tmp_path, CATALOGUE, shares=shares(market), history="observed", **LINEAGE
    )
    old = verify_artifact(source)
    csv_name, listing, price, rolling = selectors(source)
    for method in MUTATIONS:
        table, position = OBS, price
        options = {}
        if method in ("header-order", "missing-column"):
            table, position = csv_name, 0
        elif method == "identity-conflict":
            table, position = "native/universe.jsonl", listing
        elif method == "missing-session":
            table, position = "native/sessions.jsonl", 1
        elif method.startswith("lookback"):
            position = rolling
        elif method == "rounding":
            options["digits"] = 2
        mutation = {"version": 1, "table": table, "record": position, "mechanism": method} | options
        artifact, result = create_adversarial(source, tmp_path, CATALOGUE, mutation)
        assert result["status"] == "PASS", result
        verify_artifact(artifact)
        with pytest.raises(ArtifactError, match="Unexpected public contract"):
            verify_public(artifact / "public", catalogue=CATALOGUE)
    assert verify_artifact(source) == old


def test_frozen_predictions_truth_and_future_invariance(clean_and_pair, tmp_path):
    _, results = clean_and_pair
    exp, baseline, treated = results["F0"]
    hand = handoff(treated, tmp_path, CATALOGUE)
    relative = list(json_rows(hand / REL))
    qualified = [row for row in relative if row["status"] == "AVAILABLE"]
    with pytest.raises(ArtifactError, match="nested public value"):
        validate_row(REL, qualified[0] | {"reason_code": {"master_seed": 123}})
    cutoff = min(row["available_at"] for row in qualified)
    readings = list(rank_observations(iter(relative), parse_stamp(cutoff), exp))
    altered = [
        row | {"relative_return": 999.0}
        if row["status"] == "AVAILABLE" and parse_stamp(row["available_at"]) > parse_stamp(cutoff)
        else row
        for row in relative
    ]
    assert list(rank_observations(iter(altered), parse_stamp(cutoff), exp)) == readings
    assert any(a != b for a, b in zip(altered, relative, strict=True))
    artifact = freeze(
        hand, tmp_path, CATALOGUE, experiment=exp, cutoff=cutoff, restricted=False, **LINEAGE
    )
    protocol, frozen = verify_predictions(artifact, hand)
    assert frozen == readings and frozen and protocol["access_mode"].endswith("fixture")
    original = (artifact / PREDICTIONS).read_bytes()
    assert evaluate(artifact, treated)["prediction_count"] == len(frozen)
    with pytest.raises(ArtifactError, match="incompatible"):
        verify_predictions(artifact, baseline / "public")
    with (treated / ATTRIBUTION).open("rb") as stream:
        contents = stream.read()
    try:
        (treated / ATTRIBUTION).write_bytes(contents + b" ")
        with pytest.raises(ArtifactError, match="size"):
            evaluate(artifact, treated)
        assert (artifact / PREDICTIONS).read_bytes() == original
    finally:
        (treated / ATTRIBUTION).write_bytes(contents)
    (artifact / PREDICTIONS).write_bytes(original + b" ")
    with pytest.raises(ArtifactError, match="size"):
        verify_predictions(artifact, hand)
    (artifact / PREDICTIONS).write_bytes(original)
    base_manifest = verify_artifact(artifact)
    first, tail = original.split(b"\n", 1)
    resealed = canonical_line(strict_json(first) | {"signal": 999.0}) + tail
    (artifact / PREDICTIONS).write_bytes(resealed)
    entries = tuple(
        FileRecord(PREDICTIONS, len(resealed), digest(resealed)) if row.path == PREDICTIONS else row
        for row in base_manifest.files
    )
    (artifact / "run_manifest.json").write_bytes(
        replace(base_manifest, files=entries).canonical_bytes()
    )
    with pytest.raises(ArtifactError, match="sealed observable method"):
        verify_predictions(artifact, hand)


def test_actual_isolated_process_or_explicit_platform_block(clean_and_pair, tmp_path):
    _, results = clean_and_pair
    exp, baseline, treated = results["F0"]
    hand = handoff(treated, tmp_path, CATALOGUE)
    try:
        proof = isolation_evidence(hand, treated)
    except IsolationUnavailable as exc:
        result = qualify("FIXTURE", treated, CATALOGUE, pair=(baseline, treated), public=hand)
        assert result["gates"]["G3"] == "BLOCKED" and not result["certified"]
        evidence = next(
            row["observed_value"] for row in result["results"] if row["check_id"] == "C11"
        )
        assert evidence["temporal_integrity"]["status"] == "PASS"
        assert evidence["paired_causality"]["status"] == "PASS"
        assert evidence["process_isolation"]["status"] == "BLOCKED"
        assert evidence["prediction_integrity"]["status"] == "NOT_RUN"
        print("CORE_ISOLATION " + json.dumps({"status": "BLOCKED", "reason": str(exc)}))
        if sys.platform == "linux":
            pytest.skip("Landlock unavailable on this host")
    else:
        assert proof["results"] == ["ALLOWED", "ALLOWED", *(["DENIED"] * 6)]
        cutoff = "2023-12-31T12:00:00Z"
        frozen = freeze(hand, tmp_path, CATALOGUE, experiment=exp, cutoff=cutoff, **LINEAGE)
        assert evaluate(frozen, treated)["prediction_count"] == 11
        assert verify_predictions(frozen, hand)[0]["access_mode"] == "linux-landlock"
        unrelated = results["F4-R"][1:]
        result = qualify(
            "FIXTURE",
            treated,
            CATALOGUE,
            pair=unrelated,
            public=hand,
            predictions=frozen,
        )
        c11 = next(row for row in result["results"] if row["check_id"] == "C11")
        components = {key: value["status"] for key, value in c11["observed_value"].items()}
        assert components == {
            "temporal_integrity": "PASS",
            "paired_causality": "INCONCLUSIVE",
            "process_isolation": "PASS",
            "prediction_integrity": "PASS",
        }
        assert c11["status"] == "INCONCLUSIVE" and not result["certified"]
        print(
            "CORE_ISOLATION "
            + json.dumps(
                proof | {"status": "PASS", "predictions": 11, "unrelated_pair_c11": c11["status"]}
            )
        )
