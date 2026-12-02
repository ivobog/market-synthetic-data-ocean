# F0 reference market

The SDO-03C Python API generates an offline fictional USD market with one modeled listing per issuer and fixed sector membership. It uses the [approved mathematical reference](SDO_MATHEMATICAL_REFERENCE.md) sections 2, 3 and 5 and the [foundation](FOUNDATION.md).

## Run the fictional example

After `uv sync --locked`, run the following Python code from the checkout. The [small input fixture](../tests/fixtures/f0_example.json) is the reproducible example. It uses a public demonstration seed rather than a verification seed.

```python
from pathlib import Path
from sdo.market import MarketConfig, canonical_line, iter_native

cfg = MarketConfig.from_json(Path("tests/fixtures/f0_example.json").read_bytes())
for table, record in iter_native(cfg, include_warmup=True):
    if table == "native/market_bars.jsonl":
        print(canonical_line(record).decode("utf-8"), end="")
```

`iter_native` emits pairs of relative table name and record in bounded generation blocks. To publish a small evaluator-side history, obtain a `RunIdentity` using `cfg.run_identity(generator_revision=..., dependency_lock_sha256=...)` and pass it with `cfg` and a local parent directory to `publish_small_history`. Optional contributions are behind `private_factors=True` and are stored in a separate private table. The caller assigns an opaque fictional `world_id` independent of the seed. The seed and private run digest do not enter observable rows.

## Model and clocks

The default scales are 0.010 market, 0.007 sector and 0.017 issuer, with unit loadings, daily log drift 0.0002 and initial close 100 USD. Set `f0.issuer_defaults.daily_log_drift` to zero and `mode` to `returns` for the return-only control. The optional `f0.initial_uniform` uses the separately keyed uniform range 20–125 USD. Explicit per-issuer overrides may set finite signed factor loadings, finite drift and nonnegative residual scale. The scientific architect accepted the reference range volatility as the per-issuer model-implied unconditional daily F0 standard deviation. It is the Euclidean norm of the scaled market loading, scaled sector loading and issuer residual scale. For the default this is `sqrt(0.000438)`. Volume uses 100,000 shares and round-half-to-even within the nonnegative signed 64-bit domain.

The scientific architect accepted the indexing convention that places the mathematical t=0 close quote at calendar index −W. Calendar index zero is the observed origin. With W warm-up sessions, the first return and complete bar are at −W+1 when in range. Warm-up includes the initial quote session, so W>0 supplies W−1 complete warm-up bars and H complete observed bars per listing. A future requirement for 273 complete warm-up bars therefore requires at least 274 warm-up calendar sessions. With W=0 and H>0 the quote is at index zero and there are H−1 complete observed bars. The first complete return is always the first bar's return. An export window only selects payload rows and includes any previous session referenced by its first bar. No initial volume or OHLC is fabricated.

The log-close state advances additively. Its exponential reconciles to prior close times the exponentiated log return using relative tolerance 1e-10 with zero absolute tolerance. Checkpoint restoration uses the same tolerance to compare the stored close to the exponential of the stored log-close. Both prices must be finite and strictly positive. Overnight and intraday add to the total. Complete bars and initial quotes become available at the respective session close in UTC. Basis `synthetic_unadjusted_usd_v1` identifies the price-only reference. Corrupt states and nonrepresentable prices or volumes fail explicitly. The model leaves the observed volume of the initial quote unavailable.

## Streams and continuation

`MarketEngine` owns one generator per semantic key and consumes a fixed schedule at every return transition. The model namespace comes from the configuration.

| Component | Entity identity | Purpose | Draw per transition |
| --- | --- | --- | --- |
| market | `market:F0` | innovation | One standard normal shared across the world |
| sector | sector ID | innovation | One standard normal shared across the sector |
| issuer | issuer ID | innovation | One standard normal per issuer |
| listing | listing ID | gap, volume | One independent standard normal from each named stream |
| listing | listing ID | upper-range, lower-range | One independent unit uniform from each named stream |

The `initial-price` listing stream makes one bounded uniform draw before the first transition only when selected. Return-only mode uses the first three rows. Issuer randomness is independent of listing presentation symbols and order, and export consumes no draws. In the observed tests, chunking with the same schedule preserved exact scientific rows. `engine.checkpoint()` at a block boundary retains the current cursor, latest close and log close, configuration binding and actual PCG64 states. `MarketEngine.restore(cfg, checkpoint)` continues the same configuration in the recorded stream environment.

Native JSONL uses chronological sessions and sorted listing IDs within each session. Universe rows are sorted by entity ID. Active listings span the configured F0 path. This API stops at daily bars and their private contributions. It provides no executable intraday path, indicators, portfolios, financial disclosures or TVIE adapter.
