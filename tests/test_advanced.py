import json
import math
import subprocess
import sys
from hashlib import sha256

import numpy as np
import pytest
from test_f0_helpers import config

from sdo.market import MarketEngine, MarketError, canonical_line, iter_native, validate_bar
from sdo.market.advanced import (
    ASYMMETRIC,
    REGIME_KEY,
    REGIME_SCALES,
    STRESS_PROBABILITY,
    SYMMETRIC,
    T_BOUND,
    VarianceRecurrence,
    bounded_standard_uniform,
    bounded_student_t,
    next_regime,
)
from sdo.market.records import BARS, QUOTES, VOLATILITY, block_records


def advanced(model="F4-R", *, base=None, cap="default", scaling=None, change=None, **kwargs):
    def request(data):
        data["experiment"]["model"].update(id=model, namespace="test-advanced-v1")
        options = data["advanced"] = {"base": base or {}}
        if cap != "default":
            options["cap_multiplier"] = cap
        if scaling is not None:
            options["regime_scaling"] = scaling
        if change is not None:
            change(data)

    return config(
        mode=kwargs.pop("mode", "bars" if model == "F4-R" else "returns"), change=request, **kwargs
    )


def test_t7_fixed_transform_and_normalization():
    scipy = pytest.importorskip("scipy")
    from scipy.integrate import quad
    from scipy.stats import t

    raw_cutoff = 8 * math.sqrt(7 / 5)
    theoretical = 2 * quad(lambda x: (5 / 7) * x**2 * t.pdf(x, 7), 0, raw_cutoff, epsabs=1e-13)[
        0
    ] + 128 * t.sf(raw_cutoff, 7)
    assert scipy.__version__
    assert theoretical == pytest.approx(0.9991600979968667, abs=1e-13, rel=0)
    assert theoretical / (8 / T_BOUND) ** 2 == pytest.approx(1, abs=2e-13, rel=0)


def test_bounded_innovation_boundaries_and_symmetry():
    threshold = 8 / math.sqrt(5 / 7)
    draws = np.array([0.0, 1.0, threshold, threshold + 1000])
    pos = bounded_student_t(draws)
    np.testing.assert_array_equal(pos, -bounded_student_t(-draws))
    assert pos[0] == 0 and pos[2] == pos[3] == T_BOUND > 8
    assert pos[1] == pytest.approx(math.sqrt(5 / 7 / 0.9991600979968667))
    with pytest.raises(MarketError, match="Nonfinite"):
        bounded_student_t(np.array([np.inf]))
    # A scaled symmetric uniform has E[z]=0 and E[z²]=amplitude²/3.
    lo, middle, hi = bounded_standard_uniform(np.array([0.0, 0.5, 1.0]))
    assert lo == -hi and middle == 0 and hi < 4
    assert hi**2 / 3 == pytest.approx(1)


def test_hand_cap_boundary_asymmetry_repeated_activation_and_recovery():
    recurrence = VarianceRecurrence(0.25, 0.5, 0.25)

    def apply(state, shock):
        return recurrence.step(np.array([state]), np.array([shock]), 1.0, 3.0)

    assert apply(2.0, 0.0) == (2.0, 2.0, False)
    assert apply(2.0, 2.0) == (3.0, 3.0, False)
    assert apply(2.0, -2.0) == (4.0, 3.0, True)
    assert apply(3.0, -2.0) == (4.5, 3.0, True)
    assert apply(3.0, 0.0) == (2.5, 2.5, False)
    with pytest.raises(MarketError, match="before capping"):
        apply(2.0, 1e300)
    for coeff in ((-1.0, 0.5, 0.1), (0.5, 0.5, 0.0), (0.1, 0.7, float("nan"))):
        with pytest.raises(MarketError):
            VarianceRecurrence(*coeff)


@pytest.mark.parametrize("recurrence", [SYMMETRIC, ASYMMETRIC])
def test_uncapped_fixed_residuals_against_arch(recurrence):
    pytest.importorskip("arch")
    from arch.univariate import GARCH

    residual = np.tile([0.015, -0.015, 0.0, -0.042, 0.091, -0.001], 12)
    v = 0.02**2
    omega = 0.04 * v
    order = int(recurrence.gamma != 0)
    coefficients = [omega, recurrence.alpha]
    if order:
        coefficients.append(recurrence.gamma)
    coefficients.append(recurrence.beta)
    expected = np.empty_like(residual)
    GARCH(p=1, o=order, q=1).compute_variance(
        np.array(coefficients), residual, expected, v, np.tile([1e-30, 1e10], (len(residual), 1))
    )
    actual = np.empty_like(expected)
    actual[0] = v
    for t in range(1, len(actual)):
        actual[t] = recurrence.candidate(actual[t - 1], residual[t - 1], omega)
    np.testing.assert_allclose(actual, expected, atol=1e-12, rtol=1e-10)


