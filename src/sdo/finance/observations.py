"""Actual-only financial observations from explicitly qualified fictional sources."""

import math
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from fractions import Fraction

from .._contracts import canonical_json, digest, hex_digest, strict_json
from ..calendar import Session
from ..identity import Entity
from ..market.spec import PRICE_BASIS
from ..technical.portfolios import ShareCount
from .model import (
    BASIS,
    MONEY_LIMIT,
    SHARE_LIMIT,
    VERSION,
    FiscalQuarter,
    LedgerError,
    bounded,
    company,
    identifier,
    stamp,
    units,
    utc,
)

METHOD = "sdo-actual-finance-v1"
INCOME = (
    "revenue",
    "gross_profit",
    "cash_operating_expenses",
    "ebitda",
    "depreciation",
    "ebit",
    "interest",
    "income_tax",
    "net_income",
)
CASH_FLOW = ("cfo", "capex", "fcf")
FLOWS = (*INCOME, *CASH_FLOW, "dividends")
STOCKS = ("cash", "debt", "equity", "receivables", "inventory", "payables", "net_ppe")
GROWTH = ("revenue", "ebitda", "basic_eps", "fcf")
MARGINS = dict(
    gross="gross_profit", ebitda="ebitda", operating="ebit", net="net_income", free_cash_flow="fcf"
)
WITHHELD = (
    "diluted_eps_growth",
    "short_term_debt",
    "roic",
    "sloan_ratio",
    "buyback_yield",
    "buyback_ratio",
    "forecast_financial_ratios",
    "analyst_rating",
)


@dataclass(frozen=True, slots=True)
class DisclosedQuarter:
    """An explicit availability fixture bound to the complete source journal."""

    payload: bytes
    available_at: datetime
    source_ref: str
    dividends: int

    def __post_init__(self):
        row = self.statement
        company(row["world_id"], row["issuer_id"])
        identifier(self.source_ref, "report source")
        units(row["currency"], row["scale"])
        if (
            row["status"] != "CLOSED"
            or row["liquidity"] != "SETTLED"
            or (row["basis"], row["method"]) != (BASIS, VERSION)
        ):
            raise LedgerError("Expected a compatible completed fiscal statement")
        quarter = self.period
        if row["period"] != quarter.id or quarter.start.month not in (1, 4, 7, 10):
            raise LedgerError("Incorrect calendar fiscal-quarter assignment")
        if row["closed_at"] != stamp(quarter.closing_time) or (
            utc(self.available_at) <= quarter.closing_time
        ):
            raise LedgerError("A report must be available after its private fiscal close")
        hex_digest(row["closing_sha256"])
        hex_digest(row["transaction_sha256"])
        for field in INCOME:
            bounded(row["income"][field], field, -MONEY_LIMIT)
        for field in CASH_FLOW:
            bounded(row["cash_flow"][field], field, -MONEY_LIMIT)
        for field in STOCKS:
            bounded(row["balance"][field], field, -MONEY_LIMIT if field == "equity" else 0)
        shares = row["shares"]
        if bounded(shares["period_days"], "period days", 1, 92) != quarter.days:
            raise LedgerError("Incorrect weighted-share period days")
        bounded(shares["share_days"], "share days", quarter.days, SHARE_LIMIT * quarter.days)
        bounded(shares["outstanding"], "outstanding shares", 1, SHARE_LIMIT)
        eps = Fraction(row["income"]["net_income"] * quarter.days, shares["share_days"])
        if row["eps_ratio"] != [eps.numerator, eps.denominator]:
            raise LedgerError("Basic EPS support disagrees with exact share days")
        bounded(self.dividends, "dividends")

    @property
    def statement(self):
        return strict_json(self.payload)

    @property
    def period(self):
        row = self.statement
        return FiscalQuarter(
            date.fromisoformat(row["period_start"]), date.fromisoformat(row["period_end_exclusive"])
        )

    @classmethod
    def bind(cls, statement, journal, available_at, source_ref):
        if statement is None:
            raise LedgerError("Unavailable private fiscal result")
        rows = tuple(journal)
        identity = ("world_id", "issuer_id", "period", "currency", "scale", "basis", "method")
        if any(any(row[key] != statement[key] for key in identity) for row in rows):
            raise LedgerError("Incompatible source journal")
        if (
            digest(b"".join(canonical_json(row) + b"\n" for row in rows))
            != (statement["transaction_sha256"])
        ):
            raise LedgerError("Incomplete or changed source journal")
        dividends = sum(row["amount_int"] for row in rows if row["kind"] == "dividend")
        return cls(canonical_json(statement), available_at, source_ref, dividends)


