"""Forecast, consensus and guidance arithmetic on eligible information."""

import math
from dataclasses import dataclass
from datetime import datetime
from statistics import median, stdev

from ..calendar import eligible_for_consensus, public_by
from ..finance.model import BASIS, stamp, utc
from .contracts import FORECAST_BASIS, UNITS, Forecast, InformationError, finite, quarter

CONSENSUS_METHOD = "latest-analyst-median-v1"
METRICS = ("revenue", "net_income", "basic_eps")


@dataclass(frozen=True, slots=True)
class Signal:
    id: str
    sales: float
    net_margin: float
    public_at: datetime

    def __post_init__(self):
        finite(self.sales, positive=True)
        finite(self.net_margin)
        utc(self.public_at)


def analyst_panel(model, issuer):
    count = int(model.stream("panel", issuer, "size").integers(3, 9))
    return tuple(
        (
            f"analyst{i:02d}",
            float(model.stream("analyst-bias", issuer, f"analyst{i:02d}").normal(0, 0.01)),
        )
        for i in range(1, count + 1)
    )


def early_signal(model, rid, row, at):
    return Signal(
        rid, row["revenue"] * math.exp(model.public_growth), row["net_income"] / row["revenue"], at
    )


def late_signal(model, issuer, period, rid, basis, at):
    rev, margin = model.stream("public-signal", issuer, period.id).standard_normal(2)
    try:
        planned_sales = basis.planned_sales * math.exp(model.late_revenue_sd * float(rev))
    except OverflowError as exc:
        raise InformationError("Public sales signal outside finite presentation") from exc
    return Signal(
        rid,
        planned_sales,
        basis.gross_target
        - basis.operating_cost_ratio
        - 0.04
        + model.late_margin_sd * float(margin),
        at,
    )


def panel_forecasts(model, issuer, panel, target, stage, signal, at, shares, share_ref):
    if not public_by(signal.public_at, at):
        raise InformationError("Signal unavailable to analysts at issue time")
    rev_sd, margin_sd = {"early": (0.12, 0.04), "late": (0.06, 0.02)}[stage]
    for analyst, bias in panel:
        rev, margin = model.stream(
            f"forecast-{stage}", issuer, f"{target}:{analyst}"
        ).standard_normal(2)
        try:
            sales = signal.sales * math.exp(bias + rev_sd * float(rev))
        except OverflowError as exc:
            raise InformationError("Forecast revenue outside finite presentation") from exc
        earnings = sales * (signal.net_margin + bias + margin_sd * float(margin))
        yield Forecast(
            model.world,
            issuer,
            analyst,
            target,
            stage,
            at,
            at,
            sales,
            earnings,
            earnings / shares,
            shares,
            (signal.id, share_ref),
        )


def eligible_forecasts(records, issuer, target, cutoff, *, strict=False, basis=FORECAST_BASIS):
    quarter(target)
    utc(cutoff)
    by_analyst, seen = {}, {}
    qualifies = eligible_for_consensus if strict else public_by
    for row in records:
        if (row.issuer, row.target, row.basis, row.currency) != (issuer, target, basis, "USD"):
            continue
        if not qualifies(row.public_at, cutoff):
            continue
        if row.id in seen:
            if seen[row.id] != row:
                raise InformationError("Conflicting duplicate forecast vintage")
            continue
        seen[row.id] = row
        prior = by_analyst.get(row.analyst)
        if prior is None or (row.public_at, row.id) > (prior.public_at, prior.id):
            by_analyst[row.analyst] = row
    return tuple(row for _, row in sorted(by_analyst.items()) if not row.withdrawn)


def consensus(records, issuer, target, cutoff, metric, *, strict=False, basis=FORECAST_BASIS):
    if metric not in METRICS:
        raise InformationError("Unsupported consensus metric")
    rows = eligible_forecasts(records, issuer, target, cutoff, strict=strict, basis=basis)
    values = [getattr(row, metric) for row in rows]
    return {
        "target": target.isoformat(),
        "metric": metric,
        "median": median(values) if values else None,
        "dispersion": stdev(values) if len(values) >= 2 else None,
        "analyst_count": len(rows),
        "forecast_refs": [row.id for row in rows],
        "age_seconds": (cutoff - max(row.public_at for row in rows)).total_seconds()
        if rows
        else None,
        "cutoff": stamp(cutoff),
        "strictly_earlier": strict,
        "status": "AVAILABLE" if rows else "MISSING",
        "reason_code": "ELIGIBLE" if rows else "NO_ELIGIBLE_FORECASTS",
        "basis": basis,
        "currency": "USD",
        "unit": UNITS[metric],
        "aggregation": CONSENSUS_METHOD,
    }


def surprise(actual, frozen, metric):
    if metric not in ("revenue", "basic_eps") or frozen["metric"] != metric:
        raise InformationError("Incompatible surprise metric")
    finite(actual, positive=metric == "revenue")
    baseline = frozen["median"]
    floor = 0.01 if metric == "basic_eps" else 1.0
    if baseline is None:
        raw, relative, domain = None, None, "MISSING_CONSENSUS"
    else:
        raw = finite(actual - baseline)
        domain = "QUALIFIED" if abs(baseline) >= floor else "NEAR_ZERO_CONSENSUS"
        relative = finite(raw / abs(baseline)) if domain == "QUALIFIED" else None
    return {
        "metric": metric,
        "actual": actual,
        "consensus": baseline,
        "raw": raw,
        "relative": relative,
        "denominator_status": domain,
        "floor": floor,
        "loss_crossing": metric == "basic_eps" and baseline is not None and actual * baseline < 0,
        "analyst_count": frozen["analyst_count"],
        "dispersion": frozen["dispersion"],
        "currency": "USD",
        "unit": UNITS[metric],
        "basis": frozen["basis"],
    }


def prospective_guidance(model, issuer, target, actual, shares):
    rev, margin = model.stream("guidance", issuer, target.isoformat()).standard_normal(2)
    revenue = finite(actual["revenue"] * math.exp(0.025 + 0.06 * float(rev)), positive=True)
    eps = finite(
        revenue * (actual["net_income"] / actual["revenue"] + 0.05 * float(margin)) / shares
    )
    width = max(0.02, abs(eps) * 0.15)
    return {
        "target": target.isoformat(),
        "revenue": [revenue * 0.9, revenue, revenue * 1.1],
        "basic_eps": [eps - width, eps, eps + width],
        "assumed_shares": shares,
        "basis": FORECAST_BASIS,
        "accounting_basis": BASIS,
        "currency": "USD",
    }


def revision(prior, guidance, at, guidance_ref, vintage):
    if prior.basis != guidance["basis"] or prior.target.isoformat() != guidance["target"]:
        raise InformationError("Guidance and revised forecast target or basis differ")
    sales = (prior.revenue + guidance["revenue"][1]) / 2
    eps = (prior.basic_eps + guidance["basic_eps"][1]) / 2
    return Forecast(
        prior.world,
        prior.issuer,
        prior.analyst,
        prior.target,
        vintage,
        at,
        at,
        sales,
        eps * prior.assumed_shares,
        eps,
        prior.assumed_shares,
        (prior.id, guidance_ref),
        supersedes=prior.id,
    )
