"""Frozen laboratory artifacts and narrow, validated registry contracts."""

import re
from pathlib import Path

from .._contracts import canonical_json, digest, fields, hex_digest, strict_json
from ..artifacts import ArtifactError, _directory, publish_artifact, verify_artifact
from ..compatibility.blinded import _sealed_bytes
from ..identity import RunIdentity
from ..technical.inputs import parse_stamp

SCHEMA = "sdo-laboratory-v1"
PAYLOAD = "laboratory.json"
REVIEWED_PROJECTION_VALIDATORS = {
    "be00c31db222a081df9a391bfba2c680d64a6a3d",
    "d7f5e134861ed27902e044cd8d2e06be55ea871d",
    "f43050490c7695395a5941f7c7b8d00f6d8e105f",
}


def need(condition, description):
    if not condition:
        raise ArtifactError(description)


def label(value):
    need(type(value) is str and bool(value.strip()), "Expected a nonempty protocol declaration")
    return value


def integer(value, low, high):
    need(type(value) is int and low <= value <= high, "Integer outside laboratory domain")
    return value


def opaque(value):
    need(type(value) is str and re.fullmatch(r"[0-9a-f]{32}", value), "Expected opaque identity")
    return value


def clock(value):
    parsed = parse_stamp(value)
    need(parsed.isoformat().replace("+00:00", "Z") == value, "Expected canonical UTC cutoff")
    return parsed


def key(value, length=64):
    need(type(value) is str and re.fullmatch(rf"[0-9a-f]{{{length}}}", value), "Invalid digest")
    return value


def save(root, kind, body, revision, lock):
    payload = canonical_json({"schema": SCHEMA, "kind": kind, "body": body})
    return publish_artifact(root, RunIdentity(digest(payload), revision, lock), {PAYLOAD: payload})


def read(path, kind):
    manifest = verify_artifact(path)
    need(
        len(manifest.files) == 1 and manifest.files[0].path == PAYLOAD,
        "Unexpected laboratory files",
    )
    payload = _sealed_bytes(Path(path), manifest.files[0])
    obj = fields(strict_json(payload), {"schema", "kind", "body"})
    need(
        canonical_json(obj) == payload
        and obj["schema"] == SCHEMA
        and obj["kind"] == kind
        and manifest.identity.config_sha256 == digest(payload),
        "Unexpected or incorrectly bound laboratory artifact",
    )
    return obj["body"], manifest.identity


def child(root, part):
    root = _directory(root)
    need(
        part in {"datasets", "protocols", "runs", "reports", "steps", "seal", "plan"},
        "Unsupported laboratory directory",
    )
    result = root / part
    result.mkdir(exist_ok=True)
    return _directory(result)


