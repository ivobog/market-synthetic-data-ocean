"""Run the fixed SDO-06B development protocols over retained native sources."""

import argparse
import math
import subprocess
from dataclasses import asdict
from pathlib import Path
from time import perf_counter

from benchmark_research_access import counters

from sdo._contracts import canonical_json, digest, strict_json
from sdo.lab.contracts import read, register_dataset, register_protocol
from sdo.lab.runner import execute
from sdo.lab.studies import A, B
from sdo.lab.study_admission import (
    _file_digest,
    bind_information,
    evaluator_earnings,
    evaluator_market,
    information_source,
    market_source,
    prepare_earnings,
    prepare_relative,
)

POSITIVE_A = [
    "sustained-advance-advance",
    "pullback-recovery-recovery",
    "sector-rotation-rotate-in",
]


def protocol(kind):
    early = kind == "A"
    methods = A if early else B
    evaluation = {
        "cutoff": "qualified-evaluation",
        "entry": "next-regular-open",
        "truth": "scenario" if early else "earnings",
        "positive_event": "positive-active" if early else "published-positive-eps",
        "top_k": 5,
        "early": 5 if early else 0,
        "late": 5 if early else 2,
        "forward": 5,
        "extra_forwards": [20] if early else [20, 60],
    }
    if early:
        evaluation.update(scenario_positive_ids=POSITIVE_A, observable_close=True)
    else:
        evaluation["forward_thresholds"] = [
            {"sessions": 5, "threshold": 0},
            {"sessions": 5, "threshold": math.log1p(0.02)},
            {"sessions": 20, "threshold": 0},
        ]
    return {
        "scope": "preregistered",
        "purpose": "research",
        "aim": "Early relative-strength detection"
        if early
        else "Published earnings opportunity discrimination",
        "hypothesis": "The fixed combined method may improve the declared development estimands.",
        "models": ["F0"],
        "eligible_population": "Full 625-listing fictional universe with common qualified support",
        "sampling_unit": "world",
        "cohorts": {
            "development": "Fixed independent market development worlds"
            if early
            else "Retained SDO-04D standard history and compatible treatments of one world",
            "validation": "Not used",
            "holdout": "Untouched; L01 blocks confirmatory execution",
        },
        "candidate": "a-combined" if early else "b-r6-revision",
        "methods": [
            {"id": method, "parameters": {"seed": 682113} if method == "a-random" else {}}
            for method in methods
        ],
        "evaluation": evaluation,
        "acceptance": "Development comparison only. See the frozen design for future margins.",
        "uncertainty": {
            "method": "paired-world-percentile",
            "confidence": 0.95,
            "draws": 2000,
            "seed": 682121,
        },
        "replications": {
            "count": 3 if early else 1,
            "precision": "Bounded initial development design.",
        },
        "limits": {
            "max_cutoffs": 72,
            "max_score_units": 576,
            "max_outcome_bytes": 2**28,
            "max_prediction_rows": 500000,
            "max_alert_rows": 5000,
        },
        "required_checks": ["SCOPED_PANEL", "NATIVE_MARKET"],
        "conflicts": {
            "tuning": "No additional alternatives after the frozen design.",
            "multiplicity": "All development contrasts descriptive.",
            "exclusion": "Complete roster; causal/same-basis admission, explicit censoring.",
        },
    }


def write(path, value):
    with path.open("xb") as stream:
        stream.write(canonical_json(value) + b"\n")


def encode_outcome(path):
    return {"root": str(path), "manifest_sha256": _file_digest(path / "run_manifest.json")}


def dataset(root, source, preparation, native, revision, lock, generator_tree, information=None):
    outcomes = encode_outcome(native)
    if information:
        outcomes["information"] = encode_outcome(information)
    declaration = {
        "world": digest(source.config.world_id.encode())[:32],
        "designation": "development",
        "model": source.config.experiment.model.id,
        "model_version": source.config.model_version,
        "generator_revision": source.identity.generator_revision,
        "generator_tree": generator_tree,
        "lock": lock,
        "population": len(source.config.listings),
        "projections": [
            {"root": str(path), "receipt": asdict(receipt)} for path, receipt in preparation
        ],
        "outcomes": outcomes,
        "qualification": {
            "evidence_sha256": source.manifest_sha256,
            "checks": {"SCOPED_PANEL": "PASS", "NATIVE_MARKET": "PASS"},
        },
        "limitations": ["Fixed fictional development scope; confirmatory admission blocked."],
    }
    return register_dataset(root, strict_json(canonical_json(declaration)), revision, lock)


