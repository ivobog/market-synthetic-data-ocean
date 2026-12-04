from collections import defaultdict
from copy import deepcopy
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from fractions import Fraction

import numpy as np
import pytest
from finance_cases import reference_period
from technical_case import config

from sdo._contracts import canonical_json
from sdo.calendar import Session
from sdo.finance import FiscalQuarter, Ledger, LedgerError, Opening
from sdo.finance.economics import (
    AnnualRevenue,
    CompanyHistory,
    Economy,
    Innovation,
    quarterly_innovation,
)
from sdo.finance.history import (
    CompanyInput,
    HistoryRequest,
    iter_history_records,
    publish_histories,
)
from sdo.finance.ledger import JOURNAL
from sdo.finance.observations import (
    ClosingQuote,
    DisclosedQuarter,
    DistressNotice,
    KnownShares,
    compile_financial,
)
from sdo.finance.oracle import audit_company
from sdo.finance.qualification import audit_history, audit_observations
from sdo.public_data import public_path
from sdo.technical.inputs import PriceFrame
from sdo.technical.portfolios import Portfolios

WORLD = "world:SYNTECH"
ISSUER = "issuer:SYN000001"
SECTOR = "sector:XLK"
JAN = date(2024, 1, 1)
EPOCH = datetime(2024, 1, 1, tzinfo=UTC)
MODEL = Economy(1772, WORLD, JAN)


def test_company_history_prefix_order_insertion_and_replay():
    target = CompanyInput(ISSUER, SECTOR)
    other = CompanyInput("issuer:SYN000002", "sector:XLF")
    direct = CompanyHistory(MODEL, ISSUER, SECTOR)
    full = direct.advance(24)
    split = next(HistoryRequest(MODEL, (target,)).generate())
    assert split.results == full[:12]
    restored = CompanyHistory.restore(MODEL, ISSUER, SECTOR, split.checkpoint())
    assert restored.advance(12) == full[12:]
    assert tuple(restored.ledger.canonical_records()) == tuple(direct.ledger.canonical_records())
    assert audit_company(restored.ledger.records())["completed"] == 24
    reordered = HistoryRequest(MODEL, (other, target))
    assert reordered.canonical == HistoryRequest(MODEL, (target, other)).canonical
    assert next(reordered.generate()).results == split.results


def test_late_signal_independent_of_planned_revenue_and_shared_date_keys():
    model = replace(MODEL, macro_sd=0.01, sector_sd=0.012)
    left, right = (
        CompanyHistory(model, ISSUER, SECTOR),
        CompanyHistory(model, "issuer:SYN2", SECTOR),
    )
    first = quarterly_innovation(model, ISSUER, SECTOR, left.period)
    second = quarterly_innovation(model, right.issuer, SECTOR, right.period)
    assert (first.macro, first.sector) == (second.macro, second.sector)
    assert first.revenue != second.revenue and first.late != second.late
    plan = left.plan(first)
    changed = left.plan(replace(first, late=first.late + 0.01))
    assert plan.planned_revenue == changed.planned_revenue
    assert plan.realized_revenue != changed.realized_revenue


def test_future_annual_revenue_changes_no_earlier_financing():
    with pytest.raises(LedgerError, match="before fiscal year end"):
        AnnualRevenue(ISSUER, 2024, 1, EPOCH, "future:bad")
    disclosed = AnnualRevenue(ISSUER, 2024, 1, datetime(2025, 2, 1, tzinfo=UTC), "fixture:annual")
    low = CompanyHistory(MODEL, ISSUER, SECTOR, (disclosed,))
    high = CompanyHistory(MODEL, ISSUER, SECTOR, (replace(disclosed, revenue=900000),))
    assert low.advance(4) == high.advance(4)
    assert low.checkpoint() == high.checkpoint()
    low.advance(1)
    high.advance(1)
    rows = [
        [r for _, r in history.ledger.records() if r.get("type") == "FACILITY_UPDATE"]
        for history in (low, high)
    ]
    assert [row[0]["facility"]["annual_revenue"] for row in rows] == [1, 900000]
    assert rows[0][0]["occurred_at"] == "2025-02-01T00:00:00Z"


