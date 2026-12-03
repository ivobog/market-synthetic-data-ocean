"""Independent qualification of company plans, settled histories and actual observations."""

import math
from collections import defaultdict
from datetime import date, timedelta
from decimal import ROUND_HALF_EVEN, Decimal
from fractions import Fraction

from .history import MODEL_TABLE, QUARTER_TABLE
from .ledger import FINANCING, JOURNAL, OPENING
from .model import LedgerError, stamp, time_from_record
from .oracle import audit_company

_REFERENCE = dict(
    cash=20000,
    receivables=10000,
    inventory=8000,
    net_ppe=40000,
    payables=-8000,
    debt=-20000,
    retained=-10000,
    treasury=0,
)


def _require(valid, field):
    if not valid:
        raise LedgerError("Company qualification: " + field)


def _rounded(value, ratio=1):
    raw = Decimal(str(value)) * Decimal(str(ratio))
    return int(raw.to_integral_value(rounding=ROUND_HALF_EVEN))


def audit_history(records, company_input):
    """Recompute plans from retained innovations and independently validate real postings."""
    grouped = defaultdict(lambda: defaultdict(list))
    traits = None
    accounting = []
    for table, row in records:
        if table == MODEL_TABLE:
            _require(traits is None, "duplicate economic traits")
            traits = row["traits"]
            _require(
                (row["issuer_id"], row["sector_id"])
                == (company_input.issuer, company_input.sector),
                "issuer population lineage",
            )
        else:
            grouped[row["period"]][table].append(row)
            if table != QUARTER_TABLE:
                accounting.append((table, row))
    _require(traits is not None and bool(grouped), "missing company evidence")
    ledger = audit_company(accounting)
    scale = Decimal(traits["scale_bp"]) / 10000
    opening = {name: _rounded(amount, scale) for name, amount in _REFERENCE.items()}
    opening["contributed"] = -sum(opening.values())
    revenue, u, margin = _rounded(30000, scale), 0.0, traits["margin"]
    initial = next(row for table, row in accounting if table == OPENING)
    _require(opening == initial["signed_balances"], "initial scaled balance and equity residual")
    _require(
        initial["outstanding_shares"] == _rounded(10000, scale)
        and initial["prior_quarterly_sales"] == revenue,
        "opening scale quantities",
    )
    terminal, previous_end = False, None
    counts = dict(closed=0, distressed=0, censored=0)
    for period, group in sorted(grouped.items()):
        rows = group[QUARTER_TABLE]
        _require(len(rows) == 1, "missing or duplicate quarter evidence")
        row = rows[0]
        _require(previous_end is None or previous_end == period, "nonconsecutive history")
        previous_end = row["period_end_exclusive"]
        status = row["status"]
        _require(status in ("CLOSED", "DISTRESSED", "CENSORED"), "unknown fiscal status")
        counts[status.lower()] += 1
        if terminal:
            _require(
                status == "CENSORED"
                and not group[JOURNAL]
                and not group[OPENING]
                and row["plan"] is None
                and row["innovations"] is None,
                "distress continuation",
            )
            continue
        _require(len(group[OPENING]) == 1 and status != "CENSORED", "missing current opening")
        balances = group[OPENING][0]["signed_balances"]
        shock, plan = row["innovations"], row["plan"]
        increment = shock["revenue"] + u * 55 / 100
        drift = sum((traits["growth"], shock["macro"], shock["sector"], increment))
        _require(
            math.isclose(plan["planned_revenue"], revenue * math.exp(drift), rel_tol=1e-12),
            "planned revenue recurrence",
        )
        _require(
            math.isclose(
                plan["realized_revenue"],
                revenue * math.exp(drift) * math.exp(shock["late"]),
                rel_tol=1e-12,
            ),
            "late demand recurrence",
        )
        sales = _rounded(plan["realized_revenue"])
        new_margin = max(0.05, min(margin + shock["margin"], 0.85))
        opex = max(0, min(traits["opex"] + shock["opex"], 0.80))
        capex = max(0, min(traits["capex"] + shock["capex"], 0.20))
        ar, inv, ap = [
            traits[name] + shock[name] for name in ("receivables", "inventory", "payables")
        ]
        cogs = _rounded(sales, Decimal(1) - Decimal(str(new_margin)))
        buying = max(0, cogs + _rounded(cogs, inv) - balances["inventory"])
        actual = {
            "sale": sales,
            "purchase": buying,
            "cost_of_sales": cogs,
            "collection": max(0, balances["receivables"] + sales - _rounded(sales, ar)),
            "depreciation": _rounded(balances["net_ppe"], Decimal("0.025")),
            "supplier_payment": max(0, buying - _rounded(buying, ap) - balances["payables"]),
            "operating_payment": _rounded(sales, opex),
            "interest_payment": _rounded(-balances["debt"], Decimal("0.0125")),
            "capex": _rounded(sales, capex),
        }
        for field, kind in (
            ("sales", "sale"),
            ("purchases", "purchase"),
            ("cogs", "cost_of_sales"),
            ("collections", "collection"),
            ("supplier", "supplier_payment"),
            ("cash_opex", "operating_payment"),
            ("interest", "interest_payment"),
            ("depreciation", "depreciation"),
            ("capex", "capex"),
        ):
            _require(type(plan[field]) is int and plan[field] == actual[kind], "planned " + field)
        state = plan["state"]
        _require(
            state["revenue"] == sales
            and math.isclose(state["revenue_state"], increment, abs_tol=1e-15)
            and state["gross_margin"] == new_margin,
            "economic continuation state",
        )
        days = dict(
            sale=7,
            purchase=14,
            cost_of_sales=14,
            collection=21,
            depreciation=22,
            supplier_payment=28,
            operating_payment=28,
            interest_payment=28,
            capex=28,
        )
        seen = set()
        for entry in group[JOURNAL]:
            kind = entry["kind"]
            if kind in actual:
                _require(kind not in seen and entry["amount_int"] == actual[kind], "posted " + kind)
                seen.add(kind)
                when = time_from_record(entry["occurred_at"])
                _require(
                    when.date() == date.fromisoformat(period) + timedelta(days=days[kind])
                    and when.hour == when.minute == when.second == when.microsecond == 0,
                    "posting schedule for " + kind,
                )
            else:
                _require(
                    kind in ("draw", "tax_payment") or kind.startswith("close:"),
                    "unsupported ordinary company posting",
                )
        _require(set(tuple(actual)[:5]) <= seen, "missing operating journal prefix")
        cash_receipts = [value for value in group[FINANCING] if value["type"] == "PAYMENT"]
        operating, *rest = cash_receipts
        _require(
            list(op["kind"] for op in operating["obligations"]) == list(actual)[5:],
            "cash obligation order",
        )
        _require(
            all(op["amount_int"] == actual[op["kind"]] for op in operating["obligations"]),
            "cash obligation planning",
        )
        for receipt in cash_receipts:
            now = time_from_record(receipt["occurred_at"])
            known = [item for item in company_input.disclosures if item.available_at <= now]
            basis = receipt["facility"]
            if known:
                last = known[-1]
                _require(
                    (basis["annual_revenue"], basis["source_ref"], basis["known_at"])
                    == (last.revenue, last.source_ref, stamp(last.available_at)),
                    "financing source or cutoff",
                )
            else:
                _require(
                    basis["basis"] == "opening_annualized_prior_sales"
                    and basis["annual_revenue"] == 4 * initial["prior_quarterly_sales"],
                    "unpublished annual revenue used for financing",
                )
        terminal = cash_receipts[-1]["status"] == "UNFUNDED"
        _require(terminal == (status == "DISTRESSED"), "terminal distress classification")
        _require(
            row["distress_at"] == (cash_receipts[-1]["occurred_at"] if terminal else None),
            "terminal distress clock",
        )
        _require(
            len(rest) <= 1 and (not rest or rest[0]["obligations"][0]["kind"] == "tax_payment"),
            "closure tax receipt",
        )
        revenue, u, margin = sales, increment, new_margin
    _require(
        ledger["completed"] == counts["closed"] and ledger["distressed"] == counts["distressed"],
        "accounting versus economic status",
    )
    return ledger | counts


