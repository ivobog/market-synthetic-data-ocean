"""Integrated advanced RNG schedule and checkpoint properties."""

import pytest

hypothesis = pytest.importorskip("hypothesis")

from test_advanced import advanced, payload  # noqa: E402

from sdo.market import MarketEngine  # noqa: E402
from sdo.market.records import block_records  # noqa: E402


@hypothesis.settings(max_examples=12, derandomize=True, database=None, deadline=None)
@hypothesis.given(
    hypothesis.strategies.integers(0, 2**128 - 1),
    hypothesis.strategies.integers(3, 10),
    hypothesis.strategies.integers(1, 5),
    hypothesis.strategies.sampled_from([9, 25, 100]),
)
def test_bounded_paths_and_resume_are_chunk_invariant(seed, horizon, chunk, cap):
    cfg = advanced(seed=seed, horizon=horizon, cap=cap)
    assert payload(cfg, 1) == payload(cfg, chunk)
    engine = MarketEngine(cfg)
    first = engine.advance(2)
    resumed = MarketEngine.restore(cfg, engine.checkpoint())
    exact = list(block_records(engine, first, True, True))
    for block in resumed.blocks(chunk):
        exact.extend(block_records(resumed, block, True, True))
    assert exact == [r for r in payload(cfg, 1) if r[1].get("session_index", -1) >= 0]
