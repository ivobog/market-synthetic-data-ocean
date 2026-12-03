# SDO Decision Register v1.0

**Status:** proposed SDO-02 baseline for owner approval, 2026-12-02. Stable decision IDs retained. The table below preserves original v0.6 decision text/evidence and historical status; the following consolidation dispositions govern the proposed v1.0 implementation. No scientific certification or automatic implementation authorization. The owner has approved the vision and research direction, not these newly chosen parameter values.

## 1. Historical register retained (v0.6)

| ID | Design decision | Evidence | Status |
|---|---|---|---|
| SDO-D01 | Separate latent economic/market state from point-in-time observations and experimental truth | F03, F07, F09, F11; charter | PROPOSED |
| SDO-D02 | Introduce semantic random streams and fixed-origin prefix consistency | F04: changing history length changed the first close and shared latent prefix | PROPOSED |
| SDO-D03 | Use parameterized mechanisms with verified activation and explicit scope, not scenario-name counts | F01–F02: aliases and unforced market scenarios | PROPOSED |
| SDO-D04 | Separate baseline simulation, economic interventions and observation corruption | F03: adversarial cases mixed into normal labs; timing cases partly sidecar-only | PROPOSED |
| SDO-D05 | Generate historical accounting states and share ledgers, derive growth and ratios | F06: all 100 inspected stocks shared identical within-company growth values | PROPOSED |
| SDO-D06 | Introduce point-in-time disclosure and forecast-vintage state | F05, F07: forecast margin variation absent; weak event/period model | PROPOSED |
| SDO-D07 | Maintain a simple reference model and independently compare richer stochastic mechanisms | F08; Increment 01 pilot | PROPOSED boundary; mathematical choice CANDIDATE |
| SDO-D08 | Treat technical and financial exports as a compiler with explicit numerical contracts and independent references | F09: flat-price boundary ambiguity; existing coherent indicators | PROPOSED; current derivation RETAIN |
| SDO-D09 | Enforce authoritative session, identity, price-basis and field-level qualification before temporal research | F10: gaps in research harness qualification | PROPOSED |
| SDO-D10 | Introduce paired counterfactuals, independent scenario assignment and blinded evaluation | F11; early-detection reanalysis | PROPOSED |
| SDO-D11 | Separate reproducibility, lineage and integrity from environment-dependent numerical representation | F04, F12; cross-environment regeneration | PROPOSED |
| SDO-D12 | Retain bounded sequential replay; separate generator performance from TVIE performance | Verified raw benchmark trials; F12 portability | RETAIN; measurement contract PROPOSED |
| SDO-D13 | Own scientific architecture; reuse established numerical primitives and evaluate specialized libraries independently | R1, R4 source review and executable checks; charter | PROPOSED; exact versions and target qualification OPEN |
| SDO-D14 | Separate common stress scaling, background shocks and economic event shocks; expose ablations and variance budgets | R3 F3–F5 | PROPOSED |
| SDO-D15 | Specify price-domain and moment admissibility separately from log-return diagnostics | R3 exponential-moment analysis | PROPOSED |
| SDO-D16 | Isolate core dependencies, optional I/O adapters and independent scientific oracles; require capability-specific qualification | R4 source review, executable numerical comparisons and environment limits | PROPOSED |
| SDO-D17 | Use transaction-first signed accounting state and independent flow/share reconciliations; distinguish accounting balance from economic viability | R5 90,000 reconciled quarterly reports; 0/48,726 equal comparable four-growth sets; explicit financing support | PROPOSED |
| SDO-D18 | Establish basis-qualified, point-in-time forecast, guidance and disclosure vintages; separate public consensus from latent belief | R5 paired pre-release invariance, frozen panels, variation and discordant surprises; forecast literature | PROPOSED |
| SDO-D19 | Define a market event response interface for immediate and delayed reactions, separate from residual jumps and background factors | Owner-approved earnings research direction; R5 event packet; R6 price model still open | PROPOSED boundary; reaction model CANDIDATE |
| SDO-D20 | Response attribution ledger; separate original information, risk exposure, later-publication innovation, peer response and volatility/volume | R6 paired market models and overlap stress; observational spread is not unique evidence of underreaction | PROPOSED boundary; coefficients CANDIDATE |
| SDO-D21 | Exchange-session availability and event-study contract; distinguish initial repricing, later observation and executable opportunity; flag overlap and benchmark scope | R6 calendar checks, paired mechanisms, overlap stress and event study literature | PROPOSED; timestamp and execution qualification pending |
| SDO-D22 | Purpose-scoped independent qualification profiles, typed evidence verdicts and required gates | R7 F4 threshold excursions and separate challenger profiles; Sargent | PROPOSED |
| SDO-D23 | Replication-aware experiment contracts, equivalence and precision targets, multiplicity, dependent-event handling and frozen holdouts | R7 clustered event and mutation studies; ADEMP | PROPOSED |
| SDO-D24 | Full-chain independent account/observation reconciliation and mutation qualification of the validator | R7 EBITDA and balanced-report-offset counterexamples; 9/9 combined detections | PROPOSED |

