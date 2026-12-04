"""Resumable experiment execution across explicit public and evaluator phases."""

import time
from dataclasses import asdict

from .._contracts import canonical_json, digest
from ..artifacts import ArtifactError, _directory
from ..compatibility.research import open_research, prepare_research
from ..identity import RunIdentity
from ..predictions import _worker
from ..rng import runtime_provenance
from .contracts import child, integer, key, need, read, receipt_from, save
from .methods import execution_sources, required_inputs, score


def _same(root, kind, body, revision, lock):
    """Use exact content for immutable, idempotent stage publication."""
    from .contracts import SCHEMA

    identity = RunIdentity(
        digest(canonical_json({"schema": SCHEMA, "kind": kind, "body": body})), revision, lock
    )
    path = root / identity.run_id
    if not path.exists():
        try:
            return save(root, kind, body, revision, lock)
        except ArtifactError:
            if not path.exists():
                raise
    admitted, actual = read(path, kind)
    need(admitted == body and actual == identity, "Previously committed stage differs")
    return path


def prepare(root, protocol_id, view, revision, lock):
    protocol, identity = read(child(root, "protocols") / key(protocol_id), "protocol")
    need(
        (identity.generator_revision, identity.dependency_lock_sha256) == (revision, lock),
        "Frozen protocol runtime does not match",
    )
    need(protocol["execution_sources"] == execution_sources(), "Frozen method source differs")
    destination = _directory(root) / "projections"
    destination.mkdir(exist_ok=True)
    path, receipt = prepare_research(
        view,
        destination,
        sorted(required_inputs(protocol["methods"])),
        revision=revision,
        lock=lock,
    )
    return {"root": str(path), "receipt": asdict(receipt)}


def _design(protocol, datasets, mode):
    worlds = [asset["world"] for asset in datasets]
    need(
        len(set(worlds)) == len(worlds) <= protocol["replications"]["count"],
        "Duplicate world or exceeded frozen replication count",
    )
    truth_ids = [asset["outcomes"]["manifest_sha256"] for asset in datasets]
    need(len(set(truth_ids)) == len(worlds), "Duplicate native outcome identity across worlds")
    scope = protocol["scope"]
    for dataset in datasets:
        designation = dataset["designation"]
        need(dataset["model"] in protocol["models"], "Model outside the frozen protocol")
        need(
            (scope == "confirmatory" and designation == "holdout")
            or (scope != "confirmatory" and designation != "holdout"),
            "Incompatible development or holdout designation",
        )
        if designation == "holdout":
            need(
                mode == "linux-landlock"
                and protocol["purpose"] == "research"
                and not dataset["limitations"],
                "Holdout requires restricted scoring and an upstream qualification scope",
            )
        checks = dataset["qualification"]["checks"]
        need(
            all(checks.get(k) == "PASS" for k in protocol["required_checks"]),
            "Dataset does not support the protocol's required scope",
        )
        if scope == "confirmatory":
            need(
                all(checks.get(f"G{i}") == "PASS" for i in range(1, 6)),
                "Confirmatory scope requires upstream scoped PASS",
            )


def _step_path(root, token):
    path = root / token
    path.mkdir(exist_ok=True)
    return _directory(path)


def _prediction(root, binding, expected, revision, lock, mode, worker):
    paths = sorted(p for p in root.iterdir() if not p.name.startswith(".sdo-incomplete-"))
    need(len(paths) <= 1, "Multiple artifacts for one frozen prediction unit")
    if paths:
        body, identity = read(paths[0], "predictions")
        fields = {
            "binding",
            "rows",
            "access_mode",
            "environment",
        }
        need(
            set(body) == fields
            and body["binding"] == binding
            and body["access_mode"] == mode
            and body["rows"] == expected
            and (identity.generator_revision, identity.dependency_lock_sha256) == (revision, lock),
            "Frozen predictions disagree with exact protocol, input or ranking",
        )
        return paths[0], body, False, 0.0, 0.0
    if worker is None:
        return None, None, False, 0.0, 0.0
    start = time.perf_counter()
    actual = worker()
    elapsed = time.perf_counter() - start
    worker_s = actual.pop("worker_execution_s", 0.0)
    need(
        actual
        == {
            "projection_sha256": binding["projection_sha256"],
            "method_sha256": binding["method_sha256"],
            "cutoff": binding["cutoff"],
            "rows": expected,
        },
        "Scorer output, cutoff, rank or source lineage differs",
    )
    receipt = {
        "binding": binding,
        "rows": actual["rows"],
        "access_mode": mode,
        "environment": runtime_provenance(),
    }
    return _same(root, "predictions", receipt, revision, lock), receipt, True, elapsed, worker_s


