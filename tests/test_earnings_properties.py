"""Finite signed response-mass properties under the optional verification environment."""

import math

import pytest

hypothesis = pytest.importorskip("hypothesis")

from hypothesis import given, settings  # noqa: E402
from hypothesis import strategies as st  # noqa: E402

from sdo.earnings.model import kernel  # noqa: E402


@settings(max_examples=30, deadline=None, derandomize=True)
@given(
    st.floats(min_value=-0.08, max_value=0.08, allow_nan=False),
    st.sampled_from((0.2, 0.45, 0.85, 1.0, 1.5)),
    st.sampled_from((10, 15)),
    st.integers(min_value=1, max_value=60),
)
def test_signed_mass_and_partial_tail(mass, fraction, half, prefix):
    weights = kernel(half)
    generated = [mass * fraction] + [(1 - fraction) * mass * value for value in weights]
    independent = [math.exp(-math.log(2) * lag / half) for lag in range(60)]
    total = sum(independent)
    partial = fraction * mass + (1 - fraction) * mass * sum(independent[:prefix]) / total
    assert math.fsum(generated) == pytest.approx(mass, abs=1e-12)
    assert math.fsum(generated[: prefix + 1]) == pytest.approx(partial, abs=1e-12)