def test_sealed_private_reuse_preserves_exact_records_and_rejects_changes(tmp_path):
    request = HistoryRequest(MODEL, (CompanyInput(ISSUER, SECTOR),), 4)
    revision, lock = "a" * 40, "b" * 64
    path = publish_histories(tmp_path, request, revision, lock)
    ((key, records),) = iter_history_records(path, request, revision, lock)
    assert key == (WORLD, ISSUER)
    assert all(not public_path(name) for name, _ in records)
    assert (
        sum(
            row.get("status") == "CLOSED"
            for name, row in records
            if name == "truth/company/quarter.jsonl"
        )
        == 4
    )
    baseline = tuple((name, canonical_json(row)) for name, row in records)
    assert baseline == tuple(
        (name, canonical_json(row))
        for _, rec in iter_history_records(path, request, revision, lock)
        for name, row in rec
    )
    from sdo.artifacts import ArtifactError

    with pytest.raises(ArtifactError):
        next(iter_history_records(path, request, revision, "c" * 64))
    with pytest.raises(ArtifactError):
        next(iter_history_records(path, replace(request, quarters=5), revision, lock))


@pytest.fixture(scope="module")
def statements():
    first = FiscalQuarter.from_start(JAN)
    book = Ledger(WORLD, ISSUER, Opening.reference(), first)
    results = []
    for index in range(9):
        if index:
            book.begin(FiscalQuarter.from_start(book.period.end))
        result = reference_period(book, sale=30000 + index * 1200, actions=(index == 5))
        results.append((book.period, result))
    journal = defaultdict(list)
    for name, row in book.records():
        if name == JOURNAL:
            journal[row["period"]].append(row)
    return tuple(
        DisclosedQuarter.bind(
            result,
            journal[period.id],
            datetime.combine(period.end + timedelta(days=1), datetime.min.time(), UTC),
            f"fixture:report:{period.id}",
        )
        for period, result in results
    )


AT = datetime(2026, 4, 5, tzinfo=UTC)


def test_exact_ttm_annual_eps_and_latest_stock_sources(statements):
    rows = compile_financial(WORLD, ISSUER, AT, statements)
    current = [item.statement for item in statements[-4:]]
    sum_ni = sum(row["income"]["net_income"] for row in current)
    sum_days = sum(row["shares"]["period_days"] for row in current)
    share_days = sum(row["shares"]["share_days"] for row in current)
    expected_eps = Fraction(sum_ni * sum_days, share_days)
    assert rows["basic_eps_ttm"]["exact_ratio"] == [
        expected_eps.numerator,
        expected_eps.denominator,
    ]
    assert rows["revenue_ttm"]["value"] == 4 * 30000 + (5 + 6 + 7 + 8) * 1200
    assert rows["revenue_fy0"]["value"] == 4 * 30000 + (4 + 5 + 6 + 7) * 1200
    assert rows["revenue_fy0"]["fiscal_year"] == 2025
    assert rows["debt"]["value"] == current[-1]["balance"]["debt"]
    assert rows["dividends_ttm"]["value"] == 100
    assert rows["dividend_outflow_ttm"]["value"] == -100
    assert rows["revenue_growth_ttm_yoy"]["value"] > 0


def test_future_quarters_and_missing_middle_are_causally_distinct(statements):
    asof = datetime(2026, 3, 31, tzinfo=UTC)
    assert compile_financial(WORLD, ISSUER, asof, statements) == compile_financial(
        WORLD, ISSUER, asof, statements[:-1]
    )
    with_gap = compile_financial(WORLD, ISSUER, AT, statements[:6] + statements[7:])
    assert with_gap["revenue_ttm"]["status"] == "MISSING"
    assert with_gap["revenue_fy0"]["fiscal_year"] == 2024
    assert with_gap["cash"]["status"] == "AVAILABLE"
    with pytest.raises(LedgerError, match="Duplicate"):
        compile_financial(WORLD, ISSUER, AT, (*statements, statements[-1]))


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("currency", "EUR"),
        ("scale", 1),
        ("basis", "different"),
        ("period", "wrong"),
        ("eps_ratio", [0, 1]),
    ],
)
def test_invalid_report_basis_units_fiscal_assignment_and_weighting(statements, key, value):
    with pytest.raises(LedgerError):
        replace(statements[-1], payload=canonical_json(statements[-1].statement | {key: value}))


