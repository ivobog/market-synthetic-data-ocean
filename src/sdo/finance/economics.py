"""Versioned issuer economics and chronological settlement through the private ledger."""

import math
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from itertools import pairwise

from .._contracts import canonical_json, digest, strict_json
from ..rng import MAX_SEED, SemanticKey, SemanticStream
from .ledger import Ledger
from .model import (
    Facility,
    FiscalQuarter,
    LedgerError,
    Opening,
    PaymentBatch,
    bounded,
    company,
    identifier,
    rounding_ratio,
    stamp,
    utc,
)

MODEL = "sdo-company-economics-v1"
WARMUP_QUARTERS = 12
MAX_QUARTERS = 120


def moment(period, day=0):
    return datetime.combine(period.start + timedelta(days=day), time.min, UTC)


@dataclass(frozen=True, slots=True)
class Economy:
    seed: int
    world: str
    origin: date
    macro_sd: float = 0.0
    sector_sd: float = 0.0
    capex_spread: float = 0.0
    capex_sd: float = 0.0

    def __post_init__(self):
        bounded(self.seed, "world seed", 0, MAX_SEED)
        company(self.world, "issuer:SYNVALIDATION")
        if (
            type(self.origin) is not date
            or not 1900 <= self.origin.year <= 9968
            or (self.origin.month, self.origin.day) != (1, 1)
        ):
            raise LedgerError("The scoped fiscal origin is January 1 UTC")
        for name in ("macro_sd", "sector_sd", "capex_spread", "capex_sd"):
            value = getattr(self, name)
            cap = 0.5 if name == "capex_spread" else 0.2
            if type(value) not in (float, int) or not 0 <= value <= cap:
                raise LedgerError(f"Out-of-domain economic parameter {name}")
            object.__setattr__(self, name, float(value))

    def record(self):
        return asdict(self) | {"origin": self.origin.isoformat(), "method": MODEL}


@dataclass(frozen=True, slots=True)
class IndustryTraits:
    scale_bp: int
    growth: float
    margin: float
    opex: float
    receivables: float
    inventory: float
    payables: float
    capex: float


def _rng(config, component, entity, purpose):
    namespace = f"{MODEL}:{config.world}:{config.origin.isoformat()}"
    return SemanticStream(SemanticKey(config.seed, namespace, component, entity, purpose)).generator


def issuer_traits(config, issuer):
    company(config.world, issuer)

    def trait(purpose, low, high):
        return float(_rng(config, "trait", issuer, purpose).uniform(low, high))

    return IndustryTraits(
        int(_rng(config, "trait", issuer, "size").integers(5000, 30001)),
        trait("growth", -0.03, 0.06),
        trait("gross-margin", 0.20, 0.60),
        trait("opex", 0.15, 0.45),
        trait("receivables", 0.32, 0.38),
        trait("inventory", 0.27, 0.33),
        trait("payables", 0.27, 0.33),
        0.04 * (1 + trait("capex", -config.capex_spread, config.capex_spread))
        if config.capex_spread
        else 0.04,
    )


def scaled_opening(traits):
    reference = Opening.reference()
    scale = traits.scale_bp
    accounts = {
        name: rounding_ratio(amount * scale, 10000)
        for name, amount in reference.accounts
        if name != "contributed"
    }
    accounts["contributed"] = -sum(accounts.values())
    return Opening.from_balances(
        accounts,
        rounding_ratio(reference.shares * scale, 10000),
        rounding_ratio(reference.prior_quarterly_sales * scale, 10000),
    )


@dataclass(frozen=True, slots=True)
class Innovation:
    revenue: float
    late: float
    margin: float
    opex: float
    receivables: float
    inventory: float
    payables: float
    capex: float = 0.0
    macro: float = 0.0
    sector: float = 0.0

    def __post_init__(self):
        if any(type(v) not in (int, float) or not math.isfinite(v) for v in asdict(self).values()):
            raise LedgerError("Economic innovations must be finite")
        if (
            abs(self.late) > 0.2
            or max(abs(self.receivables), abs(self.inventory), abs(self.payables)) > 0.04
        ):
            raise LedgerError("Economic innovation exceeds its bounded domain")


def quarterly_innovation(config, issuer, sector, period):
    def stream(component, entity, purpose):
        return _rng(config, component, entity, f"{period.id}:{purpose}")

    def normal(component, entity, purpose, sd):
        return float(stream(component, entity, purpose).normal(0, sd)) if sd else 0.0

    def working(purpose):
        return float(stream("working-capital", issuer, purpose).uniform(-0.04, 0.04))

    late_rng = stream("late", issuer, "demand")
    late = float(late_rng.normal(0, 0.04))
    while abs(late) > 0.2:
        late = float(late_rng.normal(0, 0.04))

    return Innovation(
        normal("revenue", issuer, "state", 0.035),
        late,
        normal("margin", issuer, "gross", 0.025),
        normal("opex", issuer, "cost", 0.02),
        working("receivables"),
        working("inventory"),
        working("payables"),
        normal("capex", issuer, "investment", config.capex_sd),
        normal("shared", config.world, "macro", config.macro_sd),
        normal("shared", sector, "sector", config.sector_sd),
    )


