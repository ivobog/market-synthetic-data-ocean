"""Opt-in Hypothesis checks for exact accounting arithmetic and replay."""

from decimal import ROUND_HALF_EVEN, Decimal
from fractions import Fraction

import pytest
from finance_cases import FIRST, ISSUER, WORLD, at, ledger, share

pytest.importorskip("hypothesis")

from hypothesis import given, settings
from hypothesis import strategies as st

from sdo.finance import Facility, Ledger, Opening
from sdo.finance.model import rounding_ratio
from sdo.finance.oracle import audit_company


@settings(max_examples=50)
@given(quantity=st.integers(1, 10000), mills=st.integers(1000, 500000))
def test_exact_share_postings_against_decimal(quantity, mills):
    def independent_round(value):
        return int(value.to_integral_value(rounding=ROUND_HALF_EVEN))

    expected = independent_round(Decimal(quantity) * Decimal(mills) / Decimal(1000))
    assert rounding_ratio(quantity * mills, 1000) == expected
    book = ledger()
    order = share(book, qty=quantity, price=str(Decimal(mills) / 1000))
    book.post(order)
    result = book.close()
    assert result["balance"]["contributed"] - 40000 == expected
    assert Fraction(result["shares"]["share_days"], FIRST.days) == Fraction(
        910000 + 60 * quantity, 91
    )
    assert audit_company(book.records())["share_actions"] == 1


@settings(max_examples=40)
@given(sale=st.integers(1, 40000), collection=st.integers(0, 10000), expense=st.integers(0, 12000))
def test_journal_prefix_and_independent_cfo(sale, collection, expense):
    book = ledger()
    for kind, amount in (
        ("sale", sale),
        ("collection", collection),
        ("operating_payment", expense),
    ):
        book.post(book.entry(kind, at(1), kind, amount))
    opening = Opening.reference()
    clone = Ledger.replay(
        WORLD, ISSUER, opening, FIRST, Facility.reference(opening, at()), book.history
    )
    report = book.close()
    fiscal_tax = int(
        (Decimal(max(0, sale - expense)) * Decimal(".21")).to_integral_value(
            rounding=ROUND_HALF_EVEN
        )
    )
    assert report["cash_flow"]["cfo"] == collection - expense - fiscal_tax
    assert report == clone.close()
    assert tuple(book.canonical_records()) == tuple(clone.canonical_records())
    assert audit_company(book.records())["completed"] == 1
