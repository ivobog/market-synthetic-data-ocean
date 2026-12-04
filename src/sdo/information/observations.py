"""As-of joins and jointly qualified calendar FY1 and rolling NTM projections."""

import math
from collections import defaultdict
from fractions import Fraction

from ..finance.model import BASIS, stamp
from ..finance.observations import compile_financial
from .contracts import FORECAST_BASIS, METHOD, UNITS, finite, quarter
from .estimates import consensus

PROJECTED = ("revenue", "net_income", "ebitda", "basic_eps")


def _blocks(reports):
    years = defaultdict(list)
    for item in reports:
        years[item.start.year].append(item)
    complete = [group for group in years.values() if len(group) == 4]
    latest = tuple(reports[-4:])
    consecutive = len(latest) == 4 and all(
        quarter(a.start).end == b.start for a, b in zip(latest, latest[1:])
    )
    return tuple(complete[-1]) if complete else (), latest if consecutive else ()


def project(model, issuer, anchors, target_start, label, shares):
    """Generate four joint partial forecasts from one causally available anchor block."""
    if not anchors or any(x.public_values["income"]["revenue"] <= 0 for x in anchors):
        return None
    target = quarter(target_start)
    rows = []
    for item in anchors:
        income = item.public_values["income"]
        rev, ni, ebitda = model.stream(
            "projections", issuer, f"{label}:{target.id}:{item.disclosure.source_ref}"
        ).standard_normal(3)
        sales = finite(income["revenue"] * math.exp(0.025 + 0.05 * float(rev)), positive=True)
        earnings = finite(sales * (income["net_income"] / income["revenue"] + 0.04 * float(ni)))
        operating = finite(sales * (income["ebitda"] / income["revenue"] + 0.035 * float(ebitda)))
        rows.append(
            {
                "target": target.id,
                "end_exclusive": target.end.isoformat(),
                "period_days": target.days,
                "share_days": target.days * shares.amount,
                "revenue": sales,
                "net_income": earnings,
                "ebitda": operating,
                "basic_eps": earnings / shares.amount,
                "report_ref": item.disclosure.source_ref,
                "share_ref": shares.source_ref,
            }
        )
        target = quarter(target.end)
    sums = {k: finite(math.fsum(item[k] for item in rows)) for k in PROJECTED[:3]}
    days, share_days = (sum(row[field] for row in rows) for field in ("period_days", "share_days"))
    weighted = Fraction(share_days, days)
    sums["basic_eps"] = finite(sums["net_income"] / float(weighted))
    return {
        "target_kind": label,
        "start": rows[0]["target"],
        "end_exclusive": rows[-1]["end_exclusive"],
        "vintage": f"projection:{issuer}:{label}:{rows[0]['target']}:{anchors[-1].start}",
        "quarters": rows,
        "values": sums,
        "weighted_shares": [weighted.numerator, weighted.denominator],
        "available_at": max(shares.available_at, *(r.disclosure.available_at for r in anchors)),
        "source_refs": tuple(r.disclosure.source_ref for r in anchors) + (shares.source_ref,),
    }


def expected(engine, issuer, cutoff, *, enterprise_value=None):
    reports = engine.report_history(issuer, cutoff)
    state = engine.issuers[issuer]
    distress = state.distress is not None and state.distress.available_at <= cutoff
    share = state.shares if state.shares.available_at <= cutoff else None
    fy0, trailing = _blocks(reports)
    blocks = {}
    if share and not distress:
        if fy0:
            blocks["FY1"] = project(
                engine.model, issuer, fy0, quarter(fy0[-1].start).end, "FY1", share
            )
        if trailing:
            blocks["NTM"] = project(
                engine.model, issuer, trailing, quarter(trailing[-1].start).end, "NTM", share
            )
    rows = {}

    def emit(field, value, unit, target, block=None, *, reason=None, more=(), clock=None):
        finite(value) if value is not None else None
        sources = list(block["source_refs"]) if block else []
        clock = (
            max(clock, block["available_at"])
            if clock and block
            else (clock or (block["available_at"] if block else None))
        )
        if distress and reason != "UNSUPPORTED":
            value, reason = None, "TERMINAL_DISTRESS"
            sources.append(state.distress.source_ref)
            clock = (
                max(clock, state.distress.available_at) if clock else state.distress.available_at
            )
        rows[field] = {
            "field": field,
            "target": target,
            "value": value,
            "unit": unit,
            "currency": "USD",
            "basis": FORECAST_BASIS,
            "accounting_basis": BASIS,
            "method": METHOD,
            "status": "AVAILABLE"
            if value is not None
            else (
                "WITHHELD"
                if reason in ("TERMINAL_DISTRESS", "UNSUPPORTED", "DENOMINATOR_DOMAIN")
                else "MISSING"
            ),
            "reason": "QUALIFIED" if value is not None else (reason or "MISSING_QUALIFIED_INPUT"),
            "source_refs": list(dict.fromkeys([*sources, *more])),
            "vintage": block["vintage"] if block else None,
            "target_periods": [r["target"] for r in block["quarters"]] if block else [],
            "available_at": stamp(clock) if clock else None,
            "evaluation_at": stamp(cutoff),
        }

    for label in ("FY1", "NTM"):
        block = blocks.get(label)
        for metric in PROJECTED:
            emit(
                f"{label.lower()}_{metric}",
                block["values"][metric] if block else None,
                UNITS[metric],
                label,
                block,
            )
    annual = blocks.get("FY1")
    margin = annual["values"]["net_income"] / annual["values"]["revenue"] if annual else None
    emit("fy1_expected_margin", margin, "fraction", "FY1", annual)
    actual = None
    if fy0:
        actual = {
            k: sum(r.public_values["income"][k] for r in fy0)
            for k in ("net_income", "revenue", "ebitda")
        }
        if actual["revenue"] <= 0:
            actual = None
    emit(
        "fy1_expected_margin_change",
        margin - actual["net_income"] / actual["revenue"]
        if margin is not None and actual
        else None,
        "fraction",
        "FY1",
        annual,
    )
    for field in ("revenue", "net_income", "ebitda"):
        value = annual["values"][field] if annual else None
        prev = actual[field] if actual else None
        change = value - prev if value is not None and prev is not None else None
        emit(f"fy1_{field}_change", change, "USD_thousands", "FY1", annual)
        emit(
            f"fy1_{field}_growth",
            change / prev if change is not None and prev > 0 and value >= 0 else None,
            "fraction",
            "FY1",
            annual,
            reason="DENOMINATOR_DOMAIN" if change is not None else None,
        )
    ntm = blocks.get("NTM")
    for ratio, metric in (("forward_ev_sales", "revenue"), ("forward_ev_ebitda", "ebitda")):
        ev = enterprise_value["value"] if enterprise_value is not None else None
        if ntm and ev is not None:
            denominator = ntm["values"][metric]
            multiple = ev / denominator if ev > 0 and denominator > 0 else None
            from ..finance.model import time_from_record

            emit(
                ratio,
                multiple,
                "multiple",
                "NTM",
                ntm,
                reason="DENOMINATOR_DOMAIN",
                more=enterprise_value["source_refs"],
                clock=time_from_record(enterprise_value["available_at"]),
            )
        else:
            emit(ratio, None, "multiple", "NTM", ntm)
    for field in (
        "forecast_fcf",
        "forecast_ebit",
        "diluted_eps",
        "sue",
        "analyst_rating",
        "target_price",
        "roic",
        "sloan",
        "short_term_debt",
        "buyback_ratio",
    ):
        emit(field, None, "unspecified", "UNSUPPORTED", reason="UNSUPPORTED")
    return rows, tuple(
        block | {"available_at": stamp(block["available_at"])} for block in blocks.values() if block
    )


