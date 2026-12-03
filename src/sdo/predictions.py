"""Observable-only rank smoke, frozen output and separate truth join."""

import math
import os
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

from ._contracts import canonical_json, digest, fields, strict_json
from .artifacts import ArtifactError, publish_artifact, verify_artifact
from .calendar import CALENDAR_VERSION, FIRST_DATE, LAST_DATE, CalendarSpec, SessionCalendar
from .core import ATTRIBUTION
from .identity import RunIdentity
from .isolation import IsolationUnavailable, restrict_to
from .market.records import canonical_line, utc_text
from .public_data import REL, admitted_relative_rows, json_rows, validate_row, verify_public
from .technical.inputs import parse_stamp

METHOD = {
    "id": "sdo-ranked-relative-spy",
    "version": 1,
    "field_id": "stock_r1m",
    "benchmark_id": "fund:SPY",
    "ranking": "latest-known-then-descending-relative-return-listing-id",
    "execution_assumption": "hypothetical-next-regular-open-no-fill-modeled",
}
METHOD_DIGEST = digest(canonical_json(METHOD))
PREDICTIONS = "experiment/predictions.jsonl"
PROTOCOL = "experiment/protocol.json"


def rank_observations(rows, cutoff, experiment):
    admitted = {}
    for row in rows:
        validate_row(REL, row)
        if (
            row["field_id"] != METHOD["field_id"]
            or row["benchmark_id"] != METHOD["benchmark_id"]
            or row["qualification"] != "QUALIFIED"
            or row["status"] != "AVAILABLE"
            or parse_stamp(row["available_at"]) > cutoff
        ):
            continue
        listing = row["entity_id"]
        prior = admitted.get(listing)
        if prior is not None and prior["session_index"] == row["session_index"]:
            raise ArtifactError("Duplicate eligible relative row")
        if prior is None or row["session_index"] > prior["session_index"]:
            admitted[listing] = row
    ranked = sorted(admitted.items(), key=lambda item: (-item[1]["relative_return"], item[0]))
    for pos, (listing, row) in enumerate(ranked, 1):
        yield {
            "experiment_id": experiment,
            "method_id": METHOD["id"],
            "method_version": METHOD["version"],
            "frozen_method_sha256": METHOD_DIGEST,
            "listing_id": listing,
            "alert_time": utc_text(cutoff),
            "observation_refs": row["source_refs"],
            "signal": row["relative_return"],
            "rank": pos,
            "execution_assumption": METHOD["execution_assumption"],
            "status": "QUALIFIED",
        }


def _worker(mode, root, *args, payload=None):
    env = {key: os.environ[key] for key in ("PATH", "SystemRoot") if key in os.environ}
    result = subprocess.run(
        [sys.executable, "-B", "-m", "sdo.predictions", mode, str(Path(root).absolute()), *args],
        input=payload,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
        env=env,
        cwd=root,
        timeout=180,
    )
    if result.returncode == 3:
        raise IsolationUnavailable(result.stderr.decode().strip())
    if result.returncode:
        raise ArtifactError(result.stderr.decode().strip() or "Restricted worker failed")
    return strict_json(result.stdout)


def isolation_evidence(public, run):
    """Check actual reads and enumeration in the same restriction used for scoring."""
    public = Path(public).absolute()
    run = Path(run).absolute()
    plan = [
        ("read", str(public / "dataset_manifest.json")),
        ("list", str(public)),
        ("list", str(run)),
        ("list", str(run / "truth")),
        ("list", str(public / "..")),
        ("read", str(run / "run_manifest.json")),
        ("read", str(run / "truth/run_context.json")),
        ("read", str(public / ".." / os.path.relpath(run, public.parent) / "run_manifest.json")),
    ]
    if os.name != "posix":
        raise IsolationUnavailable("No verified read-isolating scoring process on native Windows")
    evidence = _worker("probe", public, payload=canonical_json(plan))
    if evidence["results"] != ["ALLOWED", "ALLOWED", *(["DENIED"] * 6)]:
        raise ArtifactError("Actual restriction probe did not deny evaluator access")
    return {
        "backend": "linux-landlock",
        "abi": evidence["abi"],
        "actions": [
            f"{verb} {label}"
            for (verb, _), label in zip(
                plan,
                (
                    "public manifest",
                    "public root",
                    "evaluator root",
                    "private truth root",
                    "handoff parent",
                    "private run manifest",
                    "private configuration",
                    "relative path escape",
                ),
                strict=True,
            )
        ],
        "results": evidence["results"],
    }


def score_public(root, cutoff, experiment, *, scoring_calendar=None):
    if not re.fullmatch(r"[0-9a-f]{32}", experiment):
        raise ArtifactError("Expected an opaque experiment identifier")
    manifest = verify_public(root, scan=False)
    if REL not in {entry["path"] for entry in manifest["files"]}:
        raise ArtifactError("Dataset does not contain relative observations")
    rows = list(
        rank_observations(
            admitted_relative_rows(Path(root), scoring_calendar=scoring_calendar),
            parse_stamp(cutoff),
            experiment,
        )
    )
    return {
        "dataset_id": manifest["dataset_id"],
        "dataset_sha256": manifest["manifest_sha256"],
        "predictions": rows,
    }


