"""Versioned accounting domains for fictional USD operating companies."""

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from decimal import Decimal, InvalidOperation
from types import MappingProxyType

from .._contracts import fields, iso_date

BASIS = "sdo-operating-accounting-usd-v1"
VERSION = "sdo-ledger-v1"
CURRENCY = "USD"
SCALE = 1000
MONEY_LIMIT = 10**15
SHARE_LIMIT = 10**12
PERMANENT = (
    "cash",
    "receivables",
    "inventory",
    "net_ppe",
    "payables",
    "debt",
    "contributed",
    "retained",
    "treasury",
)
EXPENSES = ("cogs", "opex", "depreciation", "interest", "tax")
TEMPORARY = ("revenue", *EXPENSES)
NORMAL_DEBIT = frozenset(("cash", "receivables", "inventory", "net_ppe", "treasury", *EXPENSES))
NORMAL_CREDIT = frozenset(("payables", "debt", "contributed", "revenue"))
REFERENCE_ACCOUNTS = MappingProxyType(
    dict(
        zip(
            PERMANENT,
            (20000, 10000, 8000, 40000, -8000, -20000, -40000, -10000, 0),
            strict=True,
        )
    )
)


@dataclass(frozen=True, slots=True)
class Posting:
    debit: str
    credit: str
    tag: str


POSTINGS = MappingProxyType(
    {
        "sale": Posting("receivables", "revenue", "NONCASH"),
        "collection": Posting("cash", "receivables", "OPERATING"),
        "purchase": Posting("inventory", "payables", "NONCASH"),
        "cost_of_sales": Posting("cogs", "inventory", "NONCASH"),
        "supplier_payment": Posting("payables", "cash", "OPERATING"),
        "operating_payment": Posting("opex", "cash", "OPERATING"),
        "depreciation": Posting("depreciation", "net_ppe", "NONCASH"),
        "capex": Posting("net_ppe", "cash", "INVESTING"),
        "interest_payment": Posting("interest", "cash", "OPERATING"),
        "tax_payment": Posting("tax", "cash", "OPERATING"),
        "draw": Posting("cash", "debt", "FINANCING"),
        "repayment": Posting("debt", "cash", "FINANCING"),
        "issue": Posting("cash", "contributed", "FINANCING"),
        "repurchase": Posting("treasury", "cash", "FINANCING"),
        "dividend": Posting("retained", "cash", "FINANCING"),
        "close:revenue": Posting("revenue", "retained", "CLOSING"),
        **{f"close:{account}": Posting("retained", account, "CLOSING") for account in EXPENSES},
    }
)
DISCRETIONARY = ("repurchase", "dividend", "capex")


class LedgerError(ValueError):
    """An accounting input or state violates the scoped ledger contract."""


def units(currency, scale):
    if currency != CURRENCY or type(scale) is not int or scale != SCALE:
        raise LedgerError("Expected USD with a native scale of 1000")


def bounded(value, name, minimum=0, maximum=MONEY_LIMIT):
    if type(value) is not int or not minimum <= value <= maximum:
        raise LedgerError(f"Invalid integer {name}")
    return value


def identifier(value, name):
    if type(value) is not str or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.:-]{0,127}", value):
        raise LedgerError(f"Invalid {name}")
    return value


def company(world, issuer):
    for prefix, value in (("world:", world), ("issuer:", issuer)):
        if not re.fullmatch(prefix + r"SYN[A-Z0-9_-]+", identifier(value, "company identity")):
            raise LedgerError("Expected fictional world and issuer identities")


def utc(value):
    if type(value) is not datetime or value.tzinfo is not UTC:
        raise LedgerError("Accounting timestamps must use UTC")
    return value


def stamp(value):
    return utc(value).isoformat().replace("+00:00", "Z")


def time_from_record(value):
    if type(value) is not str or not value.endswith("Z"):
        raise LedgerError("Expected a UTC timestamp with Z")
    result = datetime.fromisoformat(value)
    if stamp(result) != value:
        raise LedgerError("Noncanonical accounting timestamp")
    return result


def rounding_ratio(numerator, denominator):
    whole, remainder = divmod(numerator, denominator)
    return whole + (2 * remainder > denominator or (2 * remainder == denominator and whole % 2))


def decimal_price(value):
    if type(value) not in (Decimal, str, int):
        raise LedgerError("Share transaction price must be a Decimal, text or integer")
    try:
        price = Decimal(value)
    except InvalidOperation as exc:
        raise LedgerError("Invalid price") from exc
    if not price.is_finite() or not 0 < price <= MONEY_LIMIT or price.as_tuple().exponent < -12:
        raise LedgerError("Price outside the finite decimal domain")
    return price