def trajectories(sources):
    selected = []
    for raw in sources:
        source, provenance = raw
        path = source.root / "public/native/market_bars.jsonl"
        schedule = [row for row in provenance["assignments"] if row["scope"] == "issuer"]
        chosen = {row["target"].replace("issuer:", "listing:") + ":XNYS" for row in schedule}
        rows = []
        with path.open("rb") as stream:
            for line in stream:
                row = strict_json(line)
                if row["listing_id"] in chosen and 69 <= row["session_index"] <= 110:
                    rows.append(
                        {
                            key: row[key]
                            for key in (
                                "listing_id",
                                "session_index",
                                "session_date",
                                "open",
                                "close",
                            )
                        }
                    )
        selected.append({"world": provenance["world"], "assignments": schedule, "bars": rows})
    return selected


def provision_a(native_root, root, projection, outcomes, revision, lock):
    sources, assets, times = [], [], []
    for record in sorted(native_root.glob("world-*.json")):
        stamp = perf_counter()
        provenance = strict_json(record.read_bytes())
        source = market_source(native_root / provenance["run"], provenance["manifest_sha256"])
        start = perf_counter()
        panels = prepare_relative(source, projection, range(69, 93), revision, lock)
        prep = perf_counter() - start
        native = evaluator_market(source, outcomes, "A")
        asset = dataset(root, source, panels, native, revision, lock, provenance["generator_tree"])
        assets.append(asset.name)
        sources.append((source, provenance))
        times.append(
            {
                "world": provenance["world"],
                "prepared_s": prep,
                "admission_and_prepare_s": perf_counter() - stamp,
            }
        )
        print("A prepared world", provenance["world"], flush=True)
    return {"all": assets}, times, sources


def provision_b(plan, root, projection, outcomes, revision, lock):
    requested = strict_json(plan.read_bytes())
    assets, times, sources = {}, [], []
    panels = None
    for name, provenance in requested["markets"].items():
        stamp = perf_counter()
        source = market_source(provenance["root"], provenance["digest"])
        if panels is None:
            start = perf_counter()
            interval = source.manifest["session_range"]
            info = information_source(
                requested["information"]["root"],
                requested["information"]["digest"],
                (interval["start"], interval["end"]),
            )
            market_config = source.config.canonical_bytes()
            panels, coverage = prepare_earnings(
                source, info, projection, range(source.config.stop_index), revision, lock
            )
            labels = evaluator_earnings(source, info, outcomes, revision, lock)
            write(root / "earnings-coverage.json", coverage)
            times.append({"shared_preparation_s": perf_counter() - start})
        bind_information(source, info)
        assert source.config.canonical_bytes() == market_config
        native = evaluator_market(source, outcomes, "B")
        asset = dataset(root, source, panels, native, revision, lock, provenance["tree"], labels)
        assets[name] = [asset.name]
        times.append({"treatment": name, "market_admission_s": perf_counter() - stamp})
        sources.append((source, provenance))
        print("B prepared treatment", name, flush=True)
    return assets, times, sources


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("A", "B"))
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--illustrative", action="store_true")
    args = parser.parse_args()
    start = perf_counter()
    root = args.output.resolve()
    root.mkdir()
    projection, outcomes = root / "projections", root / "native-evaluator"
    projection.mkdir()
    outcomes.mkdir()
    revision, tree = subprocess.check_output(
        ["git", "rev-parse", "HEAD", "HEAD^{tree}"], text=True
    ).splitlines()
    lock = digest(Path("uv.lock").read_bytes())
    declared = protocol(args.kind)
    protocol_id = register_protocol(root, declared, revision, lock).name
    write(root / "development-protocol.json", declared)
    if args.kind == "A":
        assets, preparation, sources = provision_a(
            args.source, root, projection, outcomes, revision, lock
        )
    else:
        assets, preparation, sources = provision_b(
            args.source, root, projection, outcomes, revision, lock
        )
    write(
        root / "admission.json",
        {"protocol": protocol_id, "datasets": assets, "preparation": preparation},
    )
    execution = {}
    for label, ids in assets.items():
        result = execute(root, protocol_id, ids, revision, lock, illustrative=args.illustrative)
        assert result["status"] == "COMPLETE", result
        report = read(result["report"], "report")[0]
        write(root / f"world-results-{label}.json", report)
        execution[label] = result
        print(label, "complete", result["frozen_score_units"], result["timing_s"], flush=True)
    if args.kind == "A":
        write(root / "representative-trajectories.json", trajectories(sources))
    write(
        root / "study-performance.json",
        {
            "revision": revision,
            "tree": tree,
            "lock": lock,
            "preparation": preparation,
            "execution": execution,
            "elapsed_total_s": perf_counter() - start,
            "memory": counters(),
            "retained_bytes": sum(
                path.stat().st_size for path in root.rglob("*") if path.is_file()
            ),
            "source_worlds_regenerated": 0,
            "raw_native_sources": [
                {"manifest_sha256": s.manifest_sha256, "provenance": row} for s, row in sources
            ],
        },
    )


if __name__ == "__main__":
    main()
