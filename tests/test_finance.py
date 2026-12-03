from copy import deepcopy
from datetime import date
from decimal import Decimal

import pytest
from finance_cases import (
    FIRST,
    FOCUSED,
    ISSUER,
    R7,
    WORLD,
    at,
    canonical_mutation_control,
    distressed_control,
    focused_financing,
    ledger,
    reference_period,
    scheduled,
    share,
    trade,
    workload,
)

from sdo.artifacts import ArtifactError, StreamPublication, verify_artifact
from sdo.finance import (
    Facility,
    FiscalQuarter,
    JournalEntry,
    Ledger,
    LedgerError,
    Opening,
    PaymentBatch,
)
from sdo.finance.artifacts import audit_artifact, publish_ledgers
from sdo.finance.ledger import CLOSE, FINANCING, JOURNAL, OPENING, STATEMENT
from sdo.finance.model import decimal_price, rounding_ratio
from sdo.finance.oracle import audit_company
from sdo.identity import RunIdentity
from sdo.public_data import public_path, verify_public

LINEAGE = RunIdentity("a" * 64, "b" * 40, "c" * 64)


def verify(book):
    return audit_company(book.records(), expected_opening=Opening.reference())


def test_hand_reference_statement_exact():
    book = ledger()
    result = reference_period(book)
    expected = {
        "income": {
            "revenue": 30000,
            "cogs": 18000,
            "gross_profit": 12000,
            "cash_operating_expenses": 6000,
            "ebitda": 6000,
            "depreciation": 1000,
            "ebit": 5000,
            "interest": 250,
            "pretax_income": 4750,
            "income_tax": 998,
            "net_income": 3752,
        },
        "balance": {
            "cash": 21552,
            "receivables": 13000,
            "inventory": 8000,
            "net_ppe": 40200,
            "payables": 9000,
            "debt": 20000,
            "contributed": 40000,
            "retained": 13752,
            "treasury": 0,
            "assets": 82752,
            "liabilities": 29000,
            "equity": 53752,
        },
        "cash_flow": {"cfo": 2752, "cfi": -1200, "cff": 0, "capex": 1200, "fcf": 1552},
        "shares": {
            "opening": 10000,
            "outstanding": 10000,
            "share_days": 910000,
            "period_days": 91,
            "weighted_average": 10000.0,
        },
        "eps": 0.3752,
        "eps_ratio": [469, 1250],
    }
    for key, value in expected.items():
        assert result[key] == value
    assert verify(book) == {
        "periods": 1,
        "transactions": 16,
        "share_actions": 0,
        "completed": 1,
        "distressed": 0,
        "open": 0,
    }
    for table, row in book.records():
        if table == CLOSE and row["account"] in {"cogs", "revenue", "tax"}:
            assert row["closing_int"] == 0
        if table == JOURNAL:
            assert JournalEntry.from_record(row).record() == row


@pytest.mark.parametrize(
    ("args", "check"),
    [
        (
            {"sale": 10000, "collected": 7000},
            lambda s: s["income"]["net_income"] < 0 and s["income"]["income_tax"] == 0,
        ),
        ({"collected": 19000}, lambda s: s["income"]["net_income"] > 0 > s["cash_flow"]["cfo"]),
        (
            {"capex": 8000},
            lambda s: (
                s["income"]["net_income"] > 0 and s["cash_flow"]["cfo"] > 0 > s["cash_flow"]["fcf"]
            ),
        ),
    ],
)
def test_profit_and_cash_are_independent(args, check):
    book = ledger()
    assert check(reference_period(book, **args))
    assert verify(book)["completed"] == 1


def test_negative_equity_has_balanced_financials_and_independent_liquidity():
    book = ledger()
    receipt = scheduled(book, "operations", 60000)
    assert receipt["status"] == "SETTLED" and receipt["draw"] == 40000
    report = book.close()
    assert report["balance"]["retained"] == -50000
    assert report["balance"]["equity"] == -10000
    assert report["economic_equity"] == "NONPOSITIVE_EQUITY" and report["liquidity"] == "SETTLED"
    assert verify(book)["completed"] == 1


