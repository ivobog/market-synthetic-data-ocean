"""Deterministic reference inputs and adversarial receipts for 04A."""

from copy import deepcopy
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sdo.finance import Facility, FiscalQuarter, Ledger, Opening, PaymentBatch, ShareOrder
from sdo.finance.ledger import CLOSE, FINANCING, JOURNAL, OPENING, SHARES, STATEMENT

FIRST = FiscalQuarter.from_start(date(2024, 1, 1))
WORLD = "world:SYNFINANCE"
ISSUER = "issuer:SYN000001"


def at(offset=0, quarter=FIRST):
    return datetime.combine(quarter.start + timedelta(days=offset), datetime.min.time(), UTC)


def ledger(issuer=ISSUER, opening=None, facility=True):
    opening = opening or Opening.reference()
    facility = Facility.reference(opening, at()) if facility else None
    return Ledger(WORLD, issuer, opening, FIRST, facility)


def share(book, id="issue-1", *, offset=31, kind="issue", qty=1, price="2.50"):
    when = at(offset, book.period)
    return ShareOrder(
        book.world,
        book.issuer,
        id,
        "tx:" + id,
        when,
        book.period,
        kind,
        qty,
        Decimal(price),
        when - timedelta(seconds=1),
        "fixture:" + id,
    )


def trade(book, kind, value, offset=1):
    period = book.period
    book.post(book.entry(f"{period.id}:{kind}", at(offset, period), kind, value))


def reference_period(book, *, sale=30000, collected=27000, capex=1200, actions=False):
    for kind, amount in (
        ("sale", sale),
        ("collection", collected),
        ("purchase", 18000),
        ("cost_of_sales", 18000),
        ("supplier_payment", 17000),
        ("operating_payment", 6000),
        ("depreciation", 1000),
        ("capex", capex),
        ("interest_payment", 250),
    ):
        trade(book, kind, amount)
    if actions:
        book.post(share(book))
        book.post(share(book, "repurchase-1", offset=60, kind="repurchase", price="3.50"))
        trade(book, "dividend", 100, 61)
    return book.close()


def scheduled(book, batch, cash, *, floor=0, offset=1):
    when = at(offset, book.period)
    return book.pay(
        PaymentBatch(
            batch, when, (book.entry(batch + ":operating", when, "operating_payment", cash),), floor
        )
    )


def canonical_mutation_control():
    book = ledger()
    reference_period(book, actions=True)
    book.begin(FiscalQuarter.from_start(FIRST.end))
    reference_period(book)
    return list(book.records())


def _row(items, table, predicate=lambda row: True):
    return next(row for path, row in items if path == table and predicate(row))


def _increase(mapping, *keys):
    for key in keys:
        mapping[key] += 1


R7 = (
    ("cfo", lambda items: _increase(_row(items, STATEMENT)["cash_flow"], "cfo")),
    ("fcf", lambda items: _increase(_row(items, STATEMENT)["cash_flow"], "fcf")),
    ("equity", lambda items: _increase(_row(items, STATEMENT)["balance"], "equity")),
    ("shares", lambda items: _increase(_row(items, STATEMENT)["shares"], "outstanding")),
    ("eps", lambda items: _increase(_row(items, STATEMENT), "eps")),
    ("ebitda", lambda items: _increase(_row(items, STATEMENT)["income"], "ebitda")),
    (
        "balanced-assets-and-equity",
        lambda items: _increase(_row(items, STATEMENT)["balance"], "assets", "equity"),
    ),
    ("journal-amount", lambda items: _increase(_row(items, JOURNAL), "amount_int")),
    ("closing-cash", lambda items: _increase(_row(items, STATEMENT)["balance"], "cash")),
)


def _balanced_carry(items):
    balances = _row(items, OPENING, lambda row: row["period"] != FIRST.id)["signed_balances"]
    balances["cash"] += 1
    balances["retained"] -= 1


FOCUSED = (
    ("classification", lambda items: _row(items, JOURNAL).update(tag="FINANCING")),
    ("currency", lambda items: _row(items, JOURNAL).update(currency="EUR")),
    ("scale", lambda items: _row(items, JOURNAL).update(scale=1)),
    ("boolean", lambda items: _row(items, JOURNAL).update(amount_int=True)),
    (
        "debit-credit",
        lambda items: _row(items, JOURNAL).update(debit="revenue", credit="receivables"),
    ),
    ("negative-amount", lambda items: _row(items, JOURNAL).update(amount_int=-1)),
    ("duplicate", lambda items: items.insert(2, deepcopy(items[1]))),
    ("fiscal-time", lambda items: _row(items, JOURNAL).update(occurred_at="2023-12-31T00:00:00Z")),
    (
        "temporary-closing",
        lambda items: _increase(
            _row(items, JOURNAL, lambda row: row["kind"] == "close:revenue"), "amount_int"
        ),
    ),
    ("account-close", lambda items: _increase(_row(items, CLOSE), "closing_int")),
    ("carry-forward", _balanced_carry),
    ("weighted-support", lambda items: _increase(_row(items, STATEMENT)["shares"], "share_days")),
    (
        "price-lineage",
        lambda items: _row(items, SHARES).update(price_known_at="2025-01-01T00:00:00Z"),
    ),
)


def funding_control():
    book = ledger()
    scheduled(book, "mandatory", 27000, floor=2000)
    book.close()
    return list(book.records())


def distressed_control():
    book = ledger()
    trade(book, "sale", 15000, 0)
    book.update_facility(Facility(9000, at(1), "disclosed_annual_revenue", "fixture:reduction"))
    scheduled(book, "mandatory", 20001, offset=2)
    return list(book.records())


def focused_financing():
    return (
        (
            "unposted-funding",
            funding_control,
            lambda items: items.remove(
                (JOURNAL, _row(items, JOURNAL, lambda r: r["kind"] == "draw"))
            ),
        ),
        (
            "facility-limit",
            funding_control,
            lambda items: _row(items, FINANCING)["facility"].update(limit=10000),
        ),
        (
            "unapproved-draw",
            funding_control,
            lambda items: items.remove((FINANCING, _row(items, FINANCING))),
        ),
        (
            "false-completion",
            distressed_control,
            lambda items: items.append(
                (STATEMENT, deepcopy(_row(canonical_mutation_control(), STATEMENT)))
            ),
        ),
    )


def workload(listings, quarters):
    for number in range(1, listings + 1):
        book = ledger(f"issuer:SYN{number:06}")
        for n in range(quarters):
            if n:
                book.begin(FiscalQuarter.from_start(book.period.end))
            reference_period(book)
        yield book