## 2. Consolidation dispositions and traceability

| ID | Proposed v1.0 disposition | Acceptance / work package |
|---|---|---|
| D01 | Standalone library and CLI, causal boundaries, separated truth/public outputs | 03A/B/F, C11 |
| D02 | PCG64 semantic streams and fixed origin; explicit checkpoint | 03B, C08/C13 |
| D03 | Parameterized scoped activation, not scenario aliases | 03F, C10 |
| D04 | Observation corruption separate from clean universe | 03F/04E, C10 |
| D05 | Historical accounting, derived growth and ratios | 04A/B, C03/C07 |
| D06 | Append-only forecast and disclosure state | 04C, C09 |
| D07 | F0 reference, F4-R advanced candidate; R3 exact return controls and F6 challenger | 03C/D, S01–S06 |
| D08 | True-delta indicator seed and separate missing/zero masks; adapter compiler | 03E, C06 |
| D09 | Session/identity/currency/basis/anchor qualification | 03E/04E, C02/C09 |
| D10 | Paired counterfactuals and independent blind evaluation | 03F/06A, C11/G6 |
| D11 | Reproducibility level, digests, canonical artifacts, locked environment | 03B/F, C13/C14 |
| D12 | Direct factors, sequential bounded memory, separate workloads | 03C/E/05B, G5 |
| D13 | Own domain engine; selectively reuse numerical primitives | 03A, target report |
| D14 | Separate systematic/regime, residual, event contributions | 03D/04D, C12/S05 |
| D15 | Explicit price-domain and moment admissibility; F4-R bounded-state policy | 03D/05B, C04/S06 |
| D16 | Core vs verification dependency boundaries | 03A, R4 harness |
| D17 | Integer signed ledger plus bounded-credit/distress policy | 04A/B, C03/C07 |
| D18 | Strict pre-release frozen consensus, basis and immutable vintages | 04C, C09 |
| D19 | Efficient reference + alternate event response families | 04D, S07/S08 |
| D20 | Truth-only contribution ledger; distinguish new info vs reprocessing | 04D, C12 |
| D21 | Timestamp/session/eligibility/overlap qualification | 04C/D, C09/C12 |
| D22 | Versioned profiles and typed statuses, no aggregate score | 03F/05A |
| D23 | ADEMP, independent worlds and holdouts, uncertainty/equivalence | 05B/06A, G4/G6 |
| D24 | Independently recompute all accounts/fields, validator mutation | 04A/05A, C03/S10 |

All are selected design boundaries **proposed** for owner acceptance. No previous research finding is declared closed until its associated implementation and verification passes.

## 3. Disposition of O01–O10

| Open item | Selection for first implementation | Remaining obligation / deferred |
|---|---|---|
| O01 Market family | F0 reference; F4-R candidate with capped variance, controlled heavy tails and two states | Cap sensitivity, distribution and price-domain; F6 return-only challenger, residual jumps optional |
| O02 Dependencies | Python 3.12, NumPy, exchange-calendars core; stdlib JSON/CSV; SciPy/statsmodels oracles, other extras optional | Target exact versions, lock, license review, arch/TA-Lib parity and optional library tests |
| O03 Accounting | R5 transaction-first, simplified nonfinancial companies, quarterly, bounded credit and distress/stop | Full projected statements, default/recovery, dilution, sector models, market financing coupling, multi-currency deferred |
| O04 Earnings/events | Strict causal dispatcher and vintage schema, efficient default, alternative R6 kernels | Exact timestamp integration and informative-vs-reprocessing classification; independent next-quarter news and execution deferred |
| O05 Indicators | True prior-delta seeding, flat policies, SMA/returns/Donchian/Bollinger explicit | Aligned reference parity, provider-specific semantics not assumed; unsupported field withheld |
| O06 Benchmarks | 14 fictional portfolio roles, known prior weights, price=NAV, fixed units/zero flows reference | Portfolio reconciliation and scope test; realistic fund flows/fees/index membership and actions deferred |
| O07 RNG | Canonical semantic key, PCG64, draw schedule, checkpoints | Whole-engine prefix/restart, platform tolerances, Philox deferred |
| O08 Scenarios | Mechanism registry, causal activation, separate corruption, paired branches | Independent activation coverage and blinded holdout, parameter distributions not empirical |
| O09 Statistical | Profile-specific initial criteria and 80-world provisional budget, exact hard checks, ADEMP, uncertainty | Independent power/precision design, subtle mutant sensitivity, empirical calibration not claimed |
| O10 Physical | CLI/src layout, JSONL/CSV manifests and streaming, no DB/service | Target measurements, schema implementation, optional optimization only if evidence |