def quote_fixture():
    listing = config(n=1).listings[0]
    day = date(2026, 4, 2)
    session = Session(
        "XNYS",
        100,
        day,
        datetime(2026, 4, 2, 13, 30, tzinfo=UTC),
        datetime(2026, 4, 2, 20, tzinfo=UTC),
        False,
        "fixture",
    )
    return ClosingQuote(WORLD, listing, session, "12.34", session.close_utc, "fixture:close")


def test_valuation_uses_known_outstanding_shares_not_weighted_eps_support(statements):
    quote = quote_fixture()
    known = KnownShares(WORLD, ISSUER, 23000, EPOCH, EPOCH, "fixture:initial:shares")
    future = replace(known, amount=90000, available_at=AT + timedelta(days=1))
    rows = compile_financial(WORLD, ISSUER, AT, statements, quote=quote, shares=(known, future))
    assert rows == compile_financial(WORLD, ISSUER, AT, statements, quote=quote, shares=(known,))
    assert rows["market_cap"]["value"] == 283820
    assert rows["enterprise_value"]["value"] == 283820 + rows["net_debt"]["value"]
    assert rows["earnings_yield"]["value"] == rows["net_income_ttm"]["value"] / 283820
    assert rows["dividend_yield"]["value"] == 100 / 283820
    assert known.benchmark_input(quote.listing, quote.session).shares == 23_000_000
    with pytest.raises(LedgerError, match="before the open"):
        replace(known, available_at=quote.session.open_utc).benchmark_input(
            quote.listing, quote.session
        )
    assert (
        compile_financial(WORLD, ISSUER, AT, statements, quote=quote, shares=(future,))[
            "market_cap"
        ]["value"]
        is None
    )


def test_distress_masks_stale_report_only_when_explicitly_known(statements):
    event = DistressNotice(WORLD, ISSUER, AT - timedelta(hours=1), AT, "fixture:distress")
    assert (
        compile_financial(WORLD, ISSUER, AT - timedelta(minutes=1), statements, distress=event)[
            "revenue_ttm"
        ]["status"]
        == "AVAILABLE"
    )
    assert (
        compile_financial(WORLD, ISSUER, AT, statements, distress=event)["revenue_ttm"][
            "reason_code"
        ]
        == "TERMINAL_DISTRESS"
    )


def test_independent_plans_and_valuation_detect_mutations(statements):
    from sdo.finance.history import QUARTER_TABLE, history_records

    history = CompanyHistory(MODEL, ISSUER, SECTOR)
    history.advance(12)
    item = CompanyInput(ISSUER, SECTOR)
    evidence = tuple(history_records(history))
    assert audit_history(evidence, item)["closed"] == 12
    changed = deepcopy(evidence)
    period = next(row for kind, row in changed if kind == QUARTER_TABLE)
    period["plan"]["purchases"] += 1
    with pytest.raises(LedgerError, match="planned purchases"):
        audit_history(changed, item)

    quote = quote_fixture()
    known = KnownShares(WORLD, ISSUER, 23000, EPOCH, EPOCH, "fixture:initial:shares")
    rows = compile_financial(WORLD, ISSUER, AT, statements, quote=quote, shares=(known,))
    assert audit_observations(rows, statements, AT, quote=quote, shares=(known,)) >= 60
    for field, mutate in (
        ("market_cap", lambda row: row.update(value=row["value"] * 1000)),
        (
            "revenue_ttm",
            lambda row: row.update(value=4 * statements[-1].statement["income"]["revenue"]),
        ),
        ("basic_eps_ttm", lambda row: row.update(exact_ratio=[1, 1])),
        ("net_margin_ttm", lambda row: row.update(unit="USD_thousands")),
    ):
        altered = deepcopy(rows)
        mutate(altered[field])
        with pytest.raises(LedgerError, match=field):
            audit_observations(altered, statements, AT, quote=quote, shares=(known,))