def test_facility_discretionary_declines_in_declared_order():
    book = ledger()
    when = at(1)
    book.update_facility(Facility(11000, when, "disclosed_annual_revenue", "fixture:annual"))
    receipt = book.pay(
        PaymentBatch(
            "priorities",
            when,
            (
                book.entry("capex", when, "capex", 900),
                book.entry("dividend", when, "dividend", 500),
                share(book, "retire", offset=1, kind="repurchase", qty=100, price="10"),
                book.entry("mandatory", when, "operating_payment", 20000),
            ),
            1000,
        )
    )
    assert receipt["declined"] == ["tx:retire", "dividend"]
    assert receipt["posted"] == ["sys:draw:priorities", "capex", "mandatory"]
    assert receipt["draw"] == 1900 and receipt["cash_after"] == 1000
    assert book.outstanding_shares == 10000
    assert book.close()["cash_flow"]["cfi"] == -900
    assert verify(book)["completed"] == 1


def test_credit_exhaustion_and_explicit_distress_preserve_valid_postings():
    book = ledger()
    book.update_facility(Facility(10000, at(), "disclosed_annual_revenue", "fixture:limit"))
    receipt = scheduled(book, "last-cash", 20000)
    assert receipt["status"] == "SETTLED" and receipt["draw"] == receipt["capacity"] == 0
    assert book.balances["cash"] == 0
    exhausted = scheduled(book, "unfunded", 1, offset=2)
    assert exhausted["unfunded"] == ["unfunded:operating"] and exhausted["shortfall"] == 1
    assert (
        exhausted["status"] == "UNFUNDED" and exhausted["posted"] == [] and exhausted["draw"] == 0
    )
    assert book.distressed and book.balances["opex"] == 20000
    for operation in (
        book.close,
        lambda: trade(book, "sale", 100),
        lambda: book.begin(FiscalQuarter.from_start(FIRST.end)),
    ):
        with pytest.raises(LedgerError):
            operation()
    assert verify(book)["distressed"] == 1
    assert all(table != STATEMENT for table, _ in book.records())


def test_reduced_facility_does_not_trigger_refinancing_or_wipe_debt():
    book = ledger()
    book.update_facility(Facility(9000, at(), "disclosed_annual_revenue", "fixture:cut"))
    receipt = scheduled(book, "paid", 100)
    assert receipt["over_limit"] and receipt["capacity"] == 0
    assert receipt["draw"] == 0 and receipt["debt_before"] == receipt["debt_after"] == 20000
    assert book.close()["facility_condition"] == "OVER_LIMIT"
    assert verify(book)["completed"] == 1


def test_tax_at_close_can_distress_and_suppresses_complete_statement():
    book = ledger(facility=False)
    trade(book, "sale", 30000)
    trade(book, "capex", 20000)
    assert book.close() is None
    assert book.distressed
    receipt = next(row for table, row in book.records() if table == FINANCING)
    assert receipt["shortfall"] == 6300
    assert receipt["obligations"][0]["kind"] == "tax_payment"
    assert verify(book)["distressed"] == 1


def test_share_days_monetary_exactness_and_dividends():
    book = ledger()
    statement = reference_period(book, actions=True)
    assert statement["shares"]["share_days"] == 910029
    assert statement["shares"]["outstanding"] == 10000
    assert statement["cash_flow"]["cff"] == -102
    assert statement["balance"]["contributed"] == 40002
    assert statement["balance"]["treasury"] == 4
    assert statement["balance"]["retained"] == 13652
    assert verify(book)["share_actions"] == 2
    book.begin(FiscalQuarter.from_start(FIRST.end))
    book.post(share(book, "day-one", offset=0))
    result = book.close()
    assert result["shares"]["share_days"] == result["shares"]["period_days"] * 10001
    assert verify(book)["completed"] == 2