## 4. New implementation choices and tradeoffs (owner review)

These are SDO-02 engineering proposals, not measured scientific conclusions. They refine existing D IDs rather than renumbering them.

- F4-R variance cap 25v and separate cap-sensitivity campaign: avoids unbounded innovation × state in initial bounded profile; changes R3 process and nominal variance. No price clipping. Prefer F0 until advanced profile qualified.
- Portfolio-derived benchmark proxies rather than DATA-01 independent proxy paths: mechanically reconciles weights/returns; actual benchmark identity and relative return semantics must be tested; not real index or ETF replication.
- Basic operating-business scope and bounded-credit/distress policy instead of R5 unrestricted support: narrows applicability, may reduce active universe; no hidden insolvency or survivorship treatment.
- Explicit selected technical lookbacks, masks and flat conventions: correct insufficient-history defect; intentionally not exact DATA-01 or TA-Lib default in all cases.
- Event timestamp overlay replaced with integrated scheduler and known congestion rather than future realized load. Reprocessing cannot automatically be treated as new information.
- JSONL plus CSV first, typed schemas and safe manifests; not a database or new TVIE dependency.
- Proposed statistical margins, sample-size starting budget and Windows workload budgets are engineering criteria only, require owner approval and independent qualification.
- Initial implementation staged by component, not big-bang integration.

## 5. Audit finding closure plan

| Finding | Required evidence |
|---|---|
| F01/F02 | D03, C10: named mechanism parameters, verified activation including default global scopes, disabled control |
| F03 | D04, C10: separate adversarial layer and actual qualification-path rejections |
| F04 | D02/D11, C08/C13: full fixed-origin prefix/restart tests |
| F05/F06 | D05/D06/D17/D18, C03/C07/S09: nondegenerate historical growth and forecast margin |
| F07 | D06/D18–D21, C09/C12: causal releases, target periods and linked response |
| F08 | D07/D14/D15, S01–S06: reference and richer model verification |
| F09 | D08, C06: independent indicator/missing/zero/first-valid checks |
| F10 | D09/D21, C02/C09: exact qualified anchors, basis and calendar; actual TVIE engine |
| F11 | D10/D23, C11/G6: blinded paired counterfactual, independent seed/family holdouts and full-universe outcomes |
| F12 | D11/D12/D16, C13/C14/G5: explicit errors, manifest/path safety, platform measurements and portability |

## 6. Evidence and version history

See `EVIDENCE_INDEX.json` and `evidence/` for preserved sources and original research ZIP digests. R1–R7 remain exploratory, target environment and integrated engine untested. This consolidation performed document/schema consistency checks, not new market simulation, oracle execution, code changes or target benchmarking. v1.0 is a proposed normative baseline; owner approval and future review control changes.

## 7. SDO-03D decision amendment v1.0.1

**Status:** accepted for the declared experimental scope, 2026-12-03. This amendment records the independent review of PR #3 at `15be3ee1619384f7b0e570fbbe4ec70d3aa14b85` and applies to D07, D15 and the cap-policy portion of O01. The v1.0 baseline and historical dispositions above retain their original wording and provenance.

| Decision | Accepted scope |
|---|---|
| S06 variance cap | Retain 25v as the F4-R engineering default, 9v and 100v for sensitivity, and uncapped F4 as a return-only research control. The decision reflects the measured aggregate variance effect, passing matched-cap contrasts and tested price-domain behavior. |
| F4-R range reference | Use beginning-of-session conditional issuer volatility from the current latent component variances, current regime scales and issuer factor loadings. Exclude the realized shock and next-session variance. |
| Advanced gap and volume | Use independent standardized bounded-uniform innovations `sqrt(3) * (2U - 1)`. F0 retains its Gaussian gap and volume innovations. The advanced observation distributions are illustrative and mathematically admissible. |

The 25v cap activated 903 times across 50,960,000 observed component updates, with activations in all 80 confirmatory worlds. Relative to the uncapped reference, the ratio of world-mean return variances gives a reduction of approximately 0.223%. All seven mechanism contrasts were independently recomputed and accepted. Individual-world effects, protocols, results and provenance remain in the original evidence. The acceptance sets no universal cap-frequency threshold and makes no empirical calibration claim. Full MARKET-RICH certification remains pending. [Advanced market implementation](ADVANCED_MARKET.md#accepted-s06-policy) · [Independent review PR](https://github.com/ivobog/market-synthetic-data-ocean/pull/3)
