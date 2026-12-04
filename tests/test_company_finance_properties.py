"""Opt-in stochastic fiscal continuation checks."""

from dataclasses import replace

import pytest
from test_company_finance import ISSUER, MODEL, SECTOR

pytest.importorskip("hypothesis")

from hypothesis import given, settings
from hypothesis import strategies as st

from sdo.finance.economics import CompanyHistory


@given(seed=st.integers(0, 2**64), split=st.integers(1, 5))
@settings(max_examples=20, deadline=None)
def test_fiscal_batch_replay_property(seed, split):
    case = replace(MODEL, seed=seed)
    full = CompanyHistory(case, ISSUER, SECTOR)
    full.advance(6)
    prefix = CompanyHistory(case, ISSUER, SECTOR)
    prefix.advance(split)
    restored = CompanyHistory.restore(case, ISSUER, SECTOR, prefix.checkpoint())
    restored.advance(6 - split)
    assert restored.results == full.results
    assert restored.checkpoint() == full.checkpoint()
