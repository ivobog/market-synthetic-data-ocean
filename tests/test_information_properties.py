"""Optional property check for the strictly earlier analyst panel."""

from datetime import UTC, date, datetime, timedelta

import pytest

pytest.importorskip("hypothesis")

from hypothesis import given, settings
from hypothesis import strategies as st

from sdo.information.contracts import Forecast
from sdo.information.estimates import consensus


@settings(max_examples=30)
@given(st.lists(st.integers(-100, 100), min_size=1, max_size=8))
def test_equal_clock_never_changes_strict_frozen_consensus(mills):
    world, issuer = "world:SYNPROPERTY", "issuer:SYN01"
    target = date(2020, 1, 1)
    cutoff = datetime(2020, 4, 10, tzinfo=UTC)

    def populate(i, amount, clock, vintage):
        return Forecast(
            world,
            issuer,
            f"analyst{i}",
            target,
            vintage,
            clock,
            clock,
            30000,
            amount * 10,
            amount / 1000,
            10000,
            ("fixture:shares",),
        )

    before = tuple(
        populate(i, n, cutoff - timedelta(microseconds=1), "before") for i, n in enumerate(mills)
    )
    equal = tuple(populate(i, n + 10, cutoff, "equal") for i, n in enumerate(mills))
    left = consensus(before, issuer, target, cutoff, "basic_eps", strict=True)
    right = consensus((*equal, *reversed(before)), issuer, target, cutoff, "basic_eps", strict=True)
    assert left == right