def _invoke(view, method, token, mode, expected):
    if mode == "linux-landlock":
        method_json = canonical_json({key: method[key] for key in ("id", "parameters")}).decode()
        return _worker("laboratory", view.root, token, method_json, view.receipt.projection_sha256)
    return {
        "projection_sha256": view.receipt.projection_sha256,
        "method_sha256": method["sha256"],
        "cutoff": view.receipt.cutoff,
        "rows": expected,
    }


def execute(root, protocol_id, dataset_ids, revision, lock, *, illustrative=False, max_new=None):
    from .outcomes import _truth, evaluate_world, paired_worlds

    wall = time.perf_counter()
    protocol, identity = read(child(root, "protocols") / key(protocol_id), "protocol")
    need(
        (identity.generator_revision, identity.dependency_lock_sha256) == (revision, lock),
        "Incompatible frozen protocol revision or lock",
    )
    need(protocol["execution_sources"] == execution_sources(), "Frozen method source differs")
    need(dataset_ids and len(dataset_ids) == len(set(dataset_ids)), "Missing or duplicate datasets")
    dataset_ids = sorted(key(value) for value in dataset_ids)
    sources = []
    for identifier in dataset_ids:
        data, meta = read(child(root, "datasets") / identifier, "dataset")
        need(meta.dependency_lock_sha256 == lock, "Incompatible registered dataset lock")
        sources.append((identifier, data, meta.config_sha256))
    mode = "trusted-illustrative" if illustrative else "linux-landlock"
    _design(protocol, [data for _, data, _ in sources], mode)
    if protocol["scope"] == "confirmatory":
        need(len(sources) == protocol["replications"]["count"], "Incomplete frozen holdout roster")
    if any(item["id"] == "tvie-frozen" for item in protocol["methods"]):
        return {
            "status": "BLOCKED",
            "method": "tvie-frozen",
            "reason": "Actual frozen TVIE consumer has no qualified laboratory isolation adapter",
        }
    cutoffs = sum(len(data["projections"]) for _, data, _ in sources)
    total = cutoffs * len(protocol["methods"])
    limits = protocol["limits"]
    need(
        cutoffs <= limits["max_cutoffs"] and total <= limits["max_score_units"],
        "Frozen experiment budget exceeded",
    )
    rows = sum(data["population"] * len(data["projections"]) for _, data, _ in sources)
    need(
        rows * len(protocol["methods"]) <= limits["max_prediction_rows"]
        and total * protocol["evaluation"]["top_k"] <= limits["max_alert_rows"],
        "Frozen result memory bounds exceeded",
    )
    max_new = total if max_new is None else integer(max_new, 1, total)
    plan = {
        "protocol_id": protocol_id,
        "protocol_sha256": identity.config_sha256,
        "datasets": dataset_ids,
        "access_mode": mode,
    }
    fixed = _same(child(root, "plan"), "plan", plan, revision, lock)
    ledger = _step_path(child(root, "runs"), key(fixed.name)[:24])
    steps = child(ledger, "steps")
    completed = []
    counted = 0
    reopen_seconds = 0.0
    method_seconds = 0.0
    publication_seconds = 0.0
    worker_seconds = 0.0
    startup_seconds = 0.0
    observed = {}
    needed = required_inputs(protocol["methods"])
    exhausted = False
    for identifier, dataset, bound in sources:
        active = {
            "dataset": dataset,
            "cutoffs": {},
            "known_closes": {},
            "methods": {m["id"]: {} for m in protocol["methods"]},
        }
        observed[identifier] = active
        for index, item in enumerate(dataset["projections"]):
            started = time.perf_counter()
            receipt = receipt_from(item["receipt"])
            need(
                set(receipt.methods) == needed, "Incompatible or excess observable projection scope"
            )
            view = open_research(
                item["root"],
                receipt,
                revision=receipt.validator_revision,
                lock=lock,
                cutoff=receipt.cutoff,
            )
            reopen_seconds += time.perf_counter() - started
            population = sorted(listing for listing, _ in view.inputs(sorted(needed)[0])[-1][2])
            need(
                len(population) == dataset["population"]
                and len(set(population)) == len(population),
                "Missing eligible population binding",
            )
            active["cutoffs"][receipt.cutoff] = population
            close_method = next(
                (item for item in sorted(needed) if item != "reported-revenue"), None
            )
            if close_method:
                active["known_closes"][receipt.cutoff[:10]] = {
                    listing: cell[0]
                    for listing, cell in view.inputs(close_method)[-1][2]
                    if cell[1] == "AVAILABLE"
                }
            for method in protocol["methods"]:
                binding = {
                    "plan_id": fixed.name,
                    "protocol_sha256": identity.config_sha256,
                    "dataset_sha256": bound,
                    "dataset_view_id": view.dataset_id,
                    "source_view_sha256": receipt.source_view_sha256,
                    "projection_sha256": receipt.projection_sha256,
                    "cutoff": receipt.cutoff,
                    "method_id": method["id"],
                    "method_sha256": method["sha256"],
                    "eligible_population_sha256": digest(canonical_json(population)),
                    "unit": index,
                }
                token = digest(canonical_json(binding))[:32]
                native_start = time.perf_counter()
                expected = score(view, method, token)
                method_seconds += time.perf_counter() - native_start
                unit = _step_path(steps, token[:16])
                started = time.perf_counter()
                worker = (
                    None
                    if counted == max_new
                    else lambda: _invoke(view, method, token, mode, expected)
                )
                path, artifact, written, elapsed, worker_s = _prediction(
                    unit, binding, expected, revision, lock, mode, worker
                )
                publication_seconds += time.perf_counter() - started - elapsed
                worker_seconds += worker_s
                if mode == "linux-landlock":
                    startup_seconds += max(0.0, elapsed - worker_s)
                if path is None:
                    exhausted = True
                    break
                counted += written
                worker_manifest = (path / "run_manifest.json").read_bytes()
                completed.append([token, path.name, digest(worker_manifest)])
                active["methods"][method["id"]][receipt.cutoff] = artifact["rows"]
            if exhausted:
                break
        if exhausted:
            break
    if exhausted:
        return {
            "status": "PARTIAL",
            "plan_id": fixed.name,
            "frozen_score_units": len(completed),
            "planned_score_units": total,
        }

    need(len(completed) == total, "Incomplete frozen prediction set")
    frozen = _same(
        child(ledger, "seal"),
        "prediction-set",
        {"plan_id": fixed.name, "ordered_prediction_artifacts": completed},
        revision,
        lock,
    )
    # All prediction artifacts are sealed before this first evaluator-side outcome open.
    evaluated = time.perf_counter()
    comparisons = []
    private_worlds = set()
    for identifier, _, _ in sources:
        active = observed[identifier]
        dataset = active["dataset"]
        truth = _truth(dataset, protocol["evaluation"], limits["max_outcome_bytes"])
        need(
            truth.native_world not in private_worlds,
            "Aliased native world is not an independent replicate",
        )
        private_worlds.add(truth.native_world)
        native_days = {session[0]: index for index, session in truth.sessions.items()}
        for day, closes in active["known_closes"].items():
            for listing, close in closes.items():
                native = truth.bars.get((listing, native_days.get(day)))
                need(
                    native is not None and native[1] == close,
                    "Native outcome and observable close differ",
                )
        outcomes = {
            name: evaluate_world(truth, active["cutoffs"], rows, protocol["evaluation"])
            for name, rows in active["methods"].items()
        }
        comparisons.append({"world": dataset["world"], "methods": outcomes})
    baseline = {
        method["id"]: paired_worlds(
            [world["methods"] for world in comparisons],
            protocol["candidate"],
            method["id"],
            protocol["uncertainty"],
        )
        for method in protocol["methods"]
        if method["id"] != protocol["candidate"]
    }
    body = {
        "status": "COMPLETE",
        "scope": protocol["scope"],
        "purpose": protocol["purpose"],
        "profile_certified": False,
        "plan_id": fixed.name,
        "prediction_set_id": frozen.name,
        "independent_worlds": len(comparisons),
        "planned_worlds": protocol["replications"]["count"],
        "worlds": comparisons,
        "paired_comparisons": baseline,
        "access_mode": mode,
    }
    report_started = time.perf_counter()
    report_path = _same(child(ledger, "reports"), "report", body, revision, lock)
    return {
        "status": "COMPLETE",
        "plan_id": fixed.name,
        "report": str(report_path),
        "prediction_set": str(frozen),
        "frozen_score_units": total,
        "new_score_units": counted,
        "timing_s": {
            "reopening": reopen_seconds,
            "deterministic_ranking_check": method_seconds,
            "prediction_publication_and_readback": publication_seconds,
            "restricted_method_and_read_s": worker_seconds,
            "restricted_startup_and_transport_s": startup_seconds,
            "independent_outcomes": report_started - evaluated,
            "report_publication": time.perf_counter() - report_started,
            "complete_invocation": time.perf_counter() - wall,
        },
    }
