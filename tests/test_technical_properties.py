"""Properties for qualified portfolio math and the actual observation compiler."""

import numpy as np
import pytest

hypothesis = pytest.importorskip("hypothesis")

from sdo.technical.portfolios import portfolio_step  # noqa: E402


@hypothesis.settings(max_examples=35, derandomize=True, database=None)
@hypothesis.given(
    hypothesis.strategies.lists(
        hypothesis.strategies.tuples(
            hypothesis.strategies.integers(1, 1000), hypothesis.strategies.integers(1, 1000)
        ),
        min_size=1,
        max_size=20,
    )
)
def test_equal_weight_proxy_returns_match_the_independent_sum(pairs):
    prior = np.array([a for a, b in pairs])
    new = np.array([b for a, b in pairs])
    prices = np.stack((new, new, new, new), axis=1)
    nav, simple, aum = portfolio_step(100, prior, prices, np.full(len(prior), 1 / len(prior)))
    independent = sum(b / a for a, b in pairs) / len(pairs)
    assert nav[3] == pytest.approx(100 * independent)
    assert simple == pytest.approx(independent - 1)
    assert aum == pytest.approx(100_000_000 * independent)
