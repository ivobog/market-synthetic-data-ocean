"""Read-only admission of sealed 04C histories for paired market treatments."""

import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from statistics import median

from .._contracts import strict_json
from ..artifacts import verify_artifact
from ..finance.model import time_from_record
from ..identity import RunIdentity
from ..information.artifacts import verify_information
from ..information.estimates import surprise
from .model import ResponseError


@dataclass(frozen=True, slots=True)
class EarningsPacket:
    event_id: str
    issuer: str
    target: str
    actual_at: datetime
    first_session: str
    executable_at: datetime
    report_ref: str
    eps_actual: float
    eps_consensus: float | None
    sales_relative: float | None
    guide_delta: float | None
    guide_consensus: float | None
    late_signal: str | None
    late_sales: float | None
    late_margin: float | None
    assumed_shares: int | None
    available_reason: str
    revision: tuple | None


@dataclass(frozen=True, slots=True)
class Scheduled:
    issuer: str
    target: str
    public_at: datetime
    planned_at: datetime


@dataclass(frozen=True, slots=True)
class AdmittedHistory:
    world: str
    cutoff: datetime
    identity: RunIdentity
    public_payloads: tuple
    issuers: tuple
    packets: tuple
    schedules: tuple
    _verified: object = field(repr=False, compare=False)

    def __post_init__(self):
        if self._verified is not _VERIFIED:
            raise ResponseError("Earnings history requires sealed public admission")


_VERIFIED = object()


def _read_table(path, expected_digest, selected=None):
    rows, checksum = {}, sha256()
    with path.open("rb") as stream:
        for line in stream:
            checksum.update(line)
            row = strict_json(line)
            if selected is None or row["record_id"] in selected:
                rows[row["record_id"]] = row
    if checksum.hexdigest() != expected_digest:
        raise ResponseError("Public information bytes changed during earnings admission")
    return rows


def _revision_delta(row, guide, forecasts):
    old = [forecasts[ref]["basic_eps"] for ref in row["previous_refs"]]
    new = [forecasts[ref]["basic_eps"] for ref in row["forecast_refs"]]
    midpoint = guide["basic_eps"][1]
    if any(
        not math.isclose(right, left + 0.5 * (midpoint - left), rel_tol=1e-10, abs_tol=1e-10)
        for left, right in zip(old, new, strict=True)
    ):
        raise ResponseError("Invalid matched-panel EPS revision")
    before, after = median(old), median(new)
    if (before, after) != (row["eps_median_before"], row["eps_median_after"]):
        raise ResponseError("Invalid matched-panel revision medians")
    return after - before


def _surprise(row, actual, consensus):
    if row is None:
        return None
    expected = surprise(actual, consensus, row["metric"])
    for key in (
        "actual",
        "consensus",
        "raw",
        "relative",
        "floor",
        "denominator_status",
        "loss_crossing",
        "analyst_count",
        "dispersion",
    ):
        value, wanted = row[key], expected[key]
        if type(wanted) in (int, float):
            equal = type(value) in (int, float) and math.isclose(
                value, wanted, rel_tol=1e-10, abs_tol=1e-10
            )
        else:
            equal = type(value) is type(wanted) and value == wanted
        if not equal:
            raise ResponseError(f"Incompatible released surprise {key}")
    return expected


