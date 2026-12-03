"""Transaction-first ledger, scoped solvency and fiscal closure."""

from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime, time
from fractions import Fraction

from .._contracts import canonical_json, digest, strict_json
from .model import (
    DISCRETIONARY,
    MONEY_LIMIT,
    PERMANENT,
    SHARE_LIMIT,
    TEMPORARY,
    Facility,
    FiscalQuarter,
    JournalEntry,
    LedgerError,
    Opening,
    PaymentBatch,
    ShareOrder,
    balances_valid,
    bounded,
    company,
    context,
    rounding_ratio,
    stamp,
)

TRUTH = "truth/finance/"
OPENING = TRUTH + "opening.jsonl"
JOURNAL = TRUTH + "journal_entry.jsonl"
SHARES = TRUTH + "share_action.jsonl"
FINANCING = TRUTH + "financing.jsonl"
CLOSE = TRUTH + "account_close.jsonl"
STATEMENT = TRUTH + "statement.jsonl"
TABLES = frozenset((OPENING, JOURNAL, SHARES, FINANCING, CLOSE, STATEMENT))


@dataclass(frozen=True, slots=True)
class _Payment:
    entries: tuple
    balances: dict
    shares: int
    receipt: bytes
    distressed: bool


def _apply(balances, entry):
    posting = entry.posting
    balances[posting.debit] += entry.amount_int
    balances[posting.credit] -= entry.amount_int


def _economic(opening, entries):
    balances = opening.copy()
    cash_flows = Counter()
    for entry, _ in entries:
        _apply(balances, entry)
        posting = entry.posting
        cash_flows[posting.tag] += entry.amount_int * (
            int(posting.debit == "cash") - int(posting.credit == "cash")
        )
    revenue = -balances["revenue"]
    gross = revenue - balances["cogs"]
    ebitda = gross - balances["opex"]
    ebit = ebitda - balances["depreciation"]
    pretax = ebit - balances["interest"]
    return (
        balances,
        {
            "revenue": revenue,
            "cogs": balances["cogs"],
            "gross_profit": gross,
            "cash_operating_expenses": balances["opex"],
            "ebitda": ebitda,
            "depreciation": balances["depreciation"],
            "ebit": ebit,
            "interest": balances["interest"],
            "pretax_income": pretax,
            "income_tax": balances["tax"],
            "net_income": pretax - balances["tax"],
        },
        cash_flows,
    )


def _statement(opening, closing, income, flows, shares_open, shares_close, share_days, days):
    cfo = flows["OPERATING"]
    cfi = flows["INVESTING"]
    cff = flows["FINANCING"]
    ni = income["net_income"]
    accrual_cfo = (
        ni
        + income["depreciation"]
        - (closing["receivables"] - opening["receivables"])
        - (closing["inventory"] - opening["inventory"])
        - (closing["payables"] - opening["payables"])
    )
    assets = sum(closing[name] for name in ("cash", "receivables", "inventory", "net_ppe"))
    liabilities = -closing["payables"] - closing["debt"]
    equity = -sum(closing[name] for name in ("contributed", "retained", "treasury"))
    if cfo != accrual_cfo or closing["cash"] != opening["cash"] + cfo + cfi + cff:
        raise LedgerError("Cash flows do not reconcile")
    if assets != liabilities + equity:
        raise LedgerError("Closing balance sheet does not reconcile")
    balances = {
        "cash": closing["cash"],
        "receivables": closing["receivables"],
        "inventory": closing["inventory"],
        "net_ppe": closing["net_ppe"],
        "payables": -closing["payables"],
        "debt": -closing["debt"],
        "contributed": -closing["contributed"],
        "retained": -closing["retained"],
        "treasury": closing["treasury"],
        "assets": assets,
        "liabilities": liabilities,
        "equity": equity,
    }
    cash = {"cfo": cfo, "cfi": cfi, "cff": cff, "capex": -cfi, "fcf": cfo + cfi}
    for key, value in (income | balances | cash).items():
        bounded(value, key, -MONEY_LIMIT)
    eps = Fraction(ni * days, share_days)
    return {
        "income": income,
        "balance": balances,
        "cash_flow": cash,
        "shares": {
            "opening": shares_open,
            "outstanding": shares_close,
            "share_days": share_days,
            "period_days": days,
            "weighted_average": float(Fraction(share_days, days)),
        },
        "eps": float(eps),
        "eps_ratio": [eps.numerator, eps.denominator],
        "economic_equity": "NONPOSITIVE_EQUITY" if equity <= 0 else "POSITIVE_EQUITY",
    }


