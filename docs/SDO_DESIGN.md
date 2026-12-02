# SDO Scientific & Software Architecture Design v1.0

**Status:** proposed consolidated specification for owner approval, 2026-12-02. **Scope:** standalone offline Python research system. **Governing document:** SDO_VISION.md v1.0. **Supersedes:** v0.6 as the proposed working design, not the historical evidence. No implementation or scientific certification implied. Normative terms MUST/SHOULD apply after approval; explicit deferred items are not implicit requirements for the first release.

## 1. Mission and release boundaries

Generate a controlled, reproducible fictional financial universe from mechanisms, not unrelated random cells. Expose point-in-time observations; keep the true causal state and subsequent outcomes in separate experimental evidence. Enable TVIE regression tests, sector/relative-strength research, emerging opportunities and earnings-event experiments, including failures and competing explanations. Synthetic results establish scoped mathematical and behavioral properties, not real market profitability or calibration.

The initial system is a local CLI/library, not a server, broker or data provider. Own the domain model and scenario engine; use mature numerical primitives. No operational market data, scraping, external data requests, training on market histories, real issuer identities, production database access or changes to TVIE scoring. Do not copy DATA-01 wholesale. Preserve its immutable source/fixtures and scientific record; reuse independently verified numerical ideas or carefully reviewed small functions with provenance. New repo: `ivobog/market-synthetic-data-ocean`. Repository boundary is a proposed selection, not a repository mutation.

Three release scopes, each independently usable:

| Scope | Required capability | Not claimed |
|---|---|---|
| SDO-03 core | semantic RNG, session calendar, reference and bounded stochastic market models, OHLCV, technical observations, benchmark roles, qualification harness | economically coherent full financial exports, empirically realistic prices |
| SDO-04 integrated universe | transactions, disclosures, forecasts, event response, scenarios, stock/ETF adapter and actual TVIE compatibility | predictive strategy efficacy, full US GAAP, calibrated market probabilities |
| SDO-05/06 qualification and lab | scoped scientific validation, blind experiments, resource qualification, documented failures and uncertainty | live profitability or execution certification |

An early technical-only export may contain intentionally unavailable financial columns; it must not be called a complete financial dataset. Do not fake required scores to make a demo look complete.

## 2. Evidence and architecture decisions

R1 established a hierarchy of market/sector factors, conditional volatility and heavy-tail mechanisms in independent experiments. R2 audited DATA-01: 77 names are not 77 mechanisms; default global scenarios can be inactive; horizon changes alter historical draws; growth rates are degenerate and expected margin has no variation. R3 isolated volatility, regime and residual-jump effects and identified price moment issues. R4 supports direct low-rank generation and semantic PCG64 streams; indicator recurrence checks passed with aligned conventions but revealed missing-history fallback. R5 demonstrated transaction-first accounting and point-in-time expectations, not feasible credit markets or complete forecast ledgers. R6 established observational non-identifiability of PEAD vs risk and later events, not a calibrated effect. R7 found 11/40 intact worlds trigger illustrative thresholds, severe iid inference error under clustered null, and two accounting validator coverage holes. Exact references, D01–D24 and dispositions O01–O10 are in the decision register. The original reports retain all experimental details and limits.

## 3. Logical architecture

```mermaid
flowchart TD
  C[Validated experiment configuration] --> I[Identity / calendar / semantic RNG]
  I --> S[Causal scheduler]
  S --> M[Market and factor state]
  S --> E[Company economic and transaction state]
  E --> P[Forecast and disclosure ledger]
  P --> R[Market event response]
  R --> M
  X[Scenario interventions] --> S
  M --> B[Benchmark construction]
  M --> O[Observation compiler]
  B --> O
  P --> O
  O --> D[Observable dataset]
  O --> A[Adversarial transform: separate output]
  S --> T[Truth and attribution ledger]
  M --> T
  E --> T
  D --> V[Independent qualification]
  T --> V
  D --> L[Blinded research consumer]
  L --> F[Frozen predictions]
  F --> Q[Independent evaluator]
  T --> Q
```

No arrow from unpublished actuals into the public projection. The validator can see truth; the investment consumer cannot. Interfaces are logical Python modules, not microservices. No arbitrary shared mutable global state. The market engine sees causally available market beliefs and published events, not future actuals. Economic state may use past market conditions (financing) but no same-step circular calculation; define lag or event phase. Benchmark constituents use prior-session known weights. The scheduler, not incidental call order, determines availability.

## 4. Physical package baseline