def as_of(engine, issuer, cutoff, *, quote=None):
    """Join independently clocked actual, forecast and market inputs without a price response."""
    reports = engine.report_history(issuer, cutoff)
    state = engine.issuers[issuer]
    notices = state.distress if state.distress and state.distress.available_at <= cutoff else None
    shares = (state.shares,) if state.shares.available_at <= cutoff else ()
    actual = compile_financial(
        engine.model.world,
        issuer,
        cutoff,
        (r.disclosure for r in reports),
        quote=quote,
        shares=shares,
        distress=notices,
    )
    ref_map = {
        r.disclosure.statement[key]: r.disclosure.source_ref
        for r in reports
        for key in ("closing_sha256", "transaction_sha256")
    }
    for row in actual.values():
        row["source_refs"] = list(
            dict.fromkeys(ref_map.get(ref, ref) for ref in row["source_refs"])
        )
    forward, projected = expected(
        engine, issuer, cutoff, enterprise_value=actual["enterprise_value"]
    )
    published = engine.public_rows(cutoff, issuer)
    upcoming = engine.calendar_schedule(issuer, cutoff) if not notices else None
    forecasts = {}
    if upcoming:
        forecasts = {
            k: consensus(state.forecasts[upcoming[1]], issuer, upcoming[1], cutoff, k)
            for k in ("revenue", "basic_eps", "net_income")
        }
    release = max(
        (row for row in published if row["kind"] == "release"),
        key=lambda r: (r["public_at"], r["record_id"]),
        default=None,
    )
    guidance = max(
        (row for row in published if row["kind"] == "guidance"),
        key=lambda r: (r["public_at"], r["record_id"]),
        default=None,
    )
    update = max(
        (row for row in published if row["kind"] == "revision"),
        key=lambda r: (r["public_at"], r["record_id"]),
        default=None,
    )
    from ..finance.model import time_from_record

    selected_quote = quote is not None and quote.available_at <= cutoff
    return {
        "issuer_id": issuer,
        "evaluation_at": stamp(cutoff),
        "actual": actual,
        "expected": forward,
        "projection_blocks": projected,
        "upcoming": (
            {
                "planned_at": stamp(upcoming[0]),
                "target": upcoming[1].isoformat(),
                "schedule_ref": upcoming[2],
                "public_at": stamp(upcoming[3]),
            }
            if upcoming
            else None
        ),
        "latest_release_ref": release["record_id"] if release else None,
        "latest_guidance_ref": guidance["record_id"] if guidance and not notices else None,
        "latest_revision_ref": update["record_id"] if update and not notices else None,
        "current_consensus": forecasts,
        "distress_ref": notices.source_ref if notices else None,
        "quote": (
            {
                "source_ref": quote.source_ref,
                "valuation_session": quote.session.date.isoformat(),
                "closed_at": stamp(quote.session.close_utc),
                "available_at": stamp(quote.available_at),
                "predates_latest_release": (
                    quote.session.close_utc < time_from_record(release["actual_at"])
                    if release
                    else None
                ),
            }
            if selected_quote
            else None
        ),
    }


def observation_clocks(session):
    """Keep the approved independent stock/benchmark clocks available to integration."""
    from ..technical.portfolios import FUND_DELAY, STOCK_DELAY

    return session.close_utc + STOCK_DELAY, session.close_utc + FUND_DELAY