@dataclass(frozen=True, slots=True)
class EconomicState:
    revenue: int
    revenue_state: float
    gross_margin: float


@dataclass(frozen=True, slots=True)
class Operations:
    state: EconomicState
    planned_revenue: float
    realized_revenue: float
    opex_ratio: float
    ar_ratio: float
    inventory_ratio: float
    ap_ratio: float
    capex_ratio: float
    sales: int
    cogs: int
    cash_opex: int
    purchases: int
    collections: int
    supplier: int
    depreciation: int
    capex: int
    interest: int


def _money(value, ratio=1):
    num, den = Decimal(str(ratio)).as_integer_ratio()
    amount, scale = Decimal(str(value)).as_integer_ratio()
    return bounded(rounding_ratio(amount * num, scale * den), "planned native amount")


def plan_operations(traits, previous, innovation, opening):
    revenue_state = 0.55 * previous.revenue_state + innovation.revenue
    signal = (
        math.log(previous.revenue)
        + traits.growth
        + innovation.macro
        + innovation.sector
        + revenue_state
    )
    try:
        planned = math.exp(signal)
        realized = math.exp(signal + innovation.late)
    except OverflowError as exc:
        raise LedgerError("Economic revenue exceeds its finite domain") from exc
    if not 0 < planned or not 0 < realized:
        raise LedgerError("Economic revenue is not representably positive")
    sales = bounded(_money(realized), "positive posted revenue", 1)
    margin = min(0.85, max(0.05, previous.gross_margin + innovation.margin))
    opex_ratio = min(0.80, max(0.0, traits.opex + innovation.opex))
    ar_ratio = traits.receivables + innovation.receivables
    inventory_ratio = traits.inventory + innovation.inventory
    ap_ratio = traits.payables + innovation.payables
    capex_ratio = min(0.20, max(0.0, traits.capex + innovation.capex))
    cogs = _money(sales, Decimal(1) - Decimal(str(margin)))
    purchases = max(0, cogs + _money(cogs, inventory_ratio) - opening["inventory"])
    collections = max(0, opening["receivables"] + sales - _money(sales, ar_ratio))
    supplier = max(0, -opening["payables"] + purchases - _money(purchases, ap_ratio))
    return Operations(
        EconomicState(sales, revenue_state, margin),
        planned,
        realized,
        opex_ratio,
        ar_ratio,
        inventory_ratio,
        ap_ratio,
        capex_ratio,
        sales,
        cogs,
        _money(sales, opex_ratio),
        purchases,
        collections,
        supplier,
        rounding_ratio(opening["net_ppe"], 40),
        _money(sales, capex_ratio),
        rounding_ratio(-opening["debt"], 80),
    )


@dataclass(frozen=True, slots=True)
class AnnualRevenue:
    issuer: str
    fiscal_year: int
    revenue: int
    available_at: datetime
    source_ref: str

    def __post_init__(self):
        company("world:SYNVALIDATION", self.issuer)
        bounded(self.fiscal_year, "disclosed fiscal year", 1899, 9997)
        bounded(self.revenue, "disclosed annual revenue")
        if utc(self.available_at) < datetime(self.fiscal_year + 1, 1, 1, tzinfo=UTC):
            raise LedgerError("Annual revenue cannot be known before fiscal year end")
        identifier(self.source_ref, "annual revenue source")

    def facility(self):
        return Facility(
            self.revenue, self.available_at, "disclosed_annual_revenue", self.source_ref
        )


@dataclass(frozen=True, slots=True)
class QuarterResult:
    period: FiscalQuarter
    status: str
    innovation: Innovation | None = None
    plan: Operations | None = None
    statement_bytes: bytes | None = None
    distress_at: datetime | None = None

    @property
    def statement(self):
        return strict_json(self.statement_bytes) if self.statement_bytes is not None else None

    def record(self, world, issuer):
        return {
            "world_id": world,
            "issuer_id": issuer,
            "period": self.period.id,
            "period_end_exclusive": self.period.end.isoformat(),
            "status": self.status,
            "method": MODEL,
            "innovations": asdict(self.innovation) if self.innovation else None,
            "plan": asdict(self.plan) if self.plan else None,
            "statement_ref": self.statement["closing_sha256"] if self.statement_bytes else None,
            "distress_at": stamp(self.distress_at) if self.distress_at else None,
        }