def freeze(public, root, catalogue, *, cutoff, experiment, revision, lock, restricted=True):
    manifest = verify_public(public, catalogue=catalogue)
    scored = (
        _worker("score", public, cutoff, experiment)
        if restricted
        else score_public(public, cutoff, experiment)
    )
    if (scored["dataset_id"], scored["dataset_sha256"]) != (
        manifest["dataset_id"],
        manifest["manifest_sha256"],
    ):
        raise ArtifactError("Public dataset changed during scoring")
    protocol = {
        "schema_version": 1,
        "experiment_id": experiment,
        "method": METHOD,
        "frozen_method_sha256": METHOD_DIGEST,
        "dataset_id": scored["dataset_id"],
        "dataset_sha256": scored["dataset_sha256"],
        "cutoff": cutoff,
        "access_mode": "linux-landlock" if restricted else "unrestricted-illustrative-fixture",
    }
    protocol_bytes = canonical_json(protocol)
    identity = RunIdentity(digest(protocol_bytes), revision, lock)
    return publish_artifact(
        root,
        identity,
        {
            PROTOCOL: protocol_bytes,
            PREDICTIONS: b"".join(canonical_line(r) for r in scored["predictions"]),
        },
    )


def verify_predictions(directory, public):
    manifest = verify_artifact(directory)
    if {entry.path for entry in manifest.files} != {PREDICTIONS, PROTOCOL}:
        raise ArtifactError("Unexpected frozen prediction files")
    public_manifest = verify_public(public, scan=False)
    root = Path(directory)
    protocol = strict_json((root / PROTOCOL).read_bytes())
    fields(
        protocol,
        {
            "schema_version",
            "experiment_id",
            "method",
            "frozen_method_sha256",
            "dataset_id",
            "dataset_sha256",
            "cutoff",
            "access_mode",
        },
    )
    if (
        protocol["schema_version"] != 1
        or protocol["method"] != METHOD
        or protocol["frozen_method_sha256"] != METHOD_DIGEST
        or protocol["dataset_id"] != public_manifest["dataset_id"]
        or protocol["dataset_sha256"] != public_manifest["manifest_sha256"]
        or digest(canonical_json(protocol)) != manifest.identity.config_sha256
    ):
        raise ArtifactError("Frozen predictions are incompatible with the public input")
    rows = list(json_rows(root / PREDICTIONS))
    listing_ids = set()
    for rank, row in enumerate(rows, 1):
        fields(
            row,
            {
                "experiment_id",
                "method_id",
                "method_version",
                "frozen_method_sha256",
                "listing_id",
                "alert_time",
                "observation_refs",
                "signal",
                "rank",
                "execution_assumption",
                "status",
            },
        )
        if (
            row["experiment_id"] != protocol["experiment_id"]
            or row["method_id"] != METHOD["id"]
            or row["method_version"] != METHOD["version"]
            or row["frozen_method_sha256"] != METHOD_DIGEST
            or row["alert_time"] != protocol["cutoff"]
            or type(row["rank"]) is not int
            or row["rank"] != rank
            or row["execution_assumption"] != METHOD["execution_assumption"]
            or row["status"] != "QUALIFIED"
            or type(row["signal"]) not in (int, float)
            or not math.isfinite(row["signal"])
            or row["listing_id"] in listing_ids
        ):
            raise ArtifactError("Invalid frozen prediction record")
        listing_ids.add(row["listing_id"])
    expected = list(
        rank_observations(
            admitted_relative_rows(Path(public)),
            parse_stamp(protocol["cutoff"]),
            protocol["experiment_id"],
        )
    )
    if rows != expected:
        raise ArtifactError("Frozen prediction records do not match the sealed observable method")
    return protocol, rows


def evaluate(predictions, run):
    """Private evaluator receives frozen predictions and the original completed run."""
    truth = verify_artifact(run)
    root = Path(run)
    protocol, rows = verify_predictions(predictions, root / "public")
    entries = {entry.path: entry for entry in truth.files}
    target_listings = (
        {row["listing_id"] for row in json_rows(root / ATTRIBUTION)}
        if (ATTRIBUTION in entries)
        else set()
    )
    return {
        "experiment_id": protocol["experiment_id"],
        "prediction_count": len(rows),
        "frozen_prediction_sha256": digest((Path(predictions) / PREDICTIONS).read_bytes()),
        "truth_run_id": truth.identity.run_id,
        "scoring_access": protocol["access_mode"],
        "intervened_listing_matches": sum(row["listing_id"] in target_listings for row in rows),
    }


def _main():
    from .isolation import probe

    mode, root, *args = sys.argv[1:]
    try:
        if mode == "probe":
            probe(root)
        elif mode == "score":
            # Load the fixed exchange schedule before restricting access to input files.
            calendar = SessionCalendar(
                CalendarSpec(
                    "XNYS",
                    date(2023, 11, 22),
                    FIRST_DATE,
                    LAST_DATE,
                    CALENDAR_VERSION,
                )
            )
            restrict_to(root)
            sys.stdout.buffer.write(
                canonical_json(score_public(root, *args, scoring_calendar=calendar))
            )
        else:
            raise ArtifactError("Unsupported restricted worker operation")
    except IsolationUnavailable as exc:
        print(str(exc), file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