def test_regime_transition_boundaries_and_stationary_reference(monkeypatch):
    assert next_regime(0, np.nextafter(0.985, 0)) == 0
    assert next_regime(0, 0.985) == 1
    assert next_regime(1, np.nextafter(0.1, 0)) == 0
    assert next_regime(1, 0.1) == 1
    p = np.array([[0.985, 0.015], [0.10, 0.90]])
    quiet, stress = np.linalg.matrix_power(p, 2000)[0]
    assert stress == pytest.approx(STRESS_PROBABILITY, abs=1e-12)
    assert 1 / p[0, 1] == pytest.approx(66.66666666666667)
    assert 1 / p[1, 0] == pytest.approx(10)
    np.testing.assert_allclose(np.array([quiet, stress]) @ REGIME_SCALES**2, np.ones(3))

    engines = [MarketEngine(advanced(horizon=4, scaling=value)) for value in (True, False)]
    for engine in engines:

        def draws(key, method, count):
            if key == REGIME_KEY:
                return np.array([0.985, 0.1, 0.09, 0.0])
            return np.full(count, 0.25)

        monkeypatch.setattr(engine, "_draw", draws)
    scaled, plain = [engine.advance(4) for engine in engines]
    truth = scaled.advanced
    np.testing.assert_array_equal(truth.regime, [0, 1, 1, 0])
    np.testing.assert_array_equal(truth.latent, plain.advanced.latent)
    np.testing.assert_array_equal(truth.next_variance, plain.advanced.next_variance)
    np.testing.assert_array_equal(
        scaled.market_factor, plain.market_factor * REGIME_SCALES[truth.regime, 0]
    )
    m, s, e = REGIME_SCALES[0]
    expected_range = math.sqrt((0.010 * m) ** 2 + (0.007 * s) ** 2 + (0.017 * e) ** 2)
    np.testing.assert_allclose(truth.range_volatility[:, 0], expected_range)
    bar = scaled.bars[0]
    expected_gap = 0.25 * scaled.log_returns[:, 0] + 0.002 * math.sqrt(3) * (-0.5)
    np.testing.assert_allclose(bar.open, 100 * np.exp(expected_gap))
    np.testing.assert_allclose(
        bar.high, np.maximum(bar.open, bar.close) * math.exp(0.25 * expected_range * 0.25)
    )


def test_extreme_shocks_remain_capped_and_stress_prices_qualify(monkeypatch):
    engine = MarketEngine(advanced(horizon=250, cap=9))
    monkeypatch.setattr(
        engine,
        "_draw",
        lambda key, method, count: np.full(
            count, 0.999 if key == REGIME_KEY else (-30 if method == "standard_t" else 0.5)
        ),
    )
    block = engine.advance(250)
    truth = block.advanced
    assert truth.regime[-1] == 1 and truth.cap_active[:, 10:].all()
    nominal = np.array([0.010**2, 0.007**2, 0.007**2, *([0.017**2] * 3)])
    np.testing.assert_allclose(truth.next_variance[:, -1], 9 * nominal)
    assert np.all(truth.candidate[:, -1] > 9 * nominal)
    assert min(block.bars[-1].low) > 0


@pytest.mark.parametrize(
    ("base", "message"),
    [
        ({"sigma_market": 0}, "nominal variance"),
        ({"sigma_market": 1e155}, "nominal variance"),
        ({"initial_close": 1e-300, "issuer_defaults": {"daily_log_drift": -75}}, "Price overflow"),
        ({"initial_close": 1e300, "issuer_defaults": {"daily_log_drift": 75}}, "Price overflow"),
        ({"initial_close": 1e-300, "issuer_defaults": {"beta_market": 1e308}}, "Price overflow"),
    ],
)
def test_advanced_price_and_latent_domains(base, message, monkeypatch):
    with pytest.raises(MarketError, match=message):
        engine = MarketEngine(advanced(horizon=1, base=base))
        monkeypatch.setattr(engine, "_draw", lambda key, method, count: np.full(count, 0.9))
        engine.advance(1)


def test_reject_unqualified_model_modes_and_caps():
    for model in ("F1", "F2", "F3", "F4", "F6"):
        with pytest.raises(MarketError, match="compounded"):
            advanced(model, mode="bars")
    for model, cap in (("F4", 25), ("F6", 25), ("F4-R", None), ("F1", 0.5)):
        with pytest.raises(MarketError, match="cap|bounded"):
            advanced(model, cap=cap)


def payload(cfg, chunk=32, private=True):
    return list(iter_native(cfg, include_warmup=True, private_factors=private, chunk_size=chunk))


@pytest.mark.parametrize("model", ["F1", "F2", "F3", "F4", "F4-R", "F6"])
def test_advanced_prefix_repeat_and_chunking(model):
    original = payload(advanced(model, horizon=30), 4)
    middle = payload(advanced(model, horizon=60), 11)
    longest = payload(advanced(model, horizon=250), 53)
    assert original == payload(advanced(model, horizon=30), 1)
    assert original == [r for r in middle if r[1].get("session_index", -1) < 30]
    assert middle == [r for r in longest if r[1].get("session_index", -1) < 60]


