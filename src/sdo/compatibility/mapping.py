"""Explicit native mappings for the frozen physical catalogue."""

from dataclasses import dataclass
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from ..technical.compatibility import EXCHANGE, SECTORS
from ..technical.indicators import FIELDS

ROLES = (
    "XLK",
    "XLF",
    "XLE",
    "XLV",
    "XLI",
    "XLY",
    "XLP",
    "XLC",
    "XLB",
    "XLU",
    "XLRE",
    "SPY",
    "QQQ",
    "IWM",
)
# Literal classification labels resolved by the frozen TVIE mapping. Generic fictional
# accounting remains generic even when the compatibility label selects Finance.
INDUSTRIES = {
    "XLK": "Information Technology Services",
    "XLF": "Financial Conglomerates",
    "XLE": "Integrated Oil",
    "XLV": "",
    "XLI": "Industrial Machinery",
    "XLY": "Motor Vehicles",
    "XLP": "Food: Major Diversified",
    "XLC": "Major Telecommunications",
    "XLB": "",
    "XLU": "Electric Utilities",
    "XLRE": "Real Estate Development",
}
ACTUAL = {
    "operating_margin_ttm": "operating_margin_ttm",
    "fcf_margin_ttm": "free_cash_flow_margin_ttm",
    "sales_growth_ttm_yoy": "revenue_growth_ttm_yoy",
    "revenue_ttm": "revenue_ttm",
    "net_debt": "net_debt",
    "ebitda_ttm": "ebitda_ttm",
    "provider_net_debt_ebitda": "net_debt_to_ebitda_ttm",
    "sales_0": "revenue_fy0",
    "ni_0": "net_income_fy0",
    "earnings_yield_ttm": "earnings_yield",
    "fcf_ttm": "fcf_ttm",
    "equity_value": "market_cap",
    "ebitda_growth_ttm": "ebitda_growth_ttm_yoy",
    "fcf_growth_ttm": "fcf_growth_ttm_yoy",
    "enterprise_value": "enterprise_value",
    "cash_dividends_ttm": "dividend_outflow_ttm",
    "dividend_yield": "dividend_yield",
    "ni_ttm": "net_income_ttm",
    "total_equity": "equity",
    "interest_coverage": "interest_coverage_ttm",
    "dividend_payout": "dividend_payout_ttm",
    "gross": "gross_profit_ttm",
    "cfo": "cfo_ttm",
    "capex": "capex_ttm",
    "cash": "cash",
}
EXPECTED = {
    "sales_f": "fy1_revenue",
    "ni_f": "fy1_net_income",
    "analyst_eps_f": "fy1_basic_eps",
    "ebitda_ntm": "ntm_ebitda",
    "forward_ev_ebitda": "forward_ev_ebitda",
    "forward_ev_sales": "forward_ev_sales",
}
DERIVED = {
    "annual": "revenue_fy0",
    "current": "revenue_quarter",
    "margin_0": "revenue_fy0+net_income_fy0",
    "assets": "latest_report.balance.assets",
    "shares_outstanding": "known_opening_shares",
    "earnings_date": "known_schedule",
    "sales_fq": "next_quarter_consensus.revenue",
    "ni_fq": "next_quarter_consensus.net_income",
}
IDENTITY = {"listing_symbol", "name", "listing_exchange", "sector_factset", "industry_factset"}
MONEY_FIELDS = set(
    (
        "revenue_ttm net_debt ebitda_ttm sales_0 ni_0 sales_f ni_f sales_fq ni_fq fcf_ttm "
        "equity_value enterprise_value ebitda_ntm cash_dividends_ttm ni_ttm total_equity "
        "gross assets cfo capex cash"
    ).split()
)
VALUATION = {
    "equity_value",
    "enterprise_value",
    "earnings_yield_ttm",
    "dividend_yield",
    "forward_ev_sales",
    "forward_ev_ebitda",
}
NEW_YORK = ZoneInfo("America/New_York")
BASIS_IDENTITY = "synthetic-listing-and-role-v1"


@dataclass(frozen=True, slots=True)
class Cell:
    value: object
    status: str
    reason: str | None
    unit: str
    basis: str | None
    clock: str | None
    refs: tuple
    target: object = None

    def record(self):
        return [
            self.value,
            self.status,
            self.reason,
            self.unit,
            self.basis,
            self.clock,
            self.refs,
            self.target,
        ]


def absent(reason, *, status="MISSING", unit="unspecified"):
    return Cell(None, status, reason, unit, None, None, ())


def value(raw, unit, basis, clock, refs=(), target=None):
    return Cell(raw, "AVAILABLE", None, unit, basis, clock, tuple(refs), target)


def observation(row):
    target = (
        row.get("valuation_session")
        or row.get("target_periods")
        or row.get("period_end_exclusive")
        or row.get("session_date")
        or row.get("target")
    )
    return Cell(
        row["value"],
        row["status"],
        row.get("reason_code", row.get("reason")),
        row["unit"],
        row.get("basis_id", row.get("basis")),
        row["available_at"],
        tuple(row["source_refs"]),
        target,
    )