@dataclass(frozen=True, slots=True)
class KnownShares:
    world: str
    issuer: str
    amount: int
    effective_at: datetime
    available_at: datetime
    source_ref: str

    def __post_init__(self):
        company(self.world, self.issuer)
        bounded(self.amount, "outstanding thousand shares", 1, SHARE_LIMIT)
        utc(self.effective_at)
        utc(self.available_at)
        identifier(self.source_ref, "share source")

    def benchmark_input(self, listing, session):
        """Fixed outstanding share bridge for the existing prior-close IWM methodology."""
        _qualify_listing(listing, session, self.issuer)
        if max(self.effective_at, self.available_at) >= session.open_utc:
            raise LedgerError("Benchmark shares must be effective and known before the open")
        return ShareCount(
            self.amount * 1000, max(self.effective_at, self.available_at), self.source_ref
        )


def _qualify_listing(listing, session, issuer):
    if (
        type(listing) is not Entity
        or listing.kind != "listing"
        or listing.issuer_id != issuer
        or type(session) is not Session
        or listing.exchange_id != f"exchange:{session.mic}"
        or listing.currency != "USD"
        or type(listing.exists_from) is not date
        or session.date < listing.exists_from
        or (listing.exists_to is not None and session.date >= listing.exists_to)
        or utc(session.open_utc) >= utc(session.close_utc)
    ):
        raise LedgerError("Incompatible qualified listing and valuation session")
    if not listing.entity_id.startswith("listing:SYN"):
        raise LedgerError("Expected a fictional listing")


@dataclass(frozen=True, slots=True)
class ClosingQuote:
    world: str
    listing: Entity
    session: Session
    price: Decimal
    available_at: datetime
    source_ref: str
    basis: str = PRICE_BASIS

    def __post_init__(self):
        company(self.world, self.listing.issuer_id)
        _qualify_listing(self.listing, self.session, self.listing.issuer_id)
        if type(self.price) not in (Decimal, str, int, float):
            raise LedgerError("Expected a finite native quotation")
        try:
            price = Decimal(str(self.price))
        except InvalidOperation as exc:
            raise LedgerError("Invalid native quotation") from exc
        if not (
            price.is_finite()
            and 0 < price <= MONEY_LIMIT
            and float(price) > 0
            and len(price.as_tuple().digits) <= 64
        ):
            raise LedgerError("Quotation outside the finite native domain")
        object.__setattr__(self, "price", price)
        identifier(self.source_ref, "quote source")
        if self.basis != PRICE_BASIS or utc(self.available_at) < self.session.close_utc:
            raise LedgerError("Unqualified closing price basis or pre-close availability")


@dataclass(frozen=True, slots=True)
class DistressNotice:
    world: str
    issuer: str
    occurred_at: datetime
    available_at: datetime
    source_ref: str

    def __post_init__(self):
        company(self.world, self.issuer)
        identifier(self.source_ref, "distress source")
        if utc(self.available_at) < utc(self.occurred_at):
            raise LedgerError("Distress status cannot be known before the event")


@dataclass(frozen=True, slots=True)
class _Quarter:
    report: DisclosedQuarter
    period: FiscalQuarter
    statement: dict

    @property
    def sources(self):
        return (
            self.report.source_ref,
            self.statement["closing_sha256"],
            self.statement["transaction_sha256"],
        )


@dataclass(frozen=True, slots=True)
class _Aggregate:
    quarters: tuple
    values: dict

    @property
    def start(self):
        return self.quarters[0].period.start.isoformat()

    @property
    def end(self):
        return self.quarters[-1].period.end.isoformat()


def _aggregate(items, length):
    if len(items) != length or any(
        left.period.end != right.period.start for left, right in zip(items, items[1:])
    ):
        return None
    values = {name: sum(item.statement["income"][name] for item in items) for name in INCOME}
    values.update(
        {name: sum(item.statement["cash_flow"][name] for item in items) for name in CASH_FLOW}
    )
    values["dividends"] = sum(item.report.dividends for item in items)
    days = sum(item.statement["shares"]["period_days"] for item in items)
    share_days = sum(item.statement["shares"]["share_days"] for item in items)
    values |= {
        "share_days": share_days,
        "period_days": days,
        "weighted_shares": Fraction(share_days, days),
        "basic_eps": Fraction(values["net_income"] * days, share_days),
        "dividend_outflow": -values["dividends"],
    }
    return _Aggregate(tuple(items), values)


def _rate(num, den):
    return Fraction(num) / Fraction(den) if den > 0 else None