def test_advanced_native_context_reordering_insertion_and_window():
    cfg = advanced()
    original = payload(cfg)

    def reordered(data):
        data["experiment"]["universe"].reverse()

    def inserted(data):
        rows = data["experiment"]["universe"]
        sector = next(r for r in rows if r["kind"] == "sector")
        issuer = next(r for r in rows if r["kind"] == "issuer")
        listing = next(r for r in rows if r["kind"] == "listing")
        rows.extend(
            [
                sector | {"entity_id": "sector:AAA"},
                issuer | {"entity_id": "issuer:SYN000000"},
                listing
                | {
                    "entity_id": "listing:SYN000000:XNYS",
                    "issuer_id": "issuer:SYN000000",
                    "symbol": "SYN000000",
                    "sector_id": "sector:AAA",
                },
            ]
        )

    def window(data):
        data["experiment"]["export_window"] = {"start": 4, "stop": 9}

    assert original == payload(advanced(change=reordered))
    extended = payload(advanced(change=inserted))
    kept = [
        (table, row)
        for table, row in extended
        if row.get("entity_id") != "sector:AAA"
        and all("SYN000000" not in str(value) for value in row.values())
    ]
    assert original == kept
    core = payload(cfg, private=False)
    assert core == [(table, row) for table, row in original if table.startswith("native/")]
    assert not any(
        {"market_regime", "variance", "latent_shock", "cap_active"} & row.keys() for _, row in core
    )
    assert sum(t == QUOTES for t, _ in core) == 3
    assert VOLATILITY in {t for t, _ in original}
    t, sample = next((t, row) for t, row in core if t == BARS)
    validate_bar(sample, MarketEngine(cfg), sample["session_index"], sample["listing_id"])
    exported = list(iter_native(advanced(change=window), private_factors=True))
    assert [
        r for r in original if r[0] in {BARS, VOLATILITY} and 4 <= r[1]["session_index"] < 9
    ] == [r for r in exported if r[0] in {BARS, VOLATILITY}]


@pytest.mark.parametrize("model", ["F1", "F2", "F3", "F4", "F4-R", "F6"])
def test_advanced_checkpoint_resume_and_bad_state(model):
    cfg = advanced(model)
    engine = MarketEngine(cfg)
    engine.advance(5)
    stable = engine.checkpoint()
    resumed = MarketEngine.restore(cfg, stable)
    assert resumed.checkpoint() == stable

    def rest(instance, size):
        return [r for b in instance.blocks(size) for r in block_records(instance, b, True, True)]

    assert rest(engine, 4) == rest(resumed, 1)
    with pytest.raises(MarketError, match="configuration mismatch"):
        MarketEngine.restore(advanced(model, horizon=19), stable)
    raw = json.loads(stable)
    raw.pop("integrity_sha256")
    raw["advanced"]["state"][0] = -1.0 if model != "F6" else 1e9
    compromised = raw | {"integrity_sha256": sha256(canonical_line(raw)[:-1]).hexdigest()}
    with pytest.raises(MarketError, match="variance"):
        MarketEngine.restore(cfg, canonical_line(compromised))


@pytest.mark.parametrize(
    ("model", "component", "invalid_variance"),
    [
        ("F4", 0, 4e-8),
        ("F4-R", 0, 4e-8),
        ("F4-R", -1, 1e-5),
        ("F4-R", 0, 0.0026),
    ],
    ids=["uncapped-below-omega", "capped-below-omega", "issuer-below-omega", "above-cap"],
)
def test_checkpoint_rejects_resealed_variance_outside_component_bounds(
    model, component, invalid_variance
):
    cfg = advanced(model)
    engine = MarketEngine(cfg)
    engine.advance(1)
    raw = json.loads(engine.checkpoint())
    raw.pop("integrity_sha256")
    raw["advanced"]["state"][component] = invalid_variance
    compromised = raw | {"integrity_sha256": sha256(canonical_line(raw)[:-1]).hexdigest()}
    with pytest.raises(MarketError, match="Checkpoint variance outside its domain"):
        MarketEngine.restore(cfg, canonical_line(compromised))


def test_f4r_checkpoint_continues_in_a_fresh_process(tmp_path):
    cfg = advanced(horizon=25)
    engine = MarketEngine(cfg)
    engine.advance(13)
    path = tmp_path / "checkpoint"
    path.write_bytes(engine.checkpoint())
    request = tmp_path / "config"
    request.write_bytes(cfg.canonical_bytes())
    script = """
from hashlib import sha256
from pathlib import Path
from sys import argv
from sdo.market import MarketConfig, MarketEngine, canonical_line
from sdo.market.records import block_records
config, checkpoint = (Path(p).read_bytes() for p in argv[1:])
engine = MarketEngine.restore(MarketConfig.from_json(config), checkpoint)
print(sha256(b''.join(canonical_line(r) for b in engine.blocks(1)
                     for _, r in block_records(engine, b, True, True))).hexdigest())
"""
    actual = subprocess.check_output(
        [sys.executable, "-c", script, str(request), str(path)], cwd=tmp_path, text=True
    ).strip()
    expected = sha256(
        b"".join(
            canonical_line(r)
            for block in engine.blocks(5)
            for _, r in block_records(engine, block, True, True)
        )
    ).hexdigest()
    assert actual == expected
