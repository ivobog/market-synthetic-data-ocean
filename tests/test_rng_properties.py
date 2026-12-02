"""Run the in-scope draw-schedule properties with the optional verification extra."""

import numpy as np
import pytest

from sdo.rng import MAX_SEED, SemanticKey, SemanticStream

hypothesis = pytest.importorskip("hypothesis")
settings = hypothesis.settings
given = hypothesis.given
st = hypothesis.strategies
qualified = settings(max_examples=50, derandomize=True, database=None, deadline=None)
seeds = st.integers(0, MAX_SEED)


def stream(seed, *, category="issuer", entity="issuer:SYN000001", purpose="innovation"):
    return SemanticStream(SemanticKey(seed, "fictional-lab", category, entity, purpose))


@qualified
@given(seeds)
def test_repeat_and_fixed_horizon_prefix(seed):
    a = stream(seed).generator.standard_normal(30)
    b = stream(seed).generator.standard_normal(60)
    c = stream(seed).generator.standard_normal(250)
    assert np.array_equal(a, stream(seed).generator.standard_normal(30))
    assert np.array_equal(a, b[:30])
    assert np.array_equal(b, c[:60])


@qualified
@given(seeds, st.permutations(["issuer:SYN1", "issuer:SYN2", "issuer:SYN3"]))
def test_independent_keys_entity_reordering_and_unrelated_insertion(seed, reordered):
    original_ids = ["issuer:SYN1", "issuer:SYN2", "issuer:SYN3"]
    original = {e: stream(seed, entity=e).generator.random(6) for e in original_ids}
    extended = {
        e: stream(seed, entity=e).generator.random(6)
        for e in [*reordered[:1], "issuer:SYN8", *reordered[1:]]
    }
    assert all(np.array_equal(original[e], extended[e]) for e in original_ids)
    variants = [
        stream(seed, category="sector", entity="issuer:SYN1"),
        stream(seed, purpose="volume", entity="issuer:SYN1"),
        stream(seed, entity="issuer:SYN2"),
    ]
    assert all(not np.array_equal(g.generator.random(6), original["issuer:SYN1"]) for g in variants)


@qualified
@given(seeds, st.integers(1, 249))
def test_resumed_and_fixed_chunk_draw_schedules(seed, split):
    for method in ("standard_normal", "random"):
        running = stream(seed)
        first = getattr(running.generator, method)(split)
        checkpoint = running.checkpoint(cursor=split)
        resumed, cursor = SemanticStream.restore(
            SemanticKey(seed, "fictional-lab", "issuer", "issuer:SYN000001", "innovation"),
            checkpoint,
            expected_cursor=split,
        )
        assert cursor == split
        tail = getattr(resumed.generator, method)(250 - split)
        assert np.array_equal(tail, getattr(running.generator, method)(250 - split))
        assert np.array_equal(
            np.concatenate([first, tail]), getattr(stream(seed).generator, method)(250)
        )