```
pyproject.toml
README.md
AGENTS.md
src/sdo/
  config.py              # typed config and validation
  identity.py            # stable entity and run IDs
  calendar.py            # exchange adapter, fixed session origin
  rng.py                 # versioned semantic streams, checkpoints
  scheduler.py           # ordered public/latent events
  market/                # factor, volatility, OHLCV, benchmarks
  accounting/            # accounts, journal, economic model, statements
  information/           # forecasts, guidance, disclosure vintages
  events/                # response mechanisms and attribution
  scenarios/             # intervention registry and separate corruption
  observations/          # indicators, field basis, public as-of projection
  exporters/             # native records and TVIE adapter
  qualification/         # profile definitions, checks, independent oracles
  cli.py
configs/                 # small versioned model/profile specifications
contracts/               # versioned schema and mapping manifests
tests/                   # unit, contract, mutation and integration tests
research/                # versioned protocols and compact evidence only
 docs/                    # authoritative specifications (no duplicate authority)
```

Prefer ordinary dataclasses, enum statuses, explicit dependency injection and NumPy arrays. Vectorize across entities/factors; iterate across dependent time steps. Do not allocate mandatory N×N covariance matrices. No plugin framework until two genuinely distinct implementations require it. Use stdlib JSON/CSV/pathlib/hashlib; `numpy` and `exchange-calendars` are core proposals; SciPy/statsmodels research extras; arch/TA-Lib/Hypothesis verification extras pending qualification; Polars optional adapter only if justified. Python 3.12 Windows primary, Linux supported after tests. Lock exact versions/hashes only after target bootstrap. No Numba, database, distributed worker or persistent cache initially. Exact tool versions must be recorded, not guessed.

## 5. Component interfaces and causal execution

| Component | Input | Output / authority |
|---|---|---|
| Config resolver | JSON config, schema version | immutable canonical config + digest; reject unknown/unbounded values |
| Universe builder | stable IDs, listing, sector, economic profile | entity master; membership intervals separate from existence |
| RNG provider | seed + model namespace + component/entity/stream | independent named Generator; versioned serialized state |
| Calendar | venue + fixed anchor + session count | qualified session dates/open/close UTC, calendar version |
| Market step | previous state + factors + activated event contributions | latent close, volatility, OHLCV, trace; no future state |
| Accounting step | previous balances + economic drivers + feasible transactions | authoritative journal and financial state; closing statements |
| Information step | public history + independent forecast signals | append-only forecast vintages, guidance, actual disclosure |
| Event dispatcher | timestamp + known packet + deterministic tie order | first affected trading session and eligible observation time |
| Response model | known innovation + current state + active schedules | log-return contribution and state effects; provenance per event |
| Benchmark | prior constituents/weights, current returns, flows | reconciled synthetic NAV, price, units, AUM and membership |
| Observation compiler | qualified market state + public as-of view | values + status, units, basis, anchors and timestamps |
| Exporter | observation projection and schema | deterministic native artifacts and exact TVIE CSV compatibility projection |
| Qualifier | profile, records, independent oracle, optional truth | scoped verdicts and evidence; no alteration of data |
| Evaluator | frozen predictions + separate truth | blind performance metrics, failures, uncertainty |

A session proceeds: (1) apply eligible membership/actions and known previous-state inputs; (2) process releases available before open, activate interventions at their declared effective phase; (3) evolve market factors, background and event effects, gap/intraday split and OHLCV; (4) close session, construct portfolio NAV using known weights, update technical state; (5) compile snapshots at explicit observation clocks; (6) releases after close remain eligible for next regular session market response, even if a later observation can see them. For accounting/forecast events outside trading sessions the ordered timestamp queue still advances. Intraday release simulation excluded in first model; reject or classify unavailable, never coerce to before-open. Same timestamp: deterministic ordering by phase then stable event ID, but frozen consensus always strictly earlier than release, regardless of tie order. Do not retrospectively rewrite prior views. At a cutoff earlier than actual publication no reported values from that release.

## 6. Scientific model selection and scope

See mathematical reference for exact initial algorithms and parameters. Default reference market F0: independent Gaussian shared factors with fixed daily log drift, plus residuals; no event response by default. Rich candidate F4-R: bounded standardized t7, GJR recurrence and exogenous stress state; explicit finite variance cap is a *new* SDO-02 safety policy, not the unchanged R3 F4, and requires renewed statistical qualification. Keep exact R3 return-only models as research baselines. No claim of risk-neutral pricing. Log-SV challenger remains research-only; jumps disabled by default, separate event/common/residual mechanisms. All parameters are configurable within specified domains, but qualification is for named frozen configs only.