@dataclass(frozen=True, slots=True)
class FiscalQuarter:
    start: date
    end: date  # exclusive

    def __post_init__(self):
        if (
            type(self.start) is not date
            or type(self.end) is not date
            or not 1900 <= self.start.year <= 9998
            or self.start.day != 1
            or self.following_start(self.start) != self.end
        ):
            raise LedgerError("Expected a month-aligned, three-month fiscal quarter")

    @staticmethod
    def following_start(start):
        year, month = divmod(start.year * 12 + start.month + 2, 12)
        return date(year, month + 1, 1)

    @classmethod
    def from_start(cls, start):
        if type(start) is not date or start.year > 9998:
            raise LedgerError("Expected a supported fiscal start date")
        return cls(start, cls.following_start(start))

    @property
    def id(self):
        return self.start.isoformat()

    @property
    def days(self):
        return (self.end - self.start).days

    @property
    def closing_time(self):
        from datetime import timedelta

        return datetime.combine(self.end - timedelta(days=1), time.max, UTC)

    def check_time(self, at):
        if not self.start <= utc(at).date() < self.end:
            raise LedgerError("Transaction is outside its fiscal quarter")
        return at


def balances_valid(balances, *, allow_negative_cash=False):
    for account, value in balances.items():
        bounded(value, account, -MONEY_LIMIT)
        if (account in NORMAL_CREDIT and value > 0) or (
            account in NORMAL_DEBIT and value < 0 and (account != "cash" or not allow_negative_cash)
        ):
            raise LedgerError(f"Inadmissible signed account balance for {account}")


@dataclass(frozen=True, slots=True)
class Opening:
    accounts: tuple
    shares: int
    prior_quarterly_sales: int

    def __post_init__(self):
        if type(self.accounts) is not tuple or any(
            type(item) is not tuple or len(item) != 2 for item in self.accounts
        ):
            raise LedgerError("Invalid opening accounts")
        by_account = dict(self.accounts)
        if len(self.accounts) != len(PERMANENT) or set(by_account) != set(PERMANENT):
            raise LedgerError("Opening must supply every permanent account exactly once")
        balances_valid(by_account)
        if sum(by_account.values()) != 0:
            raise LedgerError("Unbalanced opening")
        bounded(self.shares, "opening shares", 1, SHARE_LIMIT)
        bounded(self.prior_quarterly_sales, "prior quarterly sales")
        object.__setattr__(self, "accounts", tuple((name, by_account[name]) for name in PERMANENT))

    @classmethod
    def from_balances(cls, accounts, shares, prior_quarterly_sales):
        if type(accounts) is not dict:
            raise LedgerError("Expected signed opening account mapping")
        return cls(tuple(accounts.items()), shares, prior_quarterly_sales)

    @classmethod
    def reference(cls):
        return cls.from_balances(dict(REFERENCE_ACCOUNTS), 10000, 30000)


@dataclass(frozen=True, slots=True)
class Facility:
    annual_revenue: int
    known_at: datetime
    basis: str
    source_ref: str

    def __post_init__(self):
        bounded(self.annual_revenue, "facility revenue", -MONEY_LIMIT)
        utc(self.known_at)
        if self.basis not in ("opening_annualized_prior_sales", "disclosed_annual_revenue"):
            raise LedgerError("Unknown credit facility basis")
        identifier(self.source_ref, "credit source")

    @classmethod
    def reference(cls, opening, known_at):
        return cls(
            4 * opening.prior_quarterly_sales,
            known_at,
            "opening_annualized_prior_sales",
            "assumption:annualized-prior-sales",
        )

    @property
    def limit(self):
        return 2 * max(0, self.annual_revenue)

    def record(self):
        return {
            "annual_revenue": self.annual_revenue,
            "known_at": stamp(self.known_at),
            "basis": self.basis,
            "source_ref": self.source_ref,
            "limit": self.limit,
        }


