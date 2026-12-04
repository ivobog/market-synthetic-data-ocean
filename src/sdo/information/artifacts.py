"""Deny-by-default published information datasets, separate from evaluator history."""

import os
import re
import shutil
from collections import Counter
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from tempfile import mkdtemp

from .._contracts import canonical_json, fields, integer, strict_json
from ..artifacts import (
    ArtifactError,
    FileRecord,
    StreamPublication,
    _check_link,
    _check_paths,
    _directory,
    _verify_files,
)
from ..finance.model import BASIS, company, identifier, stamp, time_from_record
from ..identity import new_invocation_id
from ..public_data import json_rows, safe_text, seal_manifest
from .contracts import METHOD, finite, quarter
from .observations import as_of

CONTRACT = "sdo-published-information-v1"
MANIFEST = "dataset_manifest.json"
ENVELOPE = set("kind record_id issuer_id world_id public_at method".split())
SCHEMAS = {
    "shares": "effective_at amount unit",
    "schedule": "target planned_at vintage supersedes",
    "distress": "occurred_at status",
    "signal": "target stage revenue net_margin status reason source_refs",
    "forecast": (
        "analyst_id target vintage issued_at revenue net_income basic_eps assumed_shares "
        "source_refs supersedes withdrawn basis currency accounting_basis units"
    ),
    "consensus": (
        "target metric median dispersion analyst_count forecast_refs age_seconds cutoff "
        "strictly_earlier status reason_code basis currency unit aggregation"
    ),
    "report": (
        "target period_end_exclusive report_type vintage issued_at currency scale basis "
        "supersedes income cash_flow balance shares basic_eps dividends"
    ),
    "guidance": (
        "target revenue basic_eps assumed_shares basis accounting_basis currency report_ref"
    ),
    "revision": (
        "target classification guidance_ref basis previous_refs forecast_refs analyst_ids "
        "eps_median_before eps_median_after revenue_median_before revenue_median_after"
    ),
    "release": (
        "phase first_affected_session executable_not_before calendar_version target event_type "
        "report_ref schedule_ref planned_at actual_at observed_at guidance_refs consensus_refs "
        "surprise_refs basis status"
    ),
    "surprise": (
        "metric actual consensus raw relative denominator_status floor loss_crossing "
        "analyst_count dispersion currency unit basis release_ref target signal_kind "
        "actual_ref consensus_ref"
    ),
    "actual_observation": (
        "field target value status reason_code currency unit basis_id period_start "
        "period_end_exclusive fiscal_year valuation_session listing_id source_refs "
        "available_at evaluation_at exact_ratio"
    ),
    "expected_observation": (
        "field target value unit currency basis accounting_basis status reason "
        "source_refs vintage target_periods available_at evaluation_at"
    ),
    "observation_context": (
        "evaluation_at upcoming latest_release_ref latest_guidance_ref "
        "latest_revision_ref distress_ref quote"
    ),
    "projection": (
        "target_kind start end_exclusive vintage quarters values weighted_shares "
        "source_refs available_at"
    ),
}
PATHS = {f"native/information/{key}.jsonl": key for key in SCHEMAS}
REPORT_COMPONENTS = {
    "income": (
        "revenue cogs gross_profit cash_operating_expenses ebitda depreciation ebit "
        "interest pretax_income income_tax net_income"
    ),
    "cash_flow": "cfo cfi cff capex fcf",
    "balance": (
        "cash receivables inventory net_ppe payables debt contributed retained treasury "
        "assets liabilities equity"
    ),
    "shares": "opening outstanding share_days period_days weighted_average",
}


def public_information_path(path):
    return path in PATHS


def _numeric_mapping(row, schema):
    fields(row, set(schema.split()))
    if any(type(v) not in (int, float) for v in row.values()):
        raise ArtifactError("Expected native accounting and forecast numbers")


def _text_values(value):
    if type(value) is str:
        safe_text(value)
    elif type(value) is dict:
        for key, item in value.items():
            safe_text(key)
            _text_values(item)
    elif type(value) is list:
        for item in value:
            _text_values(item)