def compile_financial(world, issuer, cutoff, reports, *, quote=None, shares=(), distress=None):
    """Compile evaluator-only observations at an explicit UTC cutoff."""
    company(world, issuer)
    utc(cutoff)
    if distress is not None and (distress.world, distress.issuer) != (world, issuer):
        raise LedgerError("Conflicting distress issuer or world")
    terminal = distress is not None and distress.available_at <= cutoff
    eligible = []
    for item in reports:
        if type(item) is not DisclosedQuarter:
            raise LedgerError("Expected explicitly disclosed quarter inputs")
        if item.available_at <= cutoff:
            statement = item.statement
            if (statement["world_id"], statement["issuer_id"]) != (world, issuer):
                raise LedgerError("Conflicting fiscal disclosure issuer or world")
            eligible.append(_Quarter(item, item.period, statement))
    eligible.sort(key=lambda item: item.period.start)
    if len({item.period for item in eligible}) != len(eligible) or len(
        {item.report.source_ref for item in eligible}
    ) != len(eligible):
        raise LedgerError("Duplicate or overlapping eligible fiscal periods or report identity")

    quarterly = _aggregate(eligible[-1:], 1)
    ttm = _aggregate(eligible[-4:], 4)
    prior = _aggregate(eligible[-8:-4], 4) if _aggregate(eligible[-8:], 8) else None
    yearly = {}
    for item in eligible:
        yearly.setdefault(item.period.start.year, []).append(item)
    annual = next(
        (year for group in reversed(yearly.values()) if (year := _aggregate(group, 4)) is not None),
        None,
    )
    rows = {}

    def emit(
        field,
        value,
        unit,
        target,
        sources=(),
        when=(),
        session=None,
        reason="MISSING_CONSECUTIVE_QUARTERS",
        basis=BASIS,
        exact=None,
        period=None,
    ):
        if terminal and reason != "UNSUPPORTED_SCOPE":
            value, exact, reason = None, None, "TERMINAL_DISTRESS"
            sources = (*sources, distress.source_ref)
            when = (*when, distress.available_at)
        if isinstance(value, Fraction):
            exact = [value.numerator, value.denominator]
            try:
                value = float(value)
            except OverflowError as exc:
                raise LedgerError("Financial observation exceeds finite presentation") from exc
        if type(value) is float and not math.isfinite(value):
            raise LedgerError("Financial observation exceeds finite presentation")
        rows[field] = {
            "world_id": world,
            "issuer_id": issuer,
            "field": field,
            "target": target,
            "value": value,
            "status": "AVAILABLE"
            if value is not None
            else (
                "WITHHELD"
                if reason in ("UNSUPPORTED_SCOPE", "TERMINAL_DISTRESS", "DENOMINATOR_DOMAIN")
                else "MISSING"
            ),
            "reason_code": "QUALIFIED" if value is not None else reason,
            "currency": "USD",
            "unit": unit,
            "basis_id": basis,
            "method": METHOD,
            "period_start": period.start if period else None,
            "period_end_exclusive": period.end if period else None,
            "fiscal_year": int(period.start[:4]) if period and target == "FY0" else None,
            "valuation_session": session.date.isoformat() if session else None,
            "listing_id": quote.listing.entity_id if session else None,
            "source_refs": list(dict.fromkeys(sources)),
            "available_at": stamp(max(when)) if when else None,
            "evaluation_at": stamp(cutoff),
            "exact_ratio": exact,
        }

    def sources(*groups):
        items = [item for group in groups if group for item in group.quarters]
        return (
            tuple(ref for item in items for ref in item.sources),
            tuple(item.report.available_at for item in items),
        )

    def fiscal(field, value, unit, target, group, *, other=None, reason=None):
        emit(
            field,
            value,
            unit,
            target,
            *sources(group, other),
            period=group,
            reason=reason or ("DENOMINATOR_DOMAIN" if group else "MISSING_CONSECUTIVE_QUARTERS"),
        )

    for name in (*STOCKS, "outstanding_shares", "net_debt"):
        data = quarterly.quarters[0].statement if quarterly else None
        value = None
        if data:
            if name == "net_debt":
                value = data["balance"]["debt"] - data["balance"]["cash"]
            elif name == "outstanding_shares":
                value = data["shares"]["outstanding"]
            else:
                value = data["balance"][name]
        fiscal(
            name,
            value,
            "thousand_shares" if name == "outstanding_shares" else "USD_thousands",
            "QUARTER",
            quarterly,
        )
    for label, group in (("quarter", quarterly), ("ttm", ttm), ("fy0", annual)):
        for name in (
            *FLOWS,
            "basic_eps",
            "weighted_shares",
            "share_days",
            "period_days",
            "dividend_outflow",
        ):
            unit = {
                "basic_eps": "USD_per_share",
                "weighted_shares": "thousand_shares",
                "share_days": "thousand_share_days",
                "period_days": "days",
            }.get(name, "USD_thousands")
            fiscal(
                f"{name}_{label}", group.values[name] if group else None, unit, label.upper(), group
            )
    if ttm:
        value = ttm.values
        for name, numerator in MARGINS.items():
            fiscal(
                f"{name}_margin_ttm",
                _rate(value[numerator], value["revenue"]),
                "fraction",
                "TTM",
                ttm,
            )
        fiscal(
            "interest_coverage_ttm",
            _rate(value["ebitda"], value["interest"]),
            "multiple",
            "TTM",
            ttm,
        )
        fiscal(
            "dividend_payout_ttm",
            _rate(value["dividends"], value["net_income"]),
            "fraction",
            "TTM",
            ttm,
        )
        fiscal(
            "net_debt_to_ebitda_ttm",
            _rate(rows["net_debt"]["value"] or 0, value["ebitda"]),
            "multiple",
            "TTM",
            ttm,
            other=quarterly,
        )
    else:
        for name in (
            *[f"{name}_margin_ttm" for name in MARGINS],
            "interest_coverage_ttm",
            "dividend_payout_ttm",
            "net_debt_to_ebitda_ttm",
        ):
            fiscal(
                name,
                None,
                "multiple" if name.startswith(("interest", "net_debt")) else "fraction",
                "TTM",
                ttm,
            )
    for name in GROWTH:
        growth = difference = None
        reason = "MISSING_CONSECUTIVE_QUARTERS"
        if ttm and prior:
            current, previous = ttm.values[name], prior.values[name]
            difference = current - previous
            growth = _rate(difference, previous) if current >= 0 else None
            reason = "DENOMINATOR_DOMAIN"
        fiscal(
            f"{name}_change_ttm_yoy",
            difference,
            "USD_per_share" if name == "basic_eps" else "USD_thousands",
            "TTM_YOY",
            ttm,
            other=prior,
            reason=reason,
        )
        fiscal(
            f"{name}_growth_ttm_yoy", growth, "fraction", "TTM_YOY", ttm, other=prior, reason=reason
        )

    _valuation(emit, sources, world, issuer, cutoff, quote, shares, quarterly, ttm)
    for name in WITHHELD:
        emit(name, None, "unspecified", "UNSUPPORTED", reason="UNSUPPORTED_SCOPE")
    return rows