@dataclass(frozen=True, slots=True)
class JournalEntry:
    world_id: str
    issuer_id: str
    transaction_id: str
    occurred_at: datetime
    period: FiscalQuarter
    kind: str
    amount_int: int
    action_ref: str | None = None
    currency: str = CURRENCY
    scale: int = SCALE

    def __post_init__(self):
        company(self.world_id, self.issuer_id)
        identifier(self.transaction_id, "transaction ID")
        units(self.currency, self.scale)
        if type(self.period) is not FiscalQuarter or self.kind not in POSTINGS:
            raise LedgerError("Unsupported quarter or posting")
        self.period.check_time(self.occurred_at)
        bounded(self.amount_int, "posting amount")
        if self.kind in ("issue", "repurchase"):
            identifier(self.action_ref, "share action")
        elif self.action_ref is not None:
            raise LedgerError("Unexpected share action reference")

    @property
    def posting(self):
        return POSTINGS[self.kind]

    def record(self):
        return context(self.world_id, self.issuer_id, self.period) | {
            "transaction_id": self.transaction_id,
            "occurred_at": stamp(self.occurred_at),
            "kind": self.kind,
            "debit": self.posting.debit,
            "credit": self.posting.credit,
            "tag": self.posting.tag,
            "amount_int": self.amount_int,
            "action_ref": self.action_ref,
        }

    @classmethod
    def from_record(cls, record):
        data = fields(
            record,
            {
                "world_id",
                "issuer_id",
                "period",
                "period_start",
                "period_end_exclusive",
                "currency",
                "scale",
                "basis",
                "method",
                "transaction_id",
                "occurred_at",
                "kind",
                "debit",
                "credit",
                "tag",
                "amount_int",
                "action_ref",
            },
        )
        quarter = FiscalQuarter(
            iso_date(data["period_start"]), iso_date(data["period_end_exclusive"])
        )
        entry = cls(
            data["world_id"],
            data["issuer_id"],
            data["transaction_id"],
            time_from_record(data["occurred_at"]),
            quarter,
            data["kind"],
            data["amount_int"],
            data["action_ref"],
            data["currency"],
            data["scale"],
        )
        if entry.record() != data:
            raise LedgerError("Journal lineage or posting matrix mismatch")
        return entry


@dataclass(frozen=True, slots=True)
class ShareOrder:
    world_id: str
    issuer_id: str
    action_id: str
    transaction_id: str
    effective_at: datetime
    period: FiscalQuarter
    kind: str
    quantity: int
    price: Decimal
    price_known_at: datetime
    price_ref: str
    price_basis: str = "unadjusted-usd-per-share-v1"
    currency: str = CURRENCY
    share_scale: int = SCALE

    def __post_init__(self):
        company(self.world_id, self.issuer_id)
        identifier(self.action_id, "action ID")
        identifier(self.transaction_id, "transaction ID")
        identifier(self.price_ref, "price source")
        units(self.currency, self.share_scale)
        if type(self.period) is not FiscalQuarter:
            raise LedgerError("Share action requires a fiscal quarter")
        self.period.check_time(self.effective_at)
        if utc(self.price_known_at) > self.effective_at:
            raise LedgerError("Share transaction price is from the future")
        if (
            self.kind not in ("issue", "repurchase")
            or self.price_basis != "unadjusted-usd-per-share-v1"
        ):
            raise LedgerError("Unsupported share action or price basis")
        bounded(self.quantity, "share quantity", 1, SHARE_LIMIT)
        object.__setattr__(self, "price", decimal_price(self.price))
        bounded(self.amount, "share proceeds or expenditure", 1)

    @property
    def amount(self):
        numerator, denominator = self.price.as_integer_ratio()
        return rounding_ratio(self.quantity * numerator, denominator)

    def entry(self):
        return JournalEntry(
            self.world_id,
            self.issuer_id,
            self.transaction_id,
            self.effective_at,
            self.period,
            self.kind,
            self.amount,
            self.action_id,
        )

    def record(self):
        return context(self.world_id, self.issuer_id, self.period) | {
            "action_id": self.action_id,
            "transaction_id": self.transaction_id,
            "effective_at": stamp(self.effective_at),
            "kind": self.kind,
            "quantity": self.quantity,
            "share_scale": self.share_scale,
            "price_usd": str(self.price),
            "price_ref": self.price_ref,
            "price_known_at": stamp(self.price_known_at),
            "price_basis": self.price_basis,
            "amount_int": self.amount,
        }


@dataclass(frozen=True, slots=True)
class PaymentBatch:
    id: str
    occurred_at: datetime
    obligations: tuple
    floor: int = 0

    def __post_init__(self):
        identifier(self.id, "payment batch ID")
        utc(self.occurred_at)
        bounded(self.floor, "cash floor")
        if type(self.obligations) is not tuple:
            raise LedgerError("Expected immutable payment obligations")


def context(world, issuer, period):
    return {
        "world_id": world,
        "issuer_id": issuer,
        "period": period.id,
        "period_start": period.id,
        "period_end_exclusive": period.end.isoformat(),
        "currency": CURRENCY,
        "scale": SCALE,
        "basis": BASIS,
        "method": VERSION,
    }