class CompanyHistory:
    """One issuer's causal fiscal state. Replay is deterministic at quarter boundaries."""

    def __init__(self, config, issuer, sector, disclosures=()):
        if type(config) is not Economy:
            raise LedgerError("Expected immutable economic model")
        company(config.world, issuer)
        identifier(sector, "economic sector")
        self.config, self.issuer, self.sector = config, issuer, sector
        self.traits = issuer_traits(config, issuer)
        self.opening = scaled_opening(self.traits)
        self._disclosures = tuple(disclosures)
        if any(type(row) is not AnnualRevenue or row.issuer != issuer for row in self._disclosures):
            raise LedgerError("Disclosed revenue must come from the same issuer")
        if any(
            a.available_at >= b.available_at or a.fiscal_year >= b.fiscal_year
            for a, b in pairwise(self._disclosures)
        ):
            raise LedgerError("Known annual revenue inputs must be chronological and non-revised")
        self.period = FiscalQuarter.from_start(config.origin)
        self._disclosure_index = 0
        self._results = []
        self._failed = False
        self._state = EconomicState(self.opening.prior_quarterly_sales, 0.0, self.traits.margin)
        begin = moment(self.period)
        available = self._eligible_disclosures(begin)
        facility = (
            available[-1].facility() if available else Facility.reference(self.opening, begin)
        )
        self.ledger = Ledger(config.world, issuer, self.opening, self.period, facility)

    @property
    def results(self):
        return tuple(self._results)

    def _eligible_disclosures(self, cutoff):
        first = self._disclosure_index
        while self._disclosure_index < len(self._disclosures) and (
            self._disclosures[self._disclosure_index].available_at <= cutoff
        ):
            self._disclosure_index += 1
        return self._disclosures[first : self._disclosure_index]

    def _apply_disclosures(self, until):
        for row in self._eligible_disclosures(until):
            self.ledger.update_facility(row.facility())

    def plan(self, innovation):
        return plan_operations(self.traits, self._state, innovation, self.ledger.balances)

    def settle(self, plan):
        """Use 04A posting and funding, including its separately financed closing tax."""
        period, ledger = self.period, self.ledger

        def entry(kind, amount, at):
            return ledger.entry(f"{period.id}:{kind}", at, kind, amount)

        for day, kind, amount in (
            (7, "sale", plan.sales),
            (14, "purchase", plan.purchases),
            (14, "cost_of_sales", plan.cogs),
            (21, "collection", plan.collections),
            (22, "depreciation", plan.depreciation),
        ):
            at = moment(period, day)
            self._apply_disclosures(at)
            ledger.post(entry(kind, amount, at))

        at = moment(period, 28)
        self._apply_disclosures(at)
        ledger.pay(
            PaymentBatch(
                period.id + ":operations",
                at,
                tuple(
                    entry(kind, amount, at)
                    for kind, amount in (
                        ("supplier_payment", plan.supplier),
                        ("operating_payment", plan.cash_opex),
                        ("interest_payment", plan.interest),
                        ("capex", plan.capex),
                    )
                ),
            )
        )
        if ledger.distressed:
            return None, at
        self._apply_disclosures(period.closing_time)
        statement = ledger.close()
        return statement, period.closing_time if ledger.distressed else None

    def advance(self, quarters=WARMUP_QUARTERS):
        bounded(quarters, "fiscal steps", 0, MAX_QUARTERS - len(self._results))
        if self._failed:
            raise LedgerError("Restore the last fiscal checkpoint after interrupted settlement")
        results = []
        for _ in range(quarters):
            period = self.period
            if self.ledger.distressed:
                outcome = QuarterResult(
                    period, "CENSORED", distress_at=self._results[-1].distress_at
                )
            else:
                if self._results:
                    self.ledger.begin(period)
                self._failed = True
                innovation = quarterly_innovation(self.config, self.issuer, self.sector, period)
                plan = self.plan(innovation)
                statement, distress = self.settle(plan)
                outcome = QuarterResult(
                    period,
                    "DISTRESSED" if distress else "CLOSED",
                    innovation,
                    plan,
                    canonical_json(statement) if statement is not None else None,
                    distress,
                )
                self._state = plan.state
                self._failed = False
            self._results.append(outcome)
            results.append(outcome)
            self.period = FiscalQuarter.from_start(period.end)
        return tuple(results)

    def checkpoint(self):
        if self._failed:
            raise LedgerError("Cannot checkpoint interrupted settlement")
        record = {
            "config": self.config.record(),
            "issuer": self.issuer,
            "sector": self.sector,
            "quarters": len(self._results),
            "traits": asdict(self.traits),
            "state": asdict(self._state),
            "journal": digest(canonical_json(list(self.ledger.records()))),
            "economic": digest(
                canonical_json(
                    [row.record(self.config.world, self.issuer) for row in self._results]
                )
            ),
        }
        return canonical_json(record)

    @classmethod
    def restore(cls, config, issuer, sector, checkpoint, disclosures=()):
        prior = strict_json(checkpoint)
        history = cls(config, issuer, sector, disclosures)
        history.advance(prior["quarters"])
        if history.checkpoint() != checkpoint:
            raise LedgerError("Economic replay disagrees with checkpoint")
        return history
