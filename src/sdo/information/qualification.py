"""Independent checks over published information records and forecast observations."""

import math
from collections import Counter, defaultdict
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from ..finance.model import stamp, time_from_record
from .contracts import FORECAST_BASIS, InformationError


def _need(condition, reason):
    if not condition:
        raise InformationError("Independent information audit: " + reason)


def _equal(actual, expected, reason):
    if expected is None or type(expected) in (str, bool, int):
        _need(type(actual) is type(expected) and actual == expected, reason)
    else:
        _need(
            type(actual) in (int, float)
            and math.isfinite(actual)
            and math.isclose(actual, expected, rel_tol=1e-11, abs_tol=1e-12),
            reason,
        )


def _middle(values):
    buf = sorted(values)
    count = len(buf)
    if not count:
        return None
    i = count // 2
    return buf[i] if count % 2 else (buf[i] + buf[i - 1]) / 2


def _panel(vintages, upper, strict=True):
    latest = {}
    for row in sorted(vintages, key=lambda r: (r["public_at"], r["record_id"])):
        clock = time_from_record(row["public_at"])
        if clock < upper or (not strict and clock == upper):
            latest[row["analyst_id"]] = row
    return [latest[key] for key in sorted(latest) if not latest[key]["withdrawn"]]


def audit_tape(rows, calendar):
    """Draw the expected values independently from published rows and calendar sessions."""
    rows = tuple(rows)
    ids = {row["record_id"]: row for row in rows}
    _need(len(ids) == len(rows), "duplicate public identities")
    clocks = {rid: time_from_record(row["public_at"]) for rid, row in ids.items()}
    grouped = defaultdict(list)
    for row in rows:
        if row["kind"] == "forecast":
            grouped[row["issuer_id"], row["target"], row["basis"], row["currency"]].append(row)
    counts = Counter()
    for row in rows:
        kind, rid, issuer = row["kind"], row["record_id"], row["issuer_id"]
        now = clocks[rid]
        counts[kind] += 1

        def source(ref, expected_kind=None, before=None, strict=False):
            data = ids.get(ref)
            _need(
                data is not None
                and data["world_id"] == row["world_id"]
                and data["issuer_id"] == issuer,
                "missing or foreign source",
            )
            if expected_kind:
                _need(data["kind"] == expected_kind, "incorrect source type")
            k = before or now
            _need(clocks[ref] < k or (not strict and clocks[ref] == k), "future source clock")
            return data

        if kind == "forecast":
            issued = time_from_record(row["issued_at"])
            _need(issued <= now, "publication before forecast issue")
            for ref in row["source_refs"]:
                source(ref, before=issued)
            if not row["withdrawn"]:
                _equal(row["basic_eps"], row["net_income"] / row["assumed_shares"], "forecast EPS")
                _need(row["revenue"] > 0, "forecast revenue domain")
        elif kind == "signal":
            for ref in row["source_refs"]:
                source(ref, "report" if row["stage"] == "early" else "shares")
            if row["stage"] == "early" and row["source_refs"]:
                previous = ids[row["source_refs"][0]]
                _need(previous["target"] < row["target"], "future information in early signal")
        elif kind == "consensus":
            cutoff = time_from_record(row["cutoff"])
            scope = (issuer, row["target"], row["basis"], row["currency"])
            panel = _panel(grouped[scope], cutoff, row["strictly_earlier"])
            _need(row["forecast_refs"] == [v["record_id"] for v in panel], "frozen forecast panel")
            _equal(row["analyst_count"], len(panel), "panel coverage")
            estimates = [x[row["metric"]] for x in panel]
            _equal(row["median"], _middle(estimates), "consensus median")
            dispersion = None
            if len(estimates) >= 2:
                center = math.fsum(estimates) / len(estimates)
                dispersion = math.sqrt(
                    math.fsum((x - center) ** 2 for x in estimates) / (len(estimates) - 1)
                )
            _equal(row["dispersion"], dispersion, "sample dispersion")
            age = (
                (cutoff - max(clocks[x["record_id"]] for x in panel)).total_seconds()
                if panel
                else None
            )
            _equal(row["age_seconds"], age, "forecast age")
        elif kind == "release":
            actual = time_from_record(row["actual_at"])
            _need(actual == now and time_from_record(row["observed_at"]) == now, "release clocks")
            local = actual.astimezone(ZoneInfo("America/New_York")).date()
            today = calendar.on(local)
            if actual < today.open_utc:
                phase, affected = "before_open", today
            else:
                _need(actual > today.close_utc, "unsupported release at regular trading time")
                phase, affected = "after_close", calendar.at(today.index + 1)
            _need(
                row["phase"] == phase
                and row["first_affected_session"] == affected.date.isoformat()
                and row["executable_not_before"] == stamp(affected.open_utc),
                "affected session",
            )
            report = source(row["report_ref"], "report")
            _need(
                report["target"] == row["target"]
                and report["public_at"] == row["actual_at"]
                and date.fromisoformat(report["period_end_exclusive"]) <= actual.date(),
                "period/report linkage",
            )
            schedule = source(row["schedule_ref"], "schedule")
            _need(
                schedule["target"] == row["target"] and schedule["planned_at"] == row["planned_at"],
                "wrong announced schedule",
            )
            for ref in row["consensus_refs"]:
                agreement = source(ref, "consensus")
                _need(
                    agreement["strictly_earlier"] and agreement["cutoff"] == stamp(now),
                    "nonfrozen announcement consensus",
                )
        elif kind == "surprise":
            release = source(row["release_ref"], "release")
            agreement = source(row["consensus_ref"], "consensus")
            _need(
                agreement["target"] == row["target"]
                and agreement["metric"] == row["metric"]
                and agreement["basis"] == row["basis"] == FORECAST_BASIS
                and agreement["unit"] == row["unit"]
                and agreement["cutoff"] == stamp(now)
                and agreement["strictly_earlier"]
                and release["public_at"] == stamp(now),
                "surprise forecast target, basis or freeze",
            )
            reference = source(
                row["actual_ref"], "report" if row["signal_kind"] == "ACTUAL" else "guidance"
            )
            actual = (
                (
                    reference["income"]["revenue"]
                    if row["metric"] == "revenue"
                    else reference["basic_eps"]
                )
                if reference["kind"] == "report"
                else reference[row["metric"]][1]
            )
            _equal(row["actual"], actual, "realized or guidance value")
            expected = agreement["median"]
            diff = actual - expected if expected is not None else None
            floor = 0.01 if row["metric"] == "basic_eps" else 1
            _equal(row["raw"], diff, "raw surprise")
            _equal(
                row["relative"],
                diff / abs(expected) if expected is not None and abs(expected) >= floor else None,
                "relative surprise",
            )
            _equal(
                row["loss_crossing"],
                row["metric"] == "basic_eps" and expected is not None and expected * actual < 0,
                "loss crossing",
            )
        elif kind == "guidance":
            actual = source(row["report_ref"], "report")
            _need(actual["period_end_exclusive"] == row["target"], "guidance target")
            for field in ("revenue", "basic_eps"):
                low, mid, high = row[field]
                _need(low <= mid <= high, "guidance interval")
            _need(row["revenue"][0] > 0, "positive guidance sales")
        elif kind == "revision":
            guide = source(row["guidance_ref"], "guidance", strict=True)
            report = source(guide["report_ref"], "report", strict=True)
            actual = time_from_record(report["public_at"])
            today = calendar.on(actual.astimezone(ZoneInfo("America/New_York")).date())
            first_index = today.index + int(actual > today.close_utc)
            _need(
                now == calendar.at(first_index + 1).close_utc + timedelta(minutes=30),
                "revision timing",
            )
            before, after = [], []
            for old, new in zip(row["previous_refs"], row["forecast_refs"], strict=True):
                p, q = source(old, "forecast", strict=True), source(new, "forecast")
                _need(
                    q["analyst_id"] == p["analyst_id"]
                    and q["target"] == guide["target"] == p["target"]
                    and q["supersedes"] == p["record_id"],
                    "matched revision panel",
                )
                for field in ("basic_eps", "revenue"):
                    _equal(
                        q[field], p[field] + 0.5 * (guide[field][1] - p[field]), "revision update"
                    )
                before.append(p)
                after.append(q)
            _need(
                row["analyst_ids"] == [p["analyst_id"] for p in before]
                and row["classification"] == "GUIDANCE_REPROCESSING",
                "revision classification",
            )
            for name, label in (("basic_eps", "eps"), ("revenue", "revenue")):
                for time, panel in (("before", before), ("after", after)):
                    _equal(
                        row[f"{label}_median_{time}"],
                        _middle(x[name] for x in panel),
                        "matched-panel revision",
                    )
    return dict(counts)