def test_rounding_exact_inputs_and_atomic_rejected_share_or_payment():
    assert [rounding_ratio(n, 2) for n in (1, 3, 5, 7)] == [0, 2, 2, 4]
    for number in (True, float("inf"), Decimal("NaN"), Decimal("Infinity"), 2.5):
        with pytest.raises(LedgerError):
            decimal_price(number)
    book = ledger()
    original = list(book.canonical_records())
    with pytest.raises(LedgerError, match="outstanding shares"):
        book.post(share(book, offset=0, kind="repurchase", qty=10000))
    with pytest.raises(LedgerError, match="payables"):
        when = at(1)
        book.pay(
            PaymentBatch(
                "invalid",
                when,
                (
                    book.entry("first", when, "operating_payment", 5),
                    book.entry("second", when, "supplier_payment", 8001),
                ),
            )
        )
    assert list(book.canonical_records()) == original
    assert book.balances["cash"] == 20000 and book.outstanding_shares == 10000
    good = share(book, offset=0, price="2.500000000001")
    assert good.amount == 3
    book.post(good)
    with pytest.raises(LedgerError, match="Duplicate"):
        book.post(good)


def test_invalid_times_credit_lineage_opening_and_account_domains():
    from dataclasses import replace

    book = ledger()
    invalid_accounts = dict(Opening.reference().accounts)
    invalid_accounts["cash"] += 1
    with pytest.raises(LedgerError, match="Unbalanced"):
        Opening.from_balances(invalid_accounts, 10000, 30000)
    with pytest.raises(LedgerError, match="opening"):
        Ledger(
            WORLD,
            ISSUER,
            Opening.reference(),
            FIRST,
            Facility(120000, at(1), "disclosed_annual_revenue", "fixture:not-known"),
        )
    with pytest.raises(LedgerError, match="future"):
        replace(share(book), price_known_at=at(32))
    with pytest.raises(LedgerError, match="fiscal quarter"):
        replace(share(book), effective_at=at(91))
    with pytest.raises(LedgerError, match="fiscal quarter"):
        book.entry("end", at(91), "sale", 1)
    with pytest.raises(LedgerError, match="Expected USD"):
        replace(book.entry("usd", at(), "sale", 1), scale=True)
    with pytest.raises(LedgerError, match="posting amount"):
        book.entry("bool", at(), "sale", True)
    for kind, amount in (
        ("collection", 10001),
        ("cost_of_sales", 8001),
        ("depreciation", 40001),
        ("repayment", 20001),
        ("capex", 20001),
        ("draw", 1),
    ):
        with pytest.raises(LedgerError):
            book.post(book.entry(kind, at(), kind, amount))
    trade(book, "sale", 0, 1)
    with pytest.raises(LedgerError, match="Duplicate"):
        trade(book, "sale", 1, 1)
    with pytest.raises(LedgerError, match="chronological"):
        trade(book, "collection", 1, 0)
    book.close()
    with pytest.raises(LedgerError, match="closed"):
        book.close()
    with pytest.raises(LedgerError, match="consecutive"):
        book.begin(FiscalQuarter.from_start(date(2024, 7, 1)))


def test_replay_and_issuer_order_canonical_equality():
    book = ledger()
    reference_period(book, actions=True)
    old = tuple(book.canonical_records())
    second = FiscalQuarter.from_start(FIRST.end)
    book.begin(second)
    book.post(book.entry("prior-sale", at(1, second), "sale", 1000))
    opening = Opening.reference()
    facility = Facility.reference(opening, at())
    restored = Ledger.replay(WORLD, ISSUER, opening, FIRST, facility, book.history)
    reference_period(restored, sale=29000)
    reference_period(book, sale=29000)
    assert tuple(book.canonical_records()) == tuple(restored.canonical_records())
    assert tuple(book.canonical_records())[: len(old)] == old
    verify(book)
    order = ["issuer:SYN000009", ISSUER, "issuer:SYN000007"]
    histories = []
    for requests in (order, reversed(order), [ISSUER]):
        by_issuer = {}
        for identity in requests:
            subject = ledger(identity)
            reference_period(subject)
            by_issuer[identity] = tuple(subject.canonical_records())
        histories.append(by_issuer[ISSUER])
    assert histories[0] == histories[1] == histories[2]
    distressed = ledger(facility=False)
    scheduled(distressed, "stop", 21000)
    recovered = Ledger.replay(WORLD, ISSUER, opening, FIRST, None, distressed.history)
    assert recovered.distressed
    assert list(recovered.canonical_records()) == list(distressed.canonical_records())


