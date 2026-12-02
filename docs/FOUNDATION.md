# SDO-03B foundation

The Python library resolves a private experiment configuration and provides fictional entity identities, regular exchange sessions, semantic random streams, and small private artifacts. See the [design](SDO_DESIGN.md), [mathematical reference](SDO_MATHEMATICAL_REFERENCE.md), [data contracts](SDO_DATA_CONTRACTS.md) and [validation specification](SDO_VALIDATION_SPECIFICATION.md) for the governing contracts.

## Configuration and identity

`ExperimentConfig.from_json` accepts UTF-8 schema-1 JSON. [The public fictional test configuration](../tests/fixtures/foundation_config.json) shows the required fields. The resolver sorts entities by immutable ID, checks required references, and serializes compact, sorted, ASCII-escaped JSON. Omitted and null export windows resolve to the same configuration. The requested horizon counts sessions from the origin inclusive. An optional export window uses half-open integer offsets within that horizon. Pre-origin warm-up has negative session indices. Quarterly warm-up is a count of preceding calendar quarters.

A listing has an independent ID and references an issuer, exchange and sector. Its presentation symbol is separate. Existence intervals are half-open, and listings must lie within the issuer interval. The current sector reference is static. Industry and changing membership intervals belong to later native records. The supported fund codes are fictional role identities. The configuration digest describes the full resolved request. Logical run identity binds that digest to the full generator revision and lock digest. Each invocation gets a separate UUID. Run and configuration digests are evaluator-side lineage and can include information derived from the seed.

## Regular sessions

The adapter takes an explicit inclusive date range and a fixed origin. It accepts XNYS, XNAS and ARCX on 2007–2035 calendar dates using exchange-calendars 4.13.4. The locked library resolves both XNAS and ARCX to XNYS. The source and requested venue are reported separately. The bounded range is an API support limit, and qualification uses the independently sourced dates in the tests. UTC labels, both Eastern clock changes and the 2023 Thanksgiving early close are explicitly tested. [NYSE and Arca hours](https://www.nyse.com/trade/hours-calendars) · [NYSE Group 2023 calendar](https://ir.theice.com/press/news-details/2020/NYSE-Group-Announces-2021-2022-and-2023-Holiday-and-Early-Closings-Calendar/default.aspx) · [Nasdaq regular hours](https://www.nasdaq.com/market-activity/stock-market-holiday-schedule) · [Nasdaq 2023 holiday notice](https://www.nasdaqtrader.com/TraderNews.aspx?id=UTP2023-18) · [NIST Eastern time conventions](https://www.nist.gov/pml/time-and-frequency-division/local-time-faqs)

Pre-open releases map to that day's session. After-close and non-session releases map to the next regular session. The open, close and intraday phases are classified explicitly. The approved text leaves their session assignment to later event policy. Public information is visible at an equal cutoff, while a forecast must strictly precede release to enter frozen consensus.

## Semantic streams and checkpoints

`ExperimentConfig.random_key` supplies the seed and model namespace to `SemanticKey`. All remaining key fields are explicit strings. SHA-256 over the canonical six-element array supplies eight little-endian words to SeedSequence, then PCG64. Create one `SemanticStream` per key and keep drawing from its generator. Reconstructing the stream from the key starts it from the beginning. Horizon, export window and entity order are absent from keys.

The caller owns a versioned draw schedule and the progress cursor. This package qualifies one-dimensional float64 standard normal and unit uniform chunking under the tested schedule. Other transformations can consume state differently and need their own validation. A checkpoint records the actual PCG64 state, including its buffered uint32, semantic-key digest, format, running environment, optional caller cursor and integrity digest. Restore returns the continued stream and cursor and requires the same recorded environment. The digest detects damage or mismatches within the caller's trusted artifact boundary.

## Private artifacts

`publish_artifact` accepts a private run identity and a mapping from portable relative names to small fictional bytes. It stages an explicitly incomplete run in a sibling directory and publishes the completed directory with one rename. An invocation can be repeated in a different chosen parent directory. `verify_artifact` checks the manifest, the exact file set, serial sizes and SHA-256 before reuse. The API assumes a caller-controlled local root and excludes links, junctions, ambiguous names and traversal. It does not provide filesystem isolation against a hostile process with simultaneous write access or a power-loss durability guarantee. The current manifest holds only a private config digest and lineage, with resolved config retained separately by its evaluator. Public dataset manifests and blind handoff remain later work.

Run core verification with `uv run --locked pytest`. To execute the bounded Hypothesis cases, run `uv run --locked --extra verification pytest tests/test_rng_properties.py --hypothesis-show-statistics`.