Economic scope: USD fictional nonfinancial operating issuers, single share class, integer money/share units, calendar quarters, current/no-restatement reports initially, cash tax and interest, simple receivables/inventory/payables and capital expenditure. Credit policy is explicit and bounded; when infeasible mark distress and stop normal investable series rather than silently borrow or force a balance. Model financial firms, REIT-specific accounting, splits, diluted instruments, insolvency recovery and multi-currency later. Sector roles can exist for factor/benchmark tests without claiming sector-specific financial realism; financial exports for financial/REIT labels must be unavailable unless explicitly generic operating-business stress fixtures, not real-sector accounting. Choose fictional benchmark role proxies, not official indices. No dividends/corporate actions in initial technical profile; after dividend/issuance implementation, keep total-return versus unadjusted price basis distinct.

Earnings response: retain efficient, underreaction, reversal, risk-only, revision, attention, peer and volatility-volume profiles as alternative hypotheses. Efficient reference is default for an enabled earnings-response experiment; PEAD is never default evidence of alpha. Response kernels and their attribution separate background, original information, subsequent genuinely new information or explicitly labeled reprocessing, risk and spillover. Only combined observable state goes to TVIE. Preserve future kernels on continuation; horizon truncation never renormalizes remaining response.

## 7. Scenarios and counterfactuals

Registry entries specify mechanism version, allowed domain, target scope, absolute session/time anchor, duration, parameters, precedence and independent acceptance predicate. Assignment must use separate RNG, not low sequential visible IDs; reject duplicate or incompatible overlapping exclusive interventions. Composition: additive return contributions may coexist with explicit IDs; only one owner of any exclusive state override per entity/phase; disabled mechanisms contribute exactly zero; no implicit clipping of onset to last exported session. Unscheduled future events are pending, not activated. Cases include market stress/rotation, momentum advance/failure, pullback/recovery/failure, compression/expansion/reversal, economic deterioration/improvement, earnings beat/miss, mixed guidance and no-drift controls. Distinct names may share a mechanism but do not count as distinct scientific mechanisms.

Counterfactual branches share immutable baseline configuration, IDs and randomness through intervention cutoff; modify only declared causal input. For a paired intervention test preserve pre-cutoff public and latent state where contract calls for it; later downstream state may differ causally. Aggregate benchmark values can change if membership or constituent paths change. Ground truth must record scheduled vs actual activation, affected scope, mechanism, contribution, outcome window and censoring. Observation corruption happens after clean generation in separate artifact namespace with expected rejection/qualification reason, never in clean default research datasets. Require challenge cases for missing columns, duplicates, conflicting identity, currency/basis mismatch, stale or forming session, rounding, denominator and lookback.

## 8. Provenance, reproducibility and security

Stable origin and unchanged config are required for prefix equality; end date and output window are not RNG keys. Stable listing/issuer IDs and random streams unaffected by unrelated entity insertion; aggregate benchmark effects explicitly excluded from entity-level invariance where universe changes. Serialize state for restart; checkpoint must cover active kernels, RNG state, market/accounting/indicator history, pending publications and next cursor. Same locked environment: canonical output byte equality. Cross-environment: numerical comparison with exact categorical/status/ordering, documented floating-point tolerances, no claim of exact bytes. Read-only output manifest, content SHA-256, safe relative paths, no symlinks/path traversal or overwrite; explicit errors, not `assert` for untrusted input. Public manifest excludes latent features, scenario assignment and truth paths. Truth directory separately passed only to qualifier/evaluator; process isolation/allowlist tested, not merely convention. Do not include seed or publicly reconstructable truth in blind-scoring handoff; full provenance held by evaluator. No secrets or production/local personal paths in public repo.

## 9. Performance, testability and evolution

Generate/write chunks or sessions; keep rolling state bounded for fixed window needs; preserve optional internal history only with explicit research artifact budget. Benchmark simulation, observation compiler, serialization, validation and TVIE replay independently. DATA-01 625×30 replay median 16.875 s, slowest 20.223 s, peak 198.7 MiB; not SDO end-to-end. No performance regression claim without matched target measurements. Proposed targets in validation spec; optimize only measured bottlenecks. No mandatory historical work added to TVIE import/startup. New architecture evolves via stable decisions and reviewed spec changes, not ad hoc source alterations.

## 10. Independent acceptance and release governance

G1–G6 remain separate (validation specification). A required FAIL, BLOCKED, NOT_RUN or INCONCLUSIVE prevents relevant profile certification. Scientific credibility requires specific model/use scope and independent evidence. R7 thresholds are not universal market standards. Use frozen ADEMP protocols, fresh held-out seeds, independent challengers and full eligible universe metrics; report exact early/on/late, actionable outcomes and negative controls. No strategy optimization on evaluation truth. SDO-03A begins only after owner approval; every later package has acceptance conditions and owner decision. Do not claim completed science from a successful software build. See roadmap for staging, limitations, and explicit deferred work.