def audit_observations(result, disclosures, cutoff, *, quote=None, shares=(), distress=None):
    """Checker for period, mask, denominator, scale and presentation of derived financial values."""
    selected = sorted(
        (r for r in disclosures if r.available_at <= cutoff), key=lambda r: r.period.start
    )
    _require(len({r.period for r in selected}) == len(selected), "ambiguous qualified period")
    terminal = distress is not None and distress.available_at <= cutoff

    def group(size, end):
        if end is None or end < size:
            return []
        rows = selected[end - size : end]
        return (
            rows
            if all(rows[i - 1].period.end == r.period.start for i, r in enumerate(rows) if i)
            else []
        )

    latest = len(selected)
    ttm = group(4, latest)
    previous = group(4, latest - 4) if group(8, latest) else []
    annual = next(
        (
            rows
            for i in range(latest, 0, -1)
            if (rows := group(4, i)) and rows[-1].period.end.month == 1
        ),
        [],
    )
    quarter = group(1, latest)

    expected = {}

    def add(name, value, unit, *reports, extra=()):
        if terminal:
            value = None
        expected[name] = (value, unit)
        found = result.get(name)
        _require(found is not None, name + " missing field")
        _require(found["unit"] == unit and found["currency"] == "USD", name + " units")
        _require(found["evaluation_at"] == stamp(cutoff), name + " evaluation clock")
        _require((found["value"] is None) == (value is None), name + " availability mask")
        if value is not None:
            dates = [r.available_at for source in reports for r in source] + list(extra)
            _require(
                found["status"] == "AVAILABLE" and found["available_at"] == stamp(max(dates)),
                name + " availability lineage",
            )
            if isinstance(value, Fraction):
                _require(
                    found["exact_ratio"] == [value.numerator, value.denominator]
                    and math.isclose(found["value"], float(value), rel_tol=1e-12),
                    name + " exact ratio",
                )
            else:
                _require(
                    type(found["value"]) is int and found["value"] == value, name + " actual value"
                )
        elif terminal:
            _require(found["reason_code"] == "TERMINAL_DISTRESS", name + " terminal mask")

    def totals(reports):
        if not reports:
            return {}
        result = defaultdict(int)
        for report in reports:
            row = report.statement
            for name, value in row["income"].items():
                result[name] += value
            for name in ("cfo", "capex", "fcf"):
                result[name] += row["cash_flow"][name]
            result["dividends"] += report.dividends
            result["period_days"] += report.period.days
            result["share_days"] += row["shares"]["share_days"]
        result["dividend_outflow"] = -result["dividends"]
        result["weighted_shares"] = Fraction(result["share_days"], result["period_days"])
        result["basic_eps"] = result["net_income"] / result["weighted_shares"]
        return result

    current, earlier = totals(ttm), totals(previous)
    stock = quarter[0].statement["balance"] if quarter else {}
    net_debt = stock["debt"] - stock["cash"] if stock else None
    for name in ("cash", "debt", "equity", "receivables", "inventory", "payables", "net_ppe"):
        add(name, stock.get(name), "USD_thousands", quarter)
    add("net_debt", net_debt, "USD_thousands", quarter)
    count = quarter[0].statement["shares"]["outstanding"] if quarter else None
    add("outstanding_shares", count, "thousand_shares", quarter)
    monetary = (
        "revenue",
        "gross_profit",
        "cash_operating_expenses",
        "ebitda",
        "depreciation",
        "ebit",
        "interest",
        "income_tax",
        "net_income",
        "cfo",
        "capex",
        "fcf",
        "dividends",
        "dividend_outflow",
    )
    for label, items in (("quarter", quarter), ("ttm", ttm), ("fy0", annual)):
        calc = totals(items)
        for name in monetary:
            add(f"{name}_{label}", calc.get(name), "USD_thousands", items)
        for name, unit in (
            ("basic_eps", "USD_per_share"),
            ("weighted_shares", "thousand_shares"),
            ("share_days", "thousand_share_days"),
            ("period_days", "days"),
        ):
            add(f"{name}_{label}", calc.get(name), unit, items)
        if items and not terminal:
            row = result[f"revenue_{label}"]
            _require(
                row["period_start"] == items[0].period.start.isoformat()
                and row["period_end_exclusive"] == items[-1].period.end.isoformat(),
                label + " aggregation boundaries",
            )
            if label == "fy0":
                _require(row["fiscal_year"] == items[0].period.start.year, "FY0 year")

    def ratio(num, den):
        return num / Fraction(den) if num is not None and den is not None and den > 0 else None

    for label, key in (
        ("gross", "gross_profit"),
        ("ebitda", "ebitda"),
        ("operating", "ebit"),
        ("net", "net_income"),
        ("free_cash_flow", "fcf"),
    ):
        add(f"{label}_margin_ttm", ratio(current.get(key), current.get("revenue")), "fraction", ttm)
    add(
        "interest_coverage_ttm",
        ratio(current.get("ebitda"), current.get("interest")),
        "multiple",
        ttm,
    )
    add("net_debt_to_ebitda_ttm", ratio(net_debt, current.get("ebitda")), "multiple", ttm, quarter)
    add(
        "dividend_payout_ttm",
        ratio(current.get("dividends"), current.get("net_income")),
        "fraction",
        ttm,
    )
    for name in ("revenue", "ebitda", "basic_eps", "fcf"):
        delta = current[name] - earlier[name] if current and earlier else None
        normalized = ratio(delta, earlier.get(name)) if current.get(name, -1) >= 0 else None
        add(
            f"{name}_change_ttm_yoy",
            delta,
            "USD_per_share" if name == "basic_eps" else "USD_thousands",
            ttm,
            previous,
        )
        add(f"{name}_growth_ttm_yoy", normalized, "fraction", ttm, previous)

    live = (
        []
        if quote is None or quote.available_at > cutoff
        else [
            row
            for row in shares
            if row.available_at <= cutoff and row.effective_at <= quote.session.close_utc
        ]
    )
    cap = ev = None
    clocks = ()
    if live:
        latest_share = max(live, key=lambda r: (r.effective_at, r.available_at))
        cap = Fraction(quote.price) * latest_share.amount
        ev = cap + net_debt if net_debt is not None else None
        clocks = (latest_share.available_at, quote.available_at)
    add("market_cap", cap, "USD_thousands", extra=clocks)
    add("enterprise_value", ev, "USD_thousands", quarter, extra=clocks)
    add("earnings_yield", ratio(current.get("net_income"), cap), "fraction", ttm, extra=clocks)
    add("dividend_yield", ratio(current.get("dividends"), cap), "fraction", ttm, extra=clocks)
    add(
        "ev_to_ebitda",
        ratio(ev, current.get("ebitda")) if ev and ev > 0 else None,
        "multiple",
        ttm,
        quarter,
        extra=clocks,
    )
    _require(
        all(
            result[key]["status"] == "WITHHELD" and result[key]["value"] is None
            for key in result.keys() - expected.keys()
        ),
        "unsupported field populated",
    )
    return len(expected)