def register_protocol(root, declaration, revision, lock):
    from .methods import describe, execution_sources

    data = fields(
        declaration,
        {
            "scope",
            "purpose",
            "aim",
            "hypothesis",
            "models",
            "eligible_population",
            "sampling_unit",
            "cohorts",
            "candidate",
            "methods",
            "evaluation",
            "acceptance",
            "uncertainty",
            "replications",
            "limits",
            "required_checks",
            "conflicts",
        },
    )
    need(data["scope"] in {"exploratory", "preregistered", "confirmatory"}, "Unknown science scope")
    need(data["purpose"] in {"procedure", "research"}, "Unknown experiment purpose")
    need(data["sampling_unit"] == "world", "World is the independent replication unit")
    for field in ("aim", "hypothesis", "eligible_population"):
        label(data[field])
    need(type(data["models"]) is list and data["models"], "Expected a declared model set")
    for model in data["models"]:
        label(model)
    for text in fields(data["cohorts"], {"development", "validation", "holdout"}).values():
        label(text)
    labels = fields(data["conflicts"], {"tuning", "multiplicity", "exclusion"})
    for text in labels.values():
        label(text)
    need(
        type(data["methods"]) is list and 2 <= len(data["methods"]) <= 8,
        "Method count outside scope",
    )
    methods = [describe(item) for item in data["methods"]]
    ids = [item["id"] for item in methods]
    need(len(set(ids)) == len(ids) and data["candidate"] in ids, "Missing or duplicate method")
    rules = fields(
        data["evaluation"],
        {
            "cutoff",
            "entry",
            "truth",
            "positive_event",
            "top_k",
            "early",
            "late",
            "forward",
        },
        {"extra_forwards", "forward_thresholds", "scenario_positive_ids", "observable_close"},
    )
    need(
        rules["cutoff"] == "qualified-evaluation" and rules["entry"] == "next-regular-open",
        "Unsupported timing policy",
    )
    need(rules["truth"] in {"scenario", "earnings"}, "Unsupported qualified outcome source")
    need(
        rules["positive_event"]
        in {
            "scenario": {"positive-active"},
            "earnings": {"qualified-positive-score", "published-positive-eps"},
        }[rules["truth"]],
        "Outcome predicate differs from declared contract",
    )
    integer(rules["top_k"], 1, 625)
    integer(rules["early"], 0, 20)
    integer(rules["late"], 0, 20)
    integer(rules["forward"], 1, 60)
    horizons = rules.get("extra_forwards", [])
    need(type(horizons) is list and len(horizons) <= 3, "Invalid forward horizons")
    for horizon in horizons:
        integer(horizon, 1, 60)
    need(len(set(horizons)) == len(horizons), "Duplicate forward horizon")
    thresholds = rules.get("forward_thresholds", [])
    need(type(thresholds) is list and len(thresholds) <= 3, "Invalid forward thresholds")
    for thresh in thresholds:
        fields(thresh, {"sessions", "threshold"})
        need(thresh["sessions"] in {rules["forward"], *horizons}, "Undeclared threshold horizon")
        need(
            type(thresh["threshold"]) in {int, float} and -1 <= thresh["threshold"] <= 1,
            "Invalid executable log-return threshold",
        )
    if "scenario_positive_ids" in rules:
        ids = rules["scenario_positive_ids"]
        need(
            rules["truth"] == "scenario" and type(ids) is list and 0 < len(ids) <= 32,
            "Invalid positive scenario cohort",
        )
        for ident in ids:
            label(ident)
    if "observable_close" in rules:
        need(
            rules["truth"] == "scenario" and rules["observable_close"] is True,
            "Invalid observable evidence timing",
        )
    label(data["acceptance"])
    uncertainty = fields(data["uncertainty"], {"method", "confidence", "draws", "seed"})
    need(uncertainty["method"] == "paired-world-percentile", "Unsupported uncertainty method")
    need(
        type(uncertainty["confidence"]) is float and 0.8 <= uncertainty["confidence"] <= 0.99,
        "Unsupported confidence level",
    )
    integer(uncertainty["draws"], 100, 20000)
    integer(uncertainty["seed"], 0, 2**128 - 1)
    replicates = fields(data["replications"], {"count", "precision"})
    integer(replicates["count"], 1, 200)
    label(replicates["precision"])
    limit = fields(
        data["limits"],
        {
            "max_cutoffs",
            "max_score_units",
            "max_outcome_bytes",
            "max_prediction_rows",
            "max_alert_rows",
        },
    )
    integer(limit["max_cutoffs"], 1, 10000)
    integer(limit["max_score_units"], 1, 80000)
    integer(limit["max_outcome_bytes"], 1024, 2**31)
    integer(limit["max_prediction_rows"], 1, 1_000_000)
    integer(limit["max_alert_rows"], 1, 100_000)
    need(type(data["required_checks"]) is list and bool(data["required_checks"]), "Missing gates")
    for check in data["required_checks"]:
        label(check)
    return save(
        child(root, "protocols"),
        "protocol",
        data | {"methods": methods, "execution_sources": execution_sources()},
        revision,
        lock,
    )


