# Market Synthetic Data Ocean

Market Synthetic Data Ocean (SDO) is a scientific and engineering project for reproducible fictional financial markets. It is independent of TradingView Intelligence (TVIE). The approved TVIE compatibility contracts define a future interchange boundary. SDO work uses synthetic data only.

## Install and check

Use Python 3.12 and uv. From the checkout, install the locked core and development dependencies, then run the focused checks.

```sh
uv sync --locked --group dev
uv pip check --python .venv
uv run --locked ruff check .
uv run --locked pytest
uv build
```

Use `uv sync --locked --no-dev` for the core environment. The `research`, `verification` and `adapter` extras can be added explicitly with `--extra`. The adapter extra provides Polars for isolated evaluation.

```sh
uv run --locked sdo --help
uv run --locked sdo --version
uv run --locked sdo doctor
uv run --locked sdo doctor --json
uv run --locked python -m sdo doctor --json
```

Doctor runs offline. It reports Python and platform information, imports the core dependencies and checks installed optional distributions. Its exit status is 0 for a ready core, 1 for an unavailable core or unsupported Python, and 2 for invalid arguments. Scientific verification is performed separately from this installation check.

## Current scope

SDO-04A adds an exact fictional accounting ledger, scoped credit feasibility, and evaluator-only financial statements. See [the accounting ledger guide](docs/ACCOUNTING_LEDGER.md).

SDO-03F adds offline scheduled interventions, public/evaluator artifact boundaries and a core qualification CLI. See [the core scenario and artifact guide](docs/CORE_SCENARIO_ARTIFACTS.md).

SDO-03C adds the offline F0 reference engine and native fictional OHLCV generation. See [the reference market guide](docs/REFERENCE_MARKET.md) for the Python API and example input.

The SDO-03B library adds validated experiment configuration, fictional identities, fixed-origin regular sessions, semantic PCG64 streams and private artifact primitives. See [foundation usage and qualification](docs/FOUNDATION.md).

Version `0.1.0.dev0` establishes the SDO-03A engineering foundation and a minimal CLI. The implementation roadmap defines sign-off for the later calendar, random streams, simulation, data contracts and financial models.

Read the owner-approved SDO-02 v1.0 specification in order. The imported files preserve their original bytes, including historical proposal labels.

1. [Vision](docs/SDO_VISION.md)
2. [Design](docs/SDO_DESIGN.md)
3. [Mathematical reference](docs/SDO_MATHEMATICAL_REFERENCE.md)
4. [Data contracts](docs/SDO_DATA_CONTRACTS.md)
5. [Validation specification](docs/SDO_VALIDATION_SPECIFICATION.md)
6. [Implementation roadmap](docs/SDO_IMPLEMENTATION_ROADMAP.md)
7. [Decision register](docs/SDO_DECISION_REGISTER.md)

See [compatibility contracts](contracts/) and the [provenance record](docs/PROVENANCE.json) for the imported files, source hashes and original evidence references.