def _packets(tables):
    signals = {
        (item["issuer_id"], item["target"]): item
        for item in tables["signal"].values()
        if item["stage"] == "late" and item["status"] == "AVAILABLE"
    }
    shares = defaultdict(list)
    for value in tables["shares"].values():
        shares[value["issuer_id"]].append(value)
    revisions = {}
    for value in tables["revision"].values():
        ref = value["guidance_ref"]
        if ref in revisions:
            raise ResponseError("Duplicate matched-panel revision")
        revisions[ref] = value
    for event in tables["release"].values():
        issuer, target = event["issuer_id"], event["target"]
        actual_at = time_from_record(event["actual_at"])
        eps_actual = tables["report"][event["report_ref"]]["basic_eps"]
        report = tables["report"][event["report_ref"]]
        facts = {
            (row["signal_kind"], row["metric"]): row
            for ref in event["surprise_refs"]
            for row in (tables["surprise"][ref],)
        }
        guide = tables["guidance"][event["guidance_refs"][0]] if event["guidance_refs"] else None
        current_eps = facts["ACTUAL", "basic_eps"]
        known_eps = tables["consensus"][current_eps["consensus_ref"]]
        eps = _surprise(current_eps, eps_actual, known_eps)
        sales = facts.get(("ACTUAL", "revenue"))
        sales = (
            _surprise(
                sales, report["income"]["revenue"], tables["consensus"][sales["consensus_ref"]]
            )
            if sales is not None
            else None
        )
        guide_eps = facts.get(("GUIDANCE", "basic_eps"))
        guide_eps = (
            _surprise(
                guide_eps, guide["basic_eps"][1], tables["consensus"][guide_eps["consensus_ref"]]
            )
            if guide_eps is not None
            else None
        )
        available = (
            ("EPS_CONSENSUS_UNAVAILABLE", eps["raw"]),
            ("RELATIVE_SALES_UNAVAILABLE", sales["relative"] if sales else None),
            ("FORWARD_GUIDANCE_UNAVAILABLE", guide_eps["raw"] if guide_eps else None),
        )
        reason = next((label for label, value in available if value is None), "QUALIFIED")
        signal = signals.get((issuer, target))
        if signal and time_from_record(signal["public_at"]) >= actual_at:
            signal = None
        known = [
            row
            for row in shares[issuer]
            if time_from_record(row["public_at"]) < actual_at
            and time_from_record(row["effective_at"]) < actual_at
            and type(row["amount"]) is int
            and row["amount"] > 0
            and row["unit"] == "thousand_shares"
        ]
        if len(known) > 1:
            raise ResponseError("Ambiguous fixed-share input")
        reprocess = revisions.get(guide["record_id"]) if guide else None
        revision = None
        if reprocess is not None and guide_eps is not None and guide_eps["consensus"] is not None:
            revision = (
                reprocess["record_id"],
                time_from_record(reprocess["public_at"]),
                _revision_delta(reprocess, guide, tables["forecast"]),
                guide_eps["consensus"],
            )
        yield EarningsPacket(
            event["record_id"],
            issuer,
            target,
            actual_at,
            event["first_affected_session"],
            time_from_record(event["executable_not_before"]),
            event["report_ref"],
            eps_actual,
            eps["consensus"],
            sales["relative"] if sales else None,
            guide_eps["raw"] if guide_eps else None,
            guide_eps["consensus"] if guide_eps else None,
            signal["record_id"] if signal else None,
            signal["revenue"] if signal else None,
            signal["net_margin"] if signal else None,
            known[0]["amount"] if known else None,
            reason,
            revision,
        )


def admit_history(run, *, expected_identity):
    """Verify the exact evaluator run and complete C01 handoff before extracting inputs."""
    if type(expected_identity) is not RunIdentity:
        raise ResponseError("Expected exact information artifact identity")
    root = Path(run)
    verify_artifact(root, expected_identity=expected_identity)
    public = root / "public"
    manifest = verify_information(public)
    tables = {
        key: {}
        for key in (
            "shares",
            "signal",
            "schedule",
            "release",
            "report",
            "consensus",
            "guidance",
            "surprise",
            "revision",
        )
    }
    for row in manifest["files"]:
        kind = Path(row["path"]).stem
        if kind in tables:
            tables[kind] = _read_table(public / row["path"], row["sha256"])
    if tables["revision"]:
        forecast_ids = {
            ref
            for row in tables["revision"].values()
            for refs in (row["previous_refs"], row["forecast_refs"])
            for ref in refs
        }
        forecast = next(row for row in manifest["files"] if Path(row["path"]).stem == "forecast")
        tables["forecast"] = _read_table(
            public / forecast["path"], forecast["sha256"], forecast_ids
        )
    worlds = {row["world_id"] for table in tables.values() for row in table.values()}
    if len(worlds) != 1 or not tables["shares"]:
        raise ResponseError("Expected one qualified public information world")
    issuers = {value["issuer_id"] for value in tables["shares"].values()}
    if any(row["issuer_id"] not in issuers for table in tables.values() for row in table.values()):
        raise ResponseError("Information history lacks fixed-share population admission")
    return AdmittedHistory(
        worlds.pop(),
        time_from_record(manifest["cutoff"]),
        expected_identity,
        tuple((row["path"], row["sha256"]) for row in manifest["files"]),
        tuple(sorted(issuers)),
        tuple(sorted(_packets(tables), key=lambda row: (row.actual_at, row.event_id))),
        tuple(
            Scheduled(
                row["issuer_id"],
                row["target"],
                time_from_record(row["public_at"]),
                time_from_record(row["planned_at"]),
            )
            for row in tables["schedule"].values()
        ),
        _VERIFIED,
    )
