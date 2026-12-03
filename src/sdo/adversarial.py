"""Post-generation transformations in a separately sealed challenge dataset."""

import csv
import io
from collections import Counter
from datetime import timedelta
from pathlib import Path
from types import MappingProxyType

from ._contracts import canonical_json, digest, fields, integer
from .artifacts import ArtifactError, StreamPublication, verify_artifact
from .core import _Public, verify_run
from .identity import RunIdentity
from .market.records import utc_text
from .public_data import ADVERSARIAL_CONTRACT, OBS, json_rows, verify_public
from .technical.inputs import parse_stamp

EVIDENCE = "qualification/adversarial.json"
MUTATIONS = MappingProxyType(
    {
        "missing-column": ("REJECTED", "Compatibility header mismatch"),
        "header-order": ("REJECTED", "Compatibility header mismatch"),
        "duplicate": ("REJECTED", "Duplicate public record"),
        "identity-conflict": ("REJECTED", "Conflicting entity identity"),
        "currency": ("REJECTED", "Invalid public currency"),
        "price-basis": ("REJECTED", "Invalid public price basis"),
        "missing-session": ("REJECTED", "expected session"),
        "stale": ("REJECTED", "Stale observation"),
        "forming": ("REJECTED", "Forming-session observation"),
        "premature": ("REJECTED", "Premature source availability"),
        "denominator": ("REJECTED", "Invalid numerical denominator"),
        "lookback": ("REJECTED", "Insufficient lookback"),
        "lookback-withheld": ("UNAVAILABLE", "INSUFFICIENT_CONTIGUOUS_BARS"),
        "rounding": ("AVAILABLE", "Admissible finite rounded value"),
    }
)


def _request(value):
    row = fields(value, {"version", "mechanism", "table", "record"}, {"digits"})
    integer(row["version"], "mutation version", 1, 1)
    integer(row["record"], "zero-based data record", 0)
    if type(row["mechanism"]) is not str or row["mechanism"] not in MUTATIONS:
        raise ArtifactError("Unknown mutation mechanism")
    if row["mechanism"] == "rounding":
        integer(row.get("digits"), "rounding decimals", 0, 8)
    elif "digits" in row:
        raise ArtifactError("Precision belongs only to the rounding challenge")
    if row["mechanism"] in {"missing-column", "header-order"}:
        if not isinstance(row["table"], str) or not row["table"].endswith(".csv"):
            raise ArtifactError("Header mutations require a compatibility table")
    elif row["mechanism"] == "missing-session":
        if row["table"] != "native/sessions.jsonl":
            raise ArtifactError("Missing-session mutations require the session table")
    elif row["mechanism"] == "identity-conflict":
        if row["table"] != "native/universe.jsonl":
            raise ArtifactError("Identity mutations require the universe table")
    elif row["mechanism"] != "duplicate" and row["table"] != OBS:
        raise ArtifactError("This mutation requires the technical observation table")
    return row


def _edit_row(row, spec):
    mechanism = spec["mechanism"]
    if mechanism == "duplicate":
        return row, row
    if mechanism == "missing-session":
        return ()
    if mechanism == "identity-conflict":
        if row.get("kind") != "listing":
            raise ArtifactError("The identity challenge requires a listing")
        return (row | {"exchange_mic": "XNAS" if row["exchange_mic"] != "XNAS" else "XNYS"},)
    if row["status"] != "AVAILABLE":
        raise ArtifactError("The selected challenge must start with an available observation")
    match mechanism:
        case "currency":
            return (row | {"currency": "EUR"},)
        case "price-basis":
            return (row | {"basis_id": "total_return_v1"},)
        case "stale":
            time = utc_text(parse_stamp(row["available_at"]) - timedelta(days=2))
            return (row | {"observed_at": time, "available_at": time},)
        case "forming":
            time = utc_text(parse_stamp(row["available_at"]) - timedelta(minutes=30))
            return (row | {"observed_at": time, "available_at": time},)
        case "premature":
            time = utc_text(parse_stamp(row["available_at"]) - timedelta(minutes=1))
            return (row | {"available_at": time},)
        case "denominator":
            if row["field_id"] not in {"open", "high", "low", "close"}:
                raise ArtifactError("The denominator challenge requires an observed price")
            return (row | {"value": 0.0},)
        case "lookback" | "lookback-withheld":
            if row["minimum_support"] <= 1:
                raise ArtifactError("The lookback challenge needs a rolling field")
            changed = row | {"valid_support": row["minimum_support"] - 1}
            if mechanism == "lookback-withheld":
                changed |= {
                    "status": "MISSING",
                    "available_at": None,
                    "value": None,
                    "reason_code": "INSUFFICIENT_CONTIGUOUS_BARS",
                }
            return (changed,)
        case "rounding":
            return (row | {"value": round(row["value"], spec["digits"])},)
    raise ArtifactError("Unknown mutation")