def identification(entity):
    symbol = entity.symbol if entity.kind == "listing" else entity.entity_id.split(":")[1]
    role = entity.sector_id.split(":")[1] if entity.sector_id else None
    return {
        "listing_symbol": symbol,
        "name": (
            "Fictional " + symbol + " generic operating company"
            if entity.kind == "listing"
            else "Synthetic " + symbol + " role"
        ),
        "listing_exchange": EXCHANGE[entity.exchange_id.split(":")[1]],
        "sector_factset": SECTORS.get(role),
        "industry_factset": INDUSTRIES.get(role),
    }


def finance_cells(view, report, shares, forecast_rows, cutoff, close_clock):
    actual, expected = view["actual"], view["expected"]
    cells = {key: observation(actual[field]) for key, field in ACTUAL.items()}
    cells.update({key: observation(expected[field]) for key, field in EXPECTED.items()})
    for key, field in (("annual", "revenue_fy0"), ("current", "revenue_quarter")):
        row = actual[field]
        native = observation(row)
        end = row["period_end_exclusive"]
        cells[key] = (
            value(
                (date.fromisoformat(end) - timedelta(days=1)).isoformat(),
                "date",
                native.basis,
                native.clock,
                native.refs,
                end,
            )
            if native.value is not None
            else native
        )
    revenue, earnings = observation(actual["revenue_fy0"]), observation(actual["net_income_fy0"])
    cells["margin_0"] = revenue
    if revenue.value is not None and earnings.value is not None:
        cells["margin_0"] = (
            value(
                earnings.value / revenue.value,
                "fraction",
                revenue.basis,
                revenue.clock,
                revenue.refs,
                revenue.target,
            )
            if revenue.value > 0
            else absent("DENOMINATOR_DOMAIN", status="WITHHELD")
        )
    terminal = view["distress_ref"]
    if terminal:
        for key in ("assets", "shares_outstanding", "earnings_date", "sales_fq", "ni_fq"):
            cells[key] = observation(actual["cash"])
        return cells
    cells["shares_outstanding"] = absent("MISSING_KNOWN_OUTSTANDING_SHARES")
    if shares.available_at <= cutoff and shares.effective_at <= close_clock:
        from ..finance.model import stamp

        cells["shares_outstanding"] = value(
            shares.amount,
            "thousand_shares",
            "known-outstanding-shares",
            stamp(shares.available_at),
            (shares.source_ref,),
        )
    cells["assets"] = absent("MISSING_CONSECUTIVE_QUARTERS")
    if report:
        cash = observation(actual["cash"])
        cells["assets"] = value(
            report.public_values["balance"]["assets"],
            "USD_thousands",
            cash.basis,
            cash.clock,
            cash.refs,
            cash.target,
        )
    planned = view["upcoming"]
    cells["earnings_date"] = absent("NO_KNOWN_UPCOMING_SCHEDULE")
    if planned:
        from ..finance.model import time_from_record

        planned_date = time_from_record(planned["planned_at"]).astimezone(NEW_YORK).date()
        cells["earnings_date"] = value(
            planned_date.isoformat(),
            "date",
            "public-schedule",
            planned["public_at"],
            (planned["schedule_ref"],),
            planned["target"],
        )
    periods = view["current_consensus"]
    rev, ni = periods.get("revenue"), periods.get("net_income")
    next_target = actual["revenue_quarter"]["period_end_exclusive"]
    reason = "NO_QUALIFIED_NEXT_QUARTER_PAIR"
    if planned and planned["target"] != next_target:
        reason = "FORECAST_TARGET_NOT_IMMEDIATE_NEXT_QUARTER"
    cells["sales_fq"] = cells["ni_fq"] = absent(reason)
    if (
        planned
        and next_target == planned["target"]
        and rev
        and ni
        and rev["target"] == ni["target"] == next_target
        and rev["basis"] == ni["basis"]
        and rev["forecast_refs"] == ni["forecast_refs"]
        and rev["median"] is not None
        and ni["median"] is not None
    ):
        clock = max(forecast_rows[ref] for ref in rev["forecast_refs"])
        for key, row in (("sales_fq", rev), ("ni_fq", ni)):
            cells[key] = value(
                row["median"], row["unit"], row["basis"], clock, row["forecast_refs"], next_target
            )
    return cells


def field_rule(entry):
    key = entry["canonical_binding"]
    stage = entry["proposed_stage"]
    if stage == "COMPANION":
        return key.removeprefix("currency."), "usd_if_parent", "ISO-4217", "parent basis"
    if stage == "WITHHELD":
        return None, "blank", None, None
    if key in IDENTITY:
        return key, "text", "text", BASIS_IDENTITY
    source = ACTUAL.get(key, EXPECTED.get(key, DERIVED.get(key, key)))
    basis = (
        "treated native close plus qualified financial/forecast sources"
        if key in VALUATION
        else "frozen native technical method and price basis"
        if key in FIELDS
        else "causal financial or information release basis"
    )
    if key in MONEY_FIELDS:
        return source, "multiply_1000", "USD", basis
    if key == "shares_outstanding":
        return source, "multiply_1000", "shares", basis
    if entry["adapter_kind"] == "rate":
        return source, "multiply_100", "percentage points", basis
    if entry["adapter_kind"] == "text":
        return source, "text", "date", basis
    if key in FIELDS:
        return source, "numeric_identity", FIELDS[key].unit, basis
    return source, "numeric_identity", "USD/share" if key == "analyst_eps_f" else "multiple", basis