def validate_public_record(kind, row):
    fields(row, ENVELOPE | set(SCHEMAS[kind].split()))
    if row["kind"] != kind or row["method"] != METHOD:
        raise ArtifactError("Incompatible information record")
    company(row["world_id"], row["issuer_id"])
    identifier(row["record_id"], "public information identity")
    when = time_from_record(row["public_at"])
    _text_values(row)
    mappings = set(REPORT_COMPONENTS) | {"units", "values", "upcoming", "quote"}
    arrays = {
        "source_refs",
        "forecast_refs",
        "previous_refs",
        "analyst_ids",
        "guidance_refs",
        "consensus_refs",
        "surprise_refs",
        "target_periods",
        "weighted_shares",
        "quarters",
        "exact_ratio",
    }
    if kind == "guidance":
        arrays |= {"revenue", "basic_eps"}
    for key, item in row.items():
        if (type(item) is dict and key not in mappings) or (
            type(item) is list and key not in arrays
        ):
            raise ArtifactError("Unexpected structured field in published information")
    if kind == "report":
        for name, schema in REPORT_COMPONENTS.items():
            _numeric_mapping(row[name], schema)
        period = quarter(date.fromisoformat(row["target"]))
        issued = time_from_record(row["issued_at"])
        if (
            row["period_end_exclusive"] != period.end.isoformat()
            or not datetime.combine(period.end, time.min, UTC) <= issued <= when
            or (row["currency"], row["scale"], row["basis"]) != ("USD", 1000, BASIS)
        ):
            raise ArtifactError("Incompatible or prematurely public report")
    elif kind == "forecast":
        if row["units"] != {
            "revenue": "USD_thousands",
            "net_income": "USD_thousands",
            "basic_eps": "USD_per_share",
        }:
            raise ArtifactError("Incompatible forecast units")
        if time_from_record(row["issued_at"]) > when:
            raise ArtifactError("Forecast was published before issue")
        for key in ("revenue", "net_income", "basic_eps"):
            if row["withdrawn"]:
                if row[key] is not None:
                    raise ArtifactError("Withdrawal with forecast value")
            else:
                finite(row[key], positive=key == "revenue")
    elif kind == "distress":
        if time_from_record(row["occurred_at"]) + timedelta(days=35) != when:
            raise ArtifactError("Incorrect synthetic distress notice clock")
    elif kind == "schedule":
        if time_from_record(row["planned_at"]) <= when:
            raise ArtifactError("Nonprospective schedule vintage")
    elif kind == "guidance":
        for name in ("revenue", "basic_eps"):
            values = row[name]
            if type(values) is not list or len(values) != 3:
                raise ArtifactError("Expected guidance interval")
            a, b, c = (finite(v, positive=name == "revenue") for v in values)
            if not a <= b <= c:
                raise ArtifactError("Unordered guidance interval")
    elif kind == "projection":
        _numeric_mapping(row["values"], "revenue net_income ebitda basic_eps")
        if type(row["quarters"]) is not list or len(row["quarters"]) != 4:
            raise ArtifactError("Expected explicitly identified four-quarter projection")
        for item in row["quarters"]:
            fields(
                item,
                set(
                    (
                        "target end_exclusive period_days share_days revenue net_income "
                        "ebitda basic_eps report_ref share_ref"
                    ).split()
                ),
            )
    elif kind == "observation_context":
        if row["upcoming"] is not None:
            fields(row["upcoming"], {"planned_at", "target", "schedule_ref", "public_at"})
        if row["quote"] is not None:
            fields(
                row["quote"],
                {
                    "source_ref",
                    "valuation_session",
                    "closed_at",
                    "available_at",
                    "predates_latest_release",
                },
            )
    elif kind.endswith("_observation"):
        if row["available_at"] is not None and time_from_record(row["available_at"]) > when:
            raise ArtifactError("Observation references future availability")
        if (row["value"] is not None) != (row["status"] == "AVAILABLE"):
            raise ArtifactError("Observation value and availability disagree")
        if row["value"] is not None:
            finite(row["value"])
    for key, item in row.items():
        if key.endswith(("_ref", "_refs")) or key == "supersedes":
            refs = item if type(item) is list else [item]
            for ref in refs:
                if ref is not None:
                    identifier(ref, "public source reference")


