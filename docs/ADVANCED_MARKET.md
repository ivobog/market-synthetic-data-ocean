# Advanced fictional market models

These models share F0's fixed-origin calendar, stable entities and bounded blocks. F0 remains the permanent Gaussian reference with its original JSON, streams and schema-1 checkpoint. The advanced profiles use schema-2 checkpoints and version-1 calculation IDs. F4-R is the candidate for daily OHLCV. F1–F4 and F6 are available in return-only mode.

| Model ID | Innovation | State | Regime |
| --- | --- | --- | --- |
| F1 | Standard normal | GARCH (.09, .87, 0) | None |
| F2 | Normalized winsorized t7 | GARCH (.09, .87, 0) | None |
| F3 | Normalized winsorized t7 | GJR (.06, .87, .06) | None |
| F4 | Normalized winsorized t7 | Uncapped GJR | Independent Markov scaling |
| F4-R | Normalized winsorized t7 | GJR capped at 25v by default | Independent Markov scaling, optionally disabled |
| F6 | Standard normal | R3 log-SV | None |

GARCH/GJR begins at nominal variance v = sigma², with omega = .04v. F1/F2/F3 have optional matched return-only caps. A cap must be a finite multiplier ≥1 and the recurrence must produce a finite positive uncapped candidate before applying the cap. An activation is a candidate strictly above the cap. The gamma term tests the sign of the unscaled latent shock. Nominal variance specifies scale and initialization. Cap sensitivity changes the state distribution.

F6 starts its log-variance at the R3 corrected log mean and uses the documented .96/.18/−.55 settings. `log-sv-shock-v1` is an independent standard normal stream for each factor. All other advanced model innovation streams use the usual stable market/sector/issuer keys and purpose `innovation` with transformation selected by model version. Input domains require each stochastic component's variance to be positive and representable. Uncapped and log-SV controls remain return-only.

## Generate a history

```python
from pathlib import Path
from sdo.market import MarketConfig, canonical_line, iter_native

cfg = MarketConfig.from_json(Path("tests/fixtures/f4r_example.json").read_bytes())
for table, row in iter_native(cfg, include_warmup=True):
    if table == "native/market_bars.jsonl":
        print(canonical_line(row).decode("utf-8"), end="")
```

The experiment model has `id`, `version` (string `"1"`) and caller-chosen semantic `namespace`. Advanced options live under `advanced`, with optional `base` holding the same scale, loading, drift and initial quote fields as F0's `f0` object. Mode defaults to `returns` for advanced requests. Use `"mode":"bars"` only for the bounded F4-R candidate. `advanced.cap_multiplier` defaults to 25 for F4-R. Use 9 or 100 for the sensitivity variants and F4 for the uncapped comparison. With `"regime_scaling":false`, the same Markov path is still generated and recorded privately while latent outputs have unit scale.

With a common namespace and matching seed, the F0 and F1 Gaussian controls use common variates. All t7 variants use a common base schedule when their keys match. The paired F1 versus F2 distributions share world seeds; the underlying draws differ. At each step per factor, `Generator.standard_t(7, size=count)` produces one output innovation, which is multiplied by sqrt(5/7), winsorized at ±8 and divided by sqrt(0.9991600979968667). Support after normalization is ±8/sqrt(0.9991600979968667). Chunk and checkpoint tests exercise the actual variable-consumption transform on the locked NumPy version. [NumPy Student-t draws](https://numpy.org/doc/stable/reference/random/generated/numpy.random.Generator.standard_t.html)

## Timing, prices and evidence

The first generated return is quiet. Its regime determines its output multipliers, then one uniform on the separate `regime / market:F0 / quiet-stress-v1` stream determines the next session. At equality the next regime is stress. Transition probabilities are .015 quiet→stress and .10 stress→quiet. Expected quiet and stress durations are 66⅔ and 10 sessions. Starting quiet, stress probability at return transition k (zero-based) is pi × (1 − .885^k), with stationary pi=.015/.115. Each quiet/stress output scale is normalized using that stationary probability and the component's declared stress ratio. Scaling never enters recurrence feedback.

For F4-R, the accepted `sigma_ref` is the beginning-of-session conditional issuer standard deviation given the latent variances and the regime already selected for that session. Its squared value is the sum of h × squared regime scale × squared issuer loading across the market, sector and residual components, with unit residual loading. Component shocks are conditionally centered with independent innovations, which makes the sum the conditional variance. The realized return and next variance are excluded from this range input. F0 retains its accepted unconditional range reference.

The accepted independent gap and volume innovations each use a standardized bounded uniform `sqrt(3) * (2U - 1)` from a separate listing stream. This has zero mean, unit second moment and support within the advanced gap interval [−4, 4]. These illustrative observation distributions have no empirical calibration. F0 continues to use its Gaussian gap and volume innovations. Upper/lower range uniforms use the existing separate streams. Price recurrence, USD basis, UTC close availability, zero-absolute-tolerance reconciliation, integer volume and the initial quote at −W follow F0's contracts.

The normalized t support B, component cap c × v, finite fixed exposures and maximum regime scales bound each component shock by B × sqrt(c × v) × max(scale). The absolute return has an analogous finite bound R after including drift and all three loaded shocks. At finite horizon T, P0 exp(−TR) ≤ close ≤ P0 exp(TR) in exact arithmetic, so all finite real power moments exist. Bounded gap and range extensions add finite terms to the corresponding log-price bounds. The independently bounded volume noise and return term also give a mathematical upper bound on raw volume. Float64 prices and integer volume can still be unrepresentable. Such a path fails with its error and no clipping or replacement.

Native observable records carry pricing fields and model version. Regime, latent shocks, current/candidate/next conditional variance and cap activation appear only in the optional private volatility table. With private factors enabled, scaled factor contributions are also available to the evaluator. A checkpoint binds the configuration and calculation version, session cursor, actual semantic RNG state, regime for the next return, conditional variance (log state for F6), per-factor cap counts, and last prices when applicable. GARCH/GJR checkpoint restoration requires each variance to be at least its own omega and at most its configured cap when applicable. The log-SV state uses separate validation. See the [mathematical reference](SDO_MATHEMATICAL_REFERENCE.md) and [qualification plan](SDO_VALIDATION_SPECIFICATION.md).

## Accepted S06 policy

The independent review accepted S06 for the declared synthetic experiment and retained 25v as the F4-R engineering default. The 9v and 100v variants remain available for sensitivity analysis, and uncapped F4 remains a return-only research control. The evidence includes 903 activations in 50,960,000 observed component updates, with at least one activation in each of the 80 confirmatory worlds. Mean return variance was approximately 0.223% lower than the uncapped reference. The original world-level effects, protocols, results and provenance retain their original execution attribution. The result establishes neither a universal cap-frequency threshold nor empirical calibration. Full MARKET-RICH certification remains pending. [Decision amendment v1.0.1](SDO_DECISION_REGISTER.md#7-sdo-03d-decision-amendment-v101)

The original Windows benchmark measured a median checkpoint restoration time of approximately 6.48 seconds for 5,000 issuers × 30 sessions. This is a nonblocking performance observation.