def _valuation(emit, sources, world, issuer, cutoff, quote, shares, quarterly, ttm):
    if quote is not None and (quote.world, quote.listing.issuer_id) != (world, issuer):
        raise LedgerError("Conflicting valuation issuer or world")
    known = []
    if quote is not None and quote.available_at <= cutoff:
        for row in shares:
            if type(row) is not KnownShares:
                raise LedgerError("Expected qualified outstanding-share inputs")
            if row.available_at <= cutoff and row.effective_at <= quote.session.close_utc:
                if (row.world, row.issuer) != (world, issuer):
                    raise LedgerError("Conflicting share issuer or world")
                known.append(row)
    known.sort(key=lambda row: (row.effective_at, row.available_at))
    if len({(row.effective_at, row.available_at) for row in known}) != len(known):
        raise LedgerError("Conflicting outstanding-share source")
    cap = ev = income_yield = dividend_yield = ev_ebitda = None
    refs = times = ()
    reason = (
        "MISSING_OBSERVABLE_PRICE"
        if not quote or quote.available_at > cutoff
        else ("MISSING_KNOWN_OUTSTANDING_SHARES")
    )
    if known:
        share = known[-1]
        cap = Fraction(quote.price) * share.amount
        refs, times = (quote.source_ref, share.source_ref), (quote.available_at, share.available_at)
        if quarterly:
            stocks = quarterly.quarters[0].statement["balance"]
            ev = cap + stocks["debt"] - stocks["cash"]
        if ttm:
            income_yield = _rate(ttm.values["net_income"], cap)
            dividend_yield = _rate(ttm.values["dividends"], cap)
            if ev is not None and ev > 0:
                ev_ebitda = _rate(ev, ttm.values["ebitda"])
        reason = "MISSING_CONSECUTIVE_QUARTERS"

    for name, value, unit, period, extra in (
        ("market_cap", cap, "USD_thousands", None, None),
        ("enterprise_value", ev, "USD_thousands", quarterly, None),
        ("earnings_yield", income_yield, "fraction", ttm, None),
        ("dividend_yield", dividend_yield, "fraction", ttm, None),
        ("ev_to_ebitda", ev_ebitda, "multiple", ttm, quarterly),
    ):
        fiscal_refs, fiscal_times = sources(period, extra)
        why = (
            "DENOMINATOR_DOMAIN"
            if cap is not None and ttm and quarterly and name == "ev_to_ebitda"
            else reason
        )
        emit(
            name,
            value,
            unit,
            "VALUATION",
            (*refs, *fiscal_refs),
            (*times, *fiscal_times),
            session=quote.session if quote and quote.available_at <= cutoff else None,
            reason=why,
            basis=PRICE_BASIS,
            period=period,
        )