def _edit_csv(path, spec):
    with path.open("r", encoding="utf-8", newline="") as stream:
        rows = list(csv.reader(stream, strict=True))
    column = spec["record"]
    if column >= len(rows[0]):
        raise ArtifactError("CSV mutation column is outside the header")
    if spec["mechanism"] == "missing-column":
        for row in rows:
            del row[column]
    else:
        if column + 1 >= len(rows[0]):
            raise ArtifactError("Header-order challenge needs an adjacent column")
        rows[0][column], rows[0][column + 1] = rows[0][column + 1], rows[0][column]
    output = io.StringIO(newline="")
    csv.writer(output, lineterminator="\r\n").writerows(rows)
    return output.getvalue().encode("utf-8"), len(rows) - 1


def create_adversarial(source, destination, catalogue, spec):
    """Create a separate sealed artifact and measure its real admission response."""
    spec = _request(spec)
    private, clean = verify_run(source, catalogue)
    original = Path(source) / "public"
    if spec["table"] not in {entry["path"] for entry in clean["files"]}:
        raise ArtifactError("Mutation table is absent from this source dataset")
    identity_config = {
        "mutation": spec,
        "source_dataset_id": clean["dataset_id"],
        "source_dataset_sha256": clean["manifest_sha256"],
    }
    identity = RunIdentity(
        digest(canonical_json(identity_config)),
        private.identity.generator_revision,
        private.identity.dependency_lock_sha256,
    )
    target_observation = None
    with StreamPublication(destination, identity) as pub:
        public = _Public(pub)
        for entry in clean["files"]:
            name = entry["path"]
            path = original / name
            if name != spec["table"]:
                with path.open("rb") as stream:
                    while chunk := stream.read(1024 * 1024):
                        pub.append("public/" + name, chunk)
                if "public/" + name not in pub.opened:
                    pub.append("public/" + name, b"")
                public.counts[name] = entry["records"]
                public.statuses[name] = Counter(entry["statuses"])
            elif name.endswith(".csv"):
                public.csv(name, *_edit_csv(path, spec))
            else:
                found = False
                for index, row in enumerate(json_rows(path)):
                    if index == spec["record"]:
                        changed = _edit_row(row, spec)
                        found = True
                        target_observation = changed[0] if changed else None
                    else:
                        changed = (row,)
                    for item in changed:
                        public.record(name, item)
                if not found:
                    raise ArtifactError("Mutation record is absent from target table")
        public.seal(
            clean["session_range"]["start"],
            clean["session_range"]["end"],
            contract=ADVERSARIAL_CONTRACT,
        )
        expected, expected_reason = MUTATIONS[spec["mechanism"]]
        try:
            verify_public(pub.stage / "public", catalogue=catalogue, adversarial=True)
        except ArtifactError as exc:
            actual, actual_reason = "REJECTED", str(exc)
        else:
            if target_observation is not None and target_observation.get("status") == "MISSING":
                actual, actual_reason = "UNAVAILABLE", target_observation["reason_code"]
            else:
                actual, actual_reason = "AVAILABLE", "Admissible finite rounded value"
        if verify_artifact(source) != private:
            raise ArtifactError("Source clean artifact changed during adversarial transformation")
        evidence = identity_config | {
            "expected_response": expected,
            "expected_reason": expected_reason,
            "actual_response": actual,
            "actual_reason": actual_reason,
            "status": "PASS" if expected == actual and expected_reason in actual_reason else "FAIL",
        }
        pub.write(EVIDENCE, canonical_json(evidence))
        return pub.publish(), evidence