def receipt_from(data):
    from ..compatibility.research import METHOD_INPUTS, REPRESENTATION, ResearchReceipt

    fields(
        data,
        {
            "projection_sha256",
            "source_view_sha256",
            "source_files",
            "validator_revision",
            "dependency_lock",
            "cutoff",
            "interval",
            "methods",
            "representation",
        },
    )
    key(data["projection_sha256"])
    key(data["source_view_sha256"])
    key(data["validator_revision"], 40)
    key(data["dependency_lock"])
    cutoff = clock(data["cutoff"])
    interval, methods, source_files = data["interval"], data["methods"], data["source_files"]
    need(
        type(methods) is list
        and methods
        and all(type(item) is str and item in METHOD_INPUTS for item in methods)
        and methods == sorted(set(methods)),
        "Invalid prepared method scope",
    )
    need(
        type(interval) is list
        and len(interval) == 2
        and all(
            type(item) is str and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", item)
            for item in interval
        )
        and interval[0] <= interval[1] == cutoff.date().isoformat(),
        "Invalid prepared interval",
    )
    need(type(source_files) is list and bool(source_files), "Missing prepared source inventory")
    for item in source_files:
        need(type(item) is list and len(item) == 3, "Invalid prepared source inventory entry")
        label(item[0])
        integer(item[1], 0, 2**63 - 1)
        key(item[2])
    need(data["representation"] == REPRESENTATION, "Projection representation is incompatible")
    return ResearchReceipt(
        **(
            data
            | {
                "source_files": tuple(tuple(item) for item in data["source_files"]),
                "interval": tuple(data["interval"]),
                "methods": tuple(data["methods"]),
            }
        )
    )


def register_dataset(root, declaration, revision, lock):
    from .methods import describe

    data = fields(
        declaration,
        {
            "world",
            "designation",
            "model",
            "model_version",
            "generator_revision",
            "generator_tree",
            "lock",
            "population",
            "projections",
            "outcomes",
            "qualification",
            "limitations",
        },
    )
    opaque(data["world"])
    need(
        data["designation"] in {"development", "validation", "holdout"},
        "Unknown cohort designation",
    )
    label(data["model"])
    label(data["model_version"])
    key(data["generator_revision"], 40)
    key(data["generator_tree"], 40)
    need(data["lock"] == lock, "Dataset dependency lock is incompatible")
    integer(data["population"], 1, 5000)
    need(type(data["limitations"]) is list, "Expected scope limits")
    for limit in data["limitations"]:
        label(limit)
    checks = fields(data["qualification"], {"evidence_sha256", "checks"})
    hex_digest(checks["evidence_sha256"])
    need(type(checks["checks"]) is dict and bool(checks["checks"]), "Missing qualified scope")
    for check, verdict in checks["checks"].items():
        label(check)
        need(
            verdict in {"PASS", "FAIL", "BLOCKED", "NOT_RUN", "INCONCLUSIVE", "NOT_APPLICABLE"},
            "Invalid scoped qualification verdict",
        )
    truth = fields(data["outcomes"], {"root", "manifest_sha256"}, {"information"})
    need(Path(truth["root"]).is_absolute(), "Expected a private absolute outcome path")
    key(truth["manifest_sha256"])
    if "information" in truth:
        info = fields(truth["information"], {"root", "manifest_sha256"})
        need(Path(info["root"]).is_absolute(), "Expected an absolute published information path")
        key(info["manifest_sha256"])
    entries = data["projections"]
    need(type(entries) is list and 1 <= len(entries) <= 250, "Projection count outside scope")
    cutoffs, intervals, observable = [], [], {}
    for entry in entries:
        fields(entry, {"root", "receipt"})
        need(Path(entry["root"]).is_absolute(), "Expected an absolute projection path")
        receipt = receipt_from(entry["receipt"])
        need(
            receipt.validator_revision in REVIEWED_PROJECTION_VALIDATORS | {revision}
            and receipt.dependency_lock == lock,
            "Incompatible projection validator or lock",
        )
        cutoffs.append(receipt.cutoff)
        intervals.append(receipt.interval)
        for method in receipt.methods:
            declared = describe(
                {"id": method, "parameters": {"seed": 0} if method == "a-random" else {}}
            )
            observable[method] = {
                field: declared[field] for field in ("field", "unit", "basis", "sessions")
            }
    need(cutoffs == sorted(set(cutoffs)), "Cutoffs must be unique and ascending")
    # Registration binds the curator's exact outcome manifest digest without opening any outcome.
    registry = data | {
        "observation_interval": [
            min(interval[0] for interval in intervals),
            max(interval[1] for interval in intervals),
        ],
        "supported_observables": observable,
    }
    return save(child(root, "datasets"), "dataset", registry, revision, lock)