def test_negative_earnings_yield_and_growth_mask():
    from sdo.finance import Facility

    first = FiscalQuarter.from_start(JAN)
    opening = Opening.reference()
    book = Ledger(WORLD, ISSUER, opening, first, Facility.reference(opening, EPOCH))
    dated = []
    for index in range(8):
        if index:
            book.begin(FiscalQuarter.from_start(book.period.end))
        expenses = dict(sale=20000, collected=20000) if index >= 4 else {}
        dated.append((book.period, reference_period(book, **expenses)))
    journal = defaultdict(list)
    for name, row in book.records():
        if name == JOURNAL:
            journal[row["period"]].append(row)
    reports = tuple(
        DisclosedQuarter.bind(
            statement,
            journal[period.id],
            datetime.combine(period.end, datetime.min.time(), UTC),
            f"fixture:loss:{period.id}",
        )
        for period, statement in dated
    )
    quote = quote_fixture()
    share = KnownShares(WORLD, ISSUER, 10000, EPOCH, EPOCH, "fixture:share:constant")
    rows = compile_financial(WORLD, ISSUER, AT, reports, quote=quote, shares=(share,))
    assert rows["earnings_yield"]["value"] < 0
    assert rows["basic_eps_growth_ttm_yoy"]["reason_code"] == "DENOMINATOR_DOMAIN"
    assert rows["basic_eps_change_ttm_yoy"]["value"] < 0
    assert rows["dividend_payout_ttm"]["value"] is None
    assert audit_observations(rows, reports, AT, quote=quote, shares=(share,)) >= 60


def test_terminal_company_replay_remains_terminal(monkeypatch):
    from sdo.finance import economics
    from sdo.finance.history import history_records

    monkeypatch.setattr(
        economics, "quarterly_innovation", lambda *_: Innovation(2.0, 0, -1, 1, 0, 0, 0)
    )
    constrained = AnnualRevenue(ISSUER, 2023, 0, EPOCH, "fixture:zero:facility")
    history = CompanyHistory(MODEL, ISSUER, SECTOR, (constrained,))
    first, second = history.advance(2)
    assert first.status == "DISTRESSED" and first.statement is None and second.status == "CENSORED"
    restored = CompanyHistory.restore(MODEL, ISSUER, SECTOR, history.checkpoint(), (constrained,))
    assert restored.advance(2) == history.advance(2)
    assert len([row for name, row in restored.ledger.records() if name == JOURNAL]) == 5
    audited = audit_history(
        tuple(history_records(restored)), CompanyInput(ISSUER, SECTOR, (constrained,))
    )
    assert audited["distressed"] == 1 and audited["censored"] == 3


def test_accounting_shares_reconcile_iwm_previous_close_rank():
    case = config(n=11, sessions=2)
    start, current = case.calendar().at(-1), case.calendar().at(0)
    quotes = np.arange(11, 22, dtype=float)
    previous = PriceFrame(
        np.tile(quotes, (5, 1)).T, ("AVAILABLE",) * 11, (None,) * 11, (start.close_utc,) * 11
    )
    close = PriceFrame(
        np.tile(quotes[::-1], (5, 1)).T,
        ("AVAILABLE",) * 11,
        (None,) * 11,
        (current.close_utc,) * 11,
    )
    count = {}
    when = datetime(2020, 1, 1, tzinfo=UTC)
    for listing in case.listings:
        history = CompanyHistory(
            replace(MODEL, origin=when.date()), listing.issuer_id, listing.sector_id
        )
        known = KnownShares(
            WORLD,
            listing.issuer_id,
            history.opening.shares,
            when,
            when,
            f"fixture:opening:{listing.issuer_id}",
        )
        count[listing.entity_id] = known.benchmark_input(listing, current)
    engine = Portfolios(WORLD, case.listings, (), count, start, previous)
    _, _, _, memberships = engine.step(current, start, close)
    issuer_ids = [listing.entity_id for listing in case.listings]
    expected = sorted(
        issuer_ids, key=lambda uid: (int(quotes[issuer_ids.index(uid)]) * count[uid].shares, uid)
    )[:4]
    found = {row["listing_id"] for row in memberships if row["portfolio_id"] == "fund:IWM"}
    assert found == set(expected)
