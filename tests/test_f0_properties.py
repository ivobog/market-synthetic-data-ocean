"""Optional semantic schedules exercised through the full reference bar engine."""

import pytest

hypothesis = pytest.importorskip("hypothesis")

from test_f0_helpers import config  # noqa: E402

from sdo.market import iter_native  # noqa: E402


@hypothesis.settings(max_examples=15, derandomize=True, database=None, deadline=None)
@hypothesis.given(
    hypothesis.strategies.integers(0, 2**128 - 1),
    hypothesis.strategies.integers(2, 12),
    hypothesis.strategies.integers(1, 5),
)
def test_scientific_history_identical_across_chunk_sizes(seed, horizon, chunk_size):
    cfg = config(seed=seed, horizon=horizon)
    first = iter_native(cfg, private_factors=True, chunk_size=1)
    second = iter_native(cfg, private_factors=True, chunk_size=chunk_size)
    assert list(first) == list(second)