class Ledger:
    """One issuer. Commands commit complete operations, and native rows project committed state."""

    def __init__(self, world, issuer, opening, period, facility=None):
        company(world, issuer)
        if type(opening) is not Opening or type(period) is not FiscalQuarter:
            raise LedgerError("Expected an opening position and fiscal quarter")
        if facility is not None and (
            type(facility) is not Facility
            or facility.known_at > datetime.combine(period.start, time.min, UTC)
            or (
                facility.basis == "opening_annualized_prior_sales"
                and facility.annual_revenue != 4 * opening.prior_quarterly_sales
            )
        ):
            raise LedgerError("Initial facility must be known at opening and match its basis")
        self.world, self.issuer, self.period = world, issuer, period
        self._opening = opening
        self._first_period = period
        self._initial_facility = self._facility = facility
        self._balances = dict(opening.accounts) | dict.fromkeys(TEMPORARY, 0)
        self._shares = opening.shares
        self._used, self._action_ids, self._batch_ids = set(), set(), set()
        self._events, self._records = [], []
        self._enter_period(period)

    def _enter_period(self, period):
        self.period = period
        self._start_balances = self._balances.copy()
        self._start_shares = self._shares
        self._entries = []
        self._closed = self._distressed = False
        self._last = datetime.combine(period.start, time.min, UTC)
        first = period == self._first_period
        self._record(
            OPENING,
            self._context()
            | {
                "signed_balances": {name: self._balances[name] for name in PERMANENT},
                "outstanding_shares": self._shares,
                "share_scale": 1000,
                "prior_quarterly_sales": self._opening.prior_quarterly_sales if first else None,
                "facility_at_open": self._facility.record() if self._facility else None,
            },
        )

    def _context(self):
        return context(self.world, self.issuer, self.period)

    def _record(self, table, row):
        self._records.append((table, canonical_json(row)))

    def records(self):
        for table, row in self._records:
            yield table, strict_json(row)

    def canonical_records(self):
        yield from self._records

    @property
    def balances(self):
        return self._balances.copy()

    @property
    def outstanding_shares(self):
        return self._shares

    @property
    def distressed(self):
        return self._distressed

    @property
    def history(self):
        return tuple(self._events)

    def _open(self):
        if self._closed or self._distressed:
            raise LedgerError("Ledger period is closed or distressed")

    def _clock(self, at):
        self.period.check_time(at)
        if at < self._last:
            raise LedgerError("Transactions must be chronological")

    def _make(self, tx, at, kind, amount):
        return JournalEntry(self.world, self.issuer, tx, at, self.period, kind, amount)

    def entry(self, tx, at, kind, amount):
        return self._make(tx, at, kind, amount)

    def _unpack(self, command, *, system=False):
        if type(command) is JournalEntry:
            entry, share = command, None
            if command.kind in ("issue", "repurchase"):
                raise LedgerError("Share journal posting requires a matching share action")
        elif type(command) is ShareOrder:
            entry, share = command.entry(), command
        else:
            raise LedgerError("Unsupported typed journal command")
        if not system and (
            entry.transaction_id.startswith("sys:")
            or entry.kind == "draw"
            or entry.kind.startswith("close:")
        ):
            raise LedgerError("Reserved accounting operation")
        return entry, share

    def _prepare(self, entries, *, allow_negative_cash=False):
        self._open()
        balances = self._balances.copy()
        shares = self._shares
        tx_ids, action_ids = set(), set()
        last = self._last
        for entry, share in entries:
            if (entry.world_id, entry.issuer_id, entry.period) != (
                self.world,
                self.issuer,
                self.period,
            ):
                raise LedgerError("Posting identity or period mismatch")
            if entry.occurred_at < last:
                raise LedgerError("Transactions must be chronological")
            last = entry.occurred_at
            if entry.transaction_id in self._used or entry.transaction_id in tx_ids:
                raise LedgerError("Duplicate transaction")
            tx_ids.add(entry.transaction_id)
            if share is not None:
                if share.action_id in self._action_ids or share.action_id in action_ids:
                    raise LedgerError("Duplicate share action")
                action_ids.add(share.action_id)
                shares += share.quantity if share.kind == "issue" else -share.quantity
                bounded(shares, "outstanding shares", 1, SHARE_LIMIT)
            _apply(balances, entry)
            balances_valid(balances, allow_negative_cash=allow_negative_cash)
        return balances, shares

    def _commit(self, entries, balances, shares):
        self._balances, self._shares = balances, shares
        for entry, share in entries:
            self._used.add(entry.transaction_id)
            self._entries.append((entry, share))
            self._last = entry.occurred_at
            self._record(JOURNAL, entry.record())
            if share is not None:
                self._action_ids.add(share.action_id)
                self._record(SHARES, share.record())

    def post(self, command):
        entries = (self._unpack(command),)
        self._commit(entries, *self._prepare(entries))
        self._events.append(command)

    def update_facility(self, facility):
        self._open()
        if type(facility) is not Facility or facility.basis != "disclosed_annual_revenue":
            raise LedgerError("Facility updates require causally disclosed annual revenue")
        self._clock(facility.known_at)
        if (
            self._facility
            and self._facility.basis == "disclosed_annual_revenue"
            and facility.known_at <= self._facility.known_at
        ):
            raise LedgerError("Facility disclosures must be strictly ordered")
        self._facility = facility
        self._last = facility.known_at
        debt = -self._balances["debt"]
        self._record(
            FINANCING,
            self._context()
            | {
                "type": "FACILITY_UPDATE",
                "occurred_at": stamp(facility.known_at),
                "journal_offset": len(self._entries),
                "facility": facility.record(),
                "debt": debt,
                "capacity": max(0, facility.limit - debt),
                "status": "OVER_LIMIT" if debt > facility.limit else "WITHIN_LIMIT",
            },
        )
        self._events.append(facility)

    def _payment(self, batch, *, system=False):
        self._open()
        if type(batch) is not PaymentBatch or batch.id in self._batch_ids:
            raise LedgerError("Invalid or duplicate payment batch")
        if not system and (batch.id.startswith("sys:") or len(batch.id) > 110):
            raise LedgerError("Invalid public payment batch identifier")
        self._clock(batch.occurred_at)
        obligations = tuple(self._unpack(command, system=system) for command in batch.obligations)
        for entry, _ in obligations:
            if entry.posting.credit != "cash" or entry.occurred_at != batch.occurred_at:
                raise LedgerError("A payment batch requires cash obligations at one instant")
        self._prepare(obligations, allow_negative_cash=True)
        cash, debt = self._balances["cash"], -self._balances["debt"]
        facility = self._facility
        capacity = max(0, facility.limit - debt) if facility else 0
        eligible = list(obligations)
        needed = sum(entry.amount_int for entry, _ in eligible) + batch.floor
        declined = []
        for kind in DISCRETIONARY:
            for item in obligations:
                if needed > cash + capacity and item[0].kind == kind:
                    eligible.remove(item)
                    declined.append(item[0].transaction_id)
                    needed -= item[0].amount_int
        distressed = needed > cash + capacity
        entries = () if distressed else tuple(eligible)
        draw = 0 if distressed else max(0, needed - cash)
        if draw:
            entries = (
                (self._make("sys:draw:" + batch.id, batch.occurred_at, "draw", draw), None),
                *entries,
            )
        balances, shares = self._prepare(entries)
        record = self._context() | {
            "type": "PAYMENT",
            "batch_id": batch.id,
            "occurred_at": stamp(batch.occurred_at),
            "journal_offset": len(self._entries),
            "facility": facility.record() if facility else None,
            "cash_before": cash,
            "debt_before": debt,
            "capacity": capacity,
            "floor": batch.floor,
            "over_limit": bool(facility and debt > facility.limit),
            "obligations": [entry.record() for entry, _ in obligations],
            "declined": declined,
            "unfunded": [entry.transaction_id for entry, _ in eligible] if distressed else [],
            "posted": [entry.transaction_id for entry, _ in entries],
            "draw": draw,
            "cash_after": balances["cash"],
            "debt_after": -balances["debt"],
            "shortfall": max(0, needed - cash - capacity),
            "status": "UNFUNDED" if distressed else "SETTLED",
        }
        return _Payment(entries, balances, shares, canonical_json(record), distressed)

    def _settle(self, batch, payment):
        self._batch_ids.add(batch.id)
        self._commit(payment.entries, payment.balances, payment.shares)
        self._records.append((FINANCING, payment.receipt))
        self._last = batch.occurred_at
        self._distressed = payment.distressed

    def pay(self, batch):
        payment = self._payment(batch)
        self._settle(batch, payment)
        self._events.append(batch)
        return strict_json(payment.receipt)

    def close(self):
        self._open()
        balances, income, _ = _economic(self._start_balances, self._entries)
        tax = rounding_ratio(max(income["pretax_income"], 0) * 21, 100)
        remaining = tax - balances["tax"]
        if remaining < 0:
            raise LedgerError("Posted tax exceeds the reference tax policy")
        batch = payment = None
        additions = ()
        now = self.period.closing_time
        if remaining > 0:
            tax_entry = self._make("sys:tax:" + self.period.id, now, "tax_payment", remaining)
            batch = PaymentBatch("sys:tax:" + self.period.id, now, (tax_entry,))
            payment = self._payment(batch, system=True)
            if payment.distressed:
                self._settle(batch, payment)
                self._events.append("close")
                return None
            additions = payment.entries
        economic = (*self._entries, *additions)
        balances, income, flows = _economic(self._start_balances, economic)
        closing = tuple(
            (
                self._make(
                    f"sys:close:{self.period.id}:{account}",
                    now,
                    "close:" + account,
                    abs(balances[account]),
                ),
                None,
            )
            for account in TEMPORARY
            if balances[account]
        )
        final, shares = self._prepare((*additions, *closing))
        permanent = {key: final[key] for key in PERMANENT}
        if any(final[key] for key in TEMPORARY):
            raise LedgerError("Temporary accounts did not close")
        if sum(final.values()) != 0:
            raise LedgerError("Closing accounts do not sum to zero")
        shares_days = self._start_shares * self.period.days
        for _, share in economic:
            if share is not None:
                days = (self.period.end - share.effective_at.date()).days
                shares_days += days * (share.quantity if share.kind == "issue" else -share.quantity)
        statement = _statement(
            self._start_balances,
            permanent,
            income,
            flows,
            self._start_shares,
            shares,
            shares_days,
            self.period.days,
        )
        amounts = Counter()
        for row, _ in economic:
            amounts[row.kind] += row.amount_int
        if (
            permanent["retained"]
            != self._start_balances["retained"] - income["net_income"] + amounts["dividend"]
            or permanent["contributed"] != self._start_balances["contributed"] - amounts["issue"]
            or permanent["treasury"] != self._start_balances["treasury"] + amounts["repurchase"]
        ):
            raise LedgerError("Equity account movements do not reconcile")
        journal = [entry.record() for entry, _ in (*economic, *closing)]
        seal = digest(b"".join(canonical_json(row) + b"\n" for row in journal))
        state = self._context() | {
            "signed_balances": permanent,
            "outstanding_shares": shares,
            "transaction_sha256": seal,
        }
        closing_id = digest(canonical_json(state))
        statement |= self._context() | {
            "closed_at": stamp(now),
            "transaction_sha256": seal,
            "closing_sha256": closing_id,
            "status": "CLOSED",
            "liquidity": "SETTLED",
            "facility_condition": "OVER_LIMIT"
            if self._facility and permanent["debt"] < -self._facility.limit
            else "WITHIN_LIMIT"
            if self._facility
            else "NO_FACILITY",
        }
        if payment is not None:
            self._settle(batch, payment)
        self._commit(closing, final, shares)
        self._last = now
        self._closed = True
        for name in (*PERMANENT, *TEMPORARY):
            self._record(
                CLOSE,
                self._context()
                | {
                    "account": name,
                    "opening_int": self._start_balances[name],
                    "signed_movement_int": final[name] - self._start_balances[name],
                    "closing_int": final[name],
                    "transaction_sha256": seal,
                    "closing_sha256": closing_id,
                },
            )
        self._record(STATEMENT, statement)
        self._events.append("close")
        return strict_json(canonical_json(statement))

    def begin(self, quarter):
        if self._distressed or not self._closed or type(quarter) is not FiscalQuarter:
            raise LedgerError("Continuation requires a completed fiscal quarter")
        if quarter.start != self.period.end:
            raise LedgerError("Fiscal quarters must be consecutive")
        self._enter_period(quarter)
        self._events.append(quarter)

    @classmethod
    def replay(cls, world, issuer, opening, period, facility, commands):
        ledger = cls(world, issuer, opening, period, facility)
        for command in commands:
            if command == "close":
                ledger.close()
            elif type(command) is FiscalQuarter:
                ledger.begin(command)
            elif type(command) is Facility:
                ledger.update_facility(command)
            elif type(command) is PaymentBatch:
                ledger.pay(command)
            else:
                ledger.post(command)
        return ledger