@pytest.fixture(scope="module")
def native_control():
    rows = canonical_mutation_control()
    assert audit_company(rows)["completed"] == 2
    return rows


@pytest.mark.parametrize(
    ("name", "mutate"), (*R7, *FOCUSED), ids=[key for key, _ in (*R7, *FOCUSED)]
)
def test_independent_accounting_mutations(native_control, name, mutate):
    rows = deepcopy(native_control)
    mutate(rows)
    with pytest.raises(LedgerError):
        audit_company(rows)


@pytest.mark.parametrize(
    ("name", "control", "mutate"),
    focused_financing(),
    ids=[key for key, _, _ in focused_financing()],
)
def test_independent_financing_mutations(name, control, mutate):
    rows = control()
    assert audit_company(rows)["periods"] == 1
    mutate(rows)
    with pytest.raises(LedgerError):
        audit_company(rows)


@pytest.mark.parametrize(
    ("kind", "account", "tag"),
    [("supplier_payment", "payables", "OPERATING"), ("repayment", "debt", "FINANCING")],
)
def test_unfunded_obligation_must_be_feasible_for_its_noncash_account(kind, account, tag):
    control = distressed_control()
    assert audit_company(control) == {
        "periods": 1,
        "transactions": 1,
        "share_actions": 0,
        "completed": 0,
        "distressed": 1,
        "open": 0,
    }
    altered = deepcopy(control)
    (receipt,) = [row for table, row in altered if table == FINANCING and row["type"] == "PAYMENT"]
    (obligation,) = receipt["obligations"]
    assert obligation["amount_int"] == 20001 and receipt["shortfall"] == 1
    obligation.update(kind=kind, debit=account, tag=tag)
    reason = f"scheduled payment noncash account balance for {account}"
    with pytest.raises(LedgerError, match=reason):
        audit_company(altered)


def test_unfunded_supplier_payments_use_payables_at_offset_and_accumulate_within_batch():
    book = ledger(facility=False)
    trade(book, "purchase", 3000)
    when = at(2)
    receipt = book.pay(
        PaymentBatch(
            "unfunded",
            when,
            (
                book.entry("first", when, "supplier_payment", 10000),
                book.entry("second", when, "operating_payment", 10001),
            ),
        )
    )
    assert receipt["journal_offset"] == receipt["shortfall"] == 1
    assert receipt["status"] == "UNFUNDED"
    control = list(book.records())
    assert audit_company(control)["distressed"] == 1
    altered = deepcopy(control)
    (payment,) = [row for table, row in altered if table == FINANCING]
    payment["obligations"][1].update(kind="supplier_payment", debit="payables")
    assert all(op["amount_int"] <= 11000 for op in payment["obligations"])
    with pytest.raises(LedgerError, match="scheduled payment noncash account balance for payables"):
        audit_company(altered)


def test_native_artifact_roundtrip_tamper_nonoverwrite_and_public_boundary(tmp_path):
    path = publish_ledgers(tmp_path, LINEAGE, workload(2, 2))
    assert audit_artifact(path)["completed"] == 4
    assert all(
        entry.path.startswith("truth/finance/") and not public_path(entry.path)
        for entry in verify_artifact(path).files
    )
    assert not (path / "public").exists()
    with pytest.raises(ArtifactError):
        verify_public(path)
    with pytest.raises(ArtifactError, match="already exists"):
        publish_ledgers(tmp_path, LINEAGE, workload(2, 2))
    (path / STATEMENT).write_bytes((path / STATEMENT).read_bytes() + b"\n")
    with pytest.raises(ArtifactError):
        audit_artifact(path)
    identity = RunIdentity("d" * 64, "b" * 40, "c" * 64)
    with StreamPublication(tmp_path, identity) as partial:
        partial.append(OPENING, b"partial")
    with pytest.raises(ArtifactError):
        audit_artifact(partial.stage)