def audit_expected(blocks, observations, published, cutoff):
    """Check actual calendar target support, ratio source identity and weighting separately."""
    reports = sorted(
        [
            r
            for r in published
            if r["kind"] == "report" and time_from_record(r["public_at"]) <= cutoff
        ],
        key=lambda r: r["target"],
    )
    groups = defaultdict(list)
    for report in reports:
        groups[report["target"][:4]].append(report)
    complete = [group for group in groups.values() if len(group) == 4]
    for block in blocks:
        quarter_rows, label = block["quarters"], block["target_kind"]
        anchors = complete[-1] if label == "FY1" else reports[-4:]
        earliest = anchors[-1]["period_end_exclusive"]
        _need(
            len(quarter_rows) == 4 and quarter_rows[0]["target"] == earliest,
            "incompatible FY1 or NTM target date",
        )
        for a, b in zip(quarter_rows, quarter_rows[1:]):
            _need(a["end_exclusive"] == b["target"], "nonconsecutive forecast support")
        _need(
            [q["report_ref"] for q in quarter_rows] == [r["record_id"] for r in anchors],
            "incorrect preceding accounting sources",
        )
        for metric in ("revenue", "net_income", "ebitda"):
            value = math.fsum(q[metric] for q in quarter_rows)
            _equal(observations[f"{label.lower()}_{metric}"]["value"], value, "forecast flow")
        calendar_days = sum(
            (date.fromisoformat(q["end_exclusive"]) - date.fromisoformat(q["target"])).days
            for q in quarter_rows
        )
        weighted = sum(q["share_days"] for q in quarter_rows) / calendar_days
        expected_eps = math.fsum(q["net_income"] for q in quarter_rows) / weighted
        _equal(
            observations[f"{label.lower()}_basic_eps"]["value"], expected_eps, "forecast annual EPS"
        )
        if label == "FY1":
            margin = sum(q["net_income"] for q in quarter_rows) / sum(
                q["revenue"] for q in quarter_rows
            )
            prior = sum(x["income"]["net_income"] for x in anchors) / (
                sum(x["income"]["revenue"] for x in anchors)
            )
            _equal(observations["fy1_expected_margin"]["value"], margin, "expected margin")
            _equal(
                observations["fy1_expected_margin_change"]["value"],
                margin - prior,
                "expected margin change",
            )
        clock = time_from_record(block["available_at"])
        minimum = max(time_from_record(r["public_at"]) for r in anchors)
        _need(minimum <= clock <= cutoff, "unavailable projected source clock")
    return len(blocks)