def publish_information(root, identity, engine, cutoff, *, quotes=None, include_observations=True):
    """Write a qualified public sidecar and a separate evaluator-only receipt."""
    engine._view_clock(cutoff)
    quotes = quotes or {}
    dataset = new_invocation_id()
    counts = Counter()
    with StreamPublication(root, identity) as output:

        def append(kind, payload):
            path = f"native/information/{kind}.jsonl"
            output.append("public/" + path, payload + b"\n")
            counts[path] += 1

        for payload in engine.tape.at(cutoff):
            row = strict_json(payload)
            validate_public_record(row["kind"], row)
            append(row["kind"], payload)
        if include_observations:
            for issuer in sorted(engine.issuers):
                snapshot = as_of(engine, issuer, cutoff, quote=quotes.get(issuer))
                common = {
                    "issuer_id": issuer,
                    "world_id": engine.model.world,
                    "method": METHOD,
                    "public_at": stamp(cutoff),
                }
                for scope in ("actual", "expected"):
                    kind = scope + "_observation"
                    for field, row in sorted(snapshot[scope].items()):
                        values = {key: row[key] for key in SCHEMAS[kind].split()}
                        append(
                            kind,
                            canonical_json(
                                common
                                | values
                                | {
                                    "kind": kind,
                                    "record_id": f"{kind}:{issuer}:{field}",
                                }
                            ),
                        )
                for block in snapshot["projection_blocks"]:
                    values = {key: block[key] for key in SCHEMAS["projection"].split()}
                    append(
                        "projection",
                        canonical_json(
                            common
                            | values
                            | {
                                "kind": "projection",
                                "record_id": block["vintage"],
                            }
                        ),
                    )
                values = {key: snapshot[key] for key in SCHEMAS["observation_context"].split()}
                append(
                    "observation_context",
                    canonical_json(
                        common
                        | values
                        | {
                            "kind": "observation_context",
                            "record_id": f"observation-context:{issuer}",
                        }
                    ),
                )
        listed = []
        for path, count in sorted(counts.items()):
            key = "public/" + path
            output.finish(key)
            entry = output.entries[key].as_dict() | {"path": path, "records": count}
            listed.append(entry)
        output.write(
            "public/" + MANIFEST,
            seal_manifest(
                {
                    "schema_version": 1,
                    "contract_id": CONTRACT,
                    "fictional": True,
                    "dataset_id": dataset,
                    "cutoff": stamp(cutoff),
                    "files": listed,
                }
            ),
        )
        output.write(
            "truth/information_lineage.json",
            canonical_json(
                {
                    "dataset_id": dataset,
                    "seed": engine.model.seed,
                    "economic_history": [state.shares.issuer for state in engine.issuers.values()],
                    "latent_belief": [
                        row for row in sorted(engine._latent) if time_from_record(row[2]) <= cutoff
                    ],
                }
            ),
        )
        return output.publish()


def verify_information(public):
    """Verify seal, records, allowed paths and cross-record source-clock admission."""
    root = _directory(public)
    manifest = root / MANIFEST
    _check_link(manifest)
    payload = manifest.read_bytes()
    row = fields(
        strict_json(payload),
        {
            "schema_version",
            "contract_id",
            "fictional",
            "dataset_id",
            "cutoff",
            "files",
            "manifest_sha256",
        },
    )
    bare = {key: value for key, value in row.items() if key != "manifest_sha256"}
    if (
        payload != seal_manifest(bare)
        or row["contract_id"] != CONTRACT
        or row["fictional"] is not True
    ):
        raise ArtifactError("Invalid information manifest seal or contract")
    integer(row["schema_version"], "information schema", 1, 1)
    if not re.fullmatch(r"[0-9a-f]{12}4[0-9a-f]{3}[89ab][0-9a-f]{15}", row["dataset_id"]):
        raise ArtifactError("Information dataset ID must be opaque")
    cutoff = time_from_record(row["cutoff"])
    names, file_entries = [], []
    for entry in row["files"]:
        fields(entry, {"path", "size", "sha256", "records"})
        if not public_information_path(entry["path"]):
            raise ArtifactError("Unlisted information artifact path")
        names.append(entry["path"])
        file_entries.append(FileRecord(entry["path"], entry["size"], entry["sha256"]))
    _check_paths(names)
    if not names or names != sorted(names):
        raise ArtifactError("Expected sorted published information paths")
    _verify_files(root, file_entries, ignored=MANIFEST)
    ids, relationships = {}, []
    for entry in row["files"]:
        kind = PATHS[entry["path"]]
        count = 0
        for item in json_rows(root / entry["path"]):
            validate_public_record(kind, item)
            when = time_from_record(item["public_at"])
            rid = item["record_id"]
            if when > cutoff or rid in ids:
                raise ArtifactError("Future or duplicate public information record")
            ids[rid] = (when, item["issuer_id"], item["world_id"])
            if kind in ("forecast", "consensus"):
                limit = time_from_record(
                    item["issued_at"] if kind == "forecast" else item["cutoff"]
                )
                refs = item["source_refs"] if kind == "forecast" else item["forecast_refs"]
                strict = kind == "consensus" and item["strictly_earlier"]
                relationships.extend((ref, rid, limit, strict) for ref in refs)
            count += 1
        if count != integer(entry["records"], "information records", 0):
            raise ArtifactError("Information record count differs")
    for ref, origin, upper, strict in relationships:
        if (
            ref not in ids
            or ids[ref][1:] != ids[origin][1:]
            or ids[ref][0] > upper
            or (strict and ids[ref][0] == upper)
        ):
            raise ArtifactError("Inadmissible public forecast source clock")
    return row


def handoff_information(run, destination):
    source = Path(run) / "public"
    admitted = verify_information(source)
    parent = _directory(destination)
    target = parent / admitted["dataset_id"]
    if os.path.lexists(target):
        raise ArtifactError("Information handoff already exists")
    stage = Path(mkdtemp(prefix=".information-handoff-", dir=parent))
    for name in [MANIFEST, *(entry["path"] for entry in admitted["files"])]:
        output = stage / name
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / name, output)
    verify_information(stage)
    if os.path.lexists(target):
        raise ArtifactError("Information handoff already exists")
    stage.rename(target)
    return target
