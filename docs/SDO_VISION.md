# TVIE Synthetic Data Ocean

**Vision & engineering charter | Version 1.0 | 2 December 2026**  
Status: strategic direction approved by owner; detailed scientific architecture pending review.

## 1. Purpose and ambition

**Mission:** Build a reproducible, independently generated synthetic financial universe in which TVIE can develop, verify and challenge investment intelligence without relying on operational market-data availability.

SDO is a substantial engineering and quantitative research initiative in its own right, not a disposable CSV generator. Its purpose is to simulate underlying financial and market processes, derive their observable consequences, and make controlled experiments possible at a scale that would be impractical to achieve by waiting for natural events. It is the data foundation of the TVIE Investment Laboratory.

The laboratory should help answer questions such as: Can temporal observations identify emerging relative strength before overextension? What distinguishes a pullback recovery from a failed rebound? When do technical indicators provide genuinely independent information? How do earnings, expectations, valuation and sector leadership interact? What failures arise from data quality, selection effects or mathematical boundary conditions?

**Success is not a large quantity of data.** Success is a scientifically documented, controllable, internally consistent, reproducible and independently verifiable environment with useful positive cases, hard negative controls and explicitly stated limitations.

### Scope boundaries

- Generate fictional daily OHLCV, market and sector series, company financial states, forecasts, events, screener observations and controlled adversarial cases.
- Support software verification, mathematical research, scenario evaluation, GUI development, performance testing and future experimental strategy evaluation.
- Use independently specified models and parameters. Do not ingest real listing-level observations into the generator, copy real trajectories, or assume that anonymization makes a dataset independent.
- Keep SDO separate from the production investment engine. TVIE continues to consume precomputed CSV observations; no mandatory OHLCV generation, simulation, full-history replay or background processing in production.
- SDO does not establish real-market predictive accuracy, executable trading profitability, or vendor-specific indicator parity. Real-world validation is a distinct future activity.

### Governance

The owner controls product direction, scope and release approvals. ChatGPT acts as scientific research architect and design reviewer; Codex implements, tests and supplies reproducible evidence. Scientific model choices remain proposals until reviewed. No schedule pressure justifies compromising correctness. Prefer a small validated core followed by measured extensions.

## 2. Current evidence and readiness

DATA-01 (`db19b73`) is the initial prototype, not a certified SDO scientific architecture. CLEAN-01 (`39eb905`) is a separate local review branch. Both are based on TVIE v1.7.3 (`530a8dc9376a444bb1a265dbbbc9f96a7db1d347`). No merge or deployment is reported; production remains on generation 1 with archive #5 active.

| Reported evidence | Interpretation |
|---|---|
| 77 named scenarios, five scenario families, nine datasets | Substantial initial fixture coverage; diversity and realism still need scientific review. |
| 840 CSV payloads checked, 113 stock / 20 ETF columns | Input compatibility and integrity evidence, not proof of realistic distributions. |
| 100–5,000 companies; up to 250 sessions | Initial scaling demonstrated; 5,000 × 250 is not a measured configuration. |
| 273 warm-up sessions; common fictional prices and financial state | Promising causal structure; precise formulas and conventions require source review. |
| 120 Python tests for DATA-01 | Reported regression and generator success; independent source-level certification remains open. |
| Byte-identical repeat at 100 × 2; separate seed differs | Initial reproducibility, not yet prefix, partition or cross-version guarantees. |

Two 60-session labs (seeds 41031 and 90517) evaluated eight constructed advances and eight failed controls in total. The two-endpoint rule flagged 7/8 advances and 6/8 failed controls; persistence plus acceleration flagged 7/8 and 4/8 respectively. These are controlled case counts, not population false-positive rates or real-market forecasts. The window is retrospective around scripted onset. Different seeds still share a generator and scenario design. The study motivates hard negatives, blinded holdouts and prospective evaluation rather than a new Rocket Score.

Reported 1M rolling relative performance sometimes improves while direct relative returns are negative; rising ADX may accompany bearish pressure; setup labels may change because averages or ATR move. These are essential negative controls. Keep benchmark legs and related indicators visible, but do not count dependent observations as independent confirmations.

**Review verdict:** accept DATA-01 as a candidate engineering foundation for scientific investigation. Do not certify its financial realism or approve an architectural rewrite before inspecting the implementation, assumptions, raw benchmark samples and validation artifacts. MATH-04C can retain the proposed narrow descriptive scope on a separate workstream. CLEAN-01 is independently reviewable; its reported v1/v2 replay compatibility, explicit storage selection and technical consent safeguards should be preserved. Neither branch is authorized for release by this charter.

## 3. Scientific principles and experimental design

### Generate causes, not independent cells

Generate latent market, sector and company states first. Derive prices, volume, financial statements and forecasts from coherent state transitions; derive indicators and ratios from those states. Deliberate corruption belongs in separately identified adversarial cases. A dataset with plausible-looking marginal distributions but contradictory accounting or temporal dependencies is not a valid financial universe.

### Separate truth from observations

Every experiment has three boundaries: (1) the simulator's latent state, event schedule and future outcomes; (2) time-stamped exported observations available to TVIE; (3) evaluation-only truth and outcome labels. The detector receives only information available as of its observation cutoff. The evaluation manifest must not be loaded during detection or threshold selection. Freeze predictions before revealing outcomes; test against inadvertent leakage through filenames, ordering, scenario-specific identifiers and missingness patterns.

### Research designs

Maintain a development corpus for model exploration, a locked validation corpus for design choices and an independent challenge corpus with unseen parameter regimes, scenario templates and seeds. Different seeds alone are insufficient. Include random background populations, matched difficult negatives, event-free controls, variable onset dates, diverse shock sizes and different follow-through patterns. Reserve holdouts and define outcomes, evaluation windows, comparator rules and metrics before evaluation. Record all attempted hypotheses, not only successful examples.

Use Monte Carlo ensembles to estimate behavior across assumed market models. Compare with simple baselines, report hit rates, precision, recall, false alerts per stock-session, lead time, coverage, missed detections and uncertainty. Account for overlapping observations and correlated stocks; avoid treating every row as an independent experiment. Report results separately by regime, sector, liquidity and scenario. Synthetic success is conditional on assumptions, never evidence of actual investable edge.

### Scientific validation hierarchy

1. Mathematical invariants and independent reference computations.
2. Temporal, accounting and cross-asset consistency.
3. Statistical distribution and dependence checks against documented theoretical targets and published stylized facts, not unapproved real data.
4. Controlled scenario and adversarial behavior, including unintended positive signals.
5. Reproducibility, robustness and sensitivity to model parameters.
6. Empirical real-market validation only as a separate, independently governed future research program.

## 4. Target architecture and separation of concerns

The following is a proposed logical architecture, not a mandate to create a module for every box. The SDO-01 scientific investigation will determine the smallest coherent implementation, whether DATA-01 is extended or selectively replaced, and the appropriate package/repository boundary.

| Component | Responsibility |
|---|---|
| Experiment specification | Versioned configuration, seeds, horizon, population, models, parameter provenance and scenario mix. |
| Identity and calendar | Stable fictional listing/issuer identities, currencies, sector membership, exchange sessions and as-of clocks. |
| Market and sector dynamics | Broad regimes, factor returns, correlated shocks, sector rotation and ETF benchmark roles. |
| Company dynamics | Heterogeneous exposures, idiosyncratic shocks, price paths, volatility, volume and lifecycle. |
| Financial and event state | Statements, fiscal vintages, forecasts, earnings, guidance, corporate actions and publication schedules. |
| Observation compiler | Consistent indicators, valuation ratios, provider-compatible layout and explicit basis/qualification metadata. |
| Scenario and fault injection | Controlled causal events, hard negatives, and isolated malformed or conflicting inputs. |
| Dataset publisher | Deterministic CSVs, dataset indexes, schema versions, digests, manifests and isolated truth artifacts. |
| Scientific validation | Reference calculations, statistical diagnostics, invariants, scenario checks and repeatability tests. |
| Investment Laboratory | Replay and evaluate frozen TVIE calculations; compare observations and outcomes without access to latent truth. |

### Flow and interfaces

Configuration + seed → latent market and company states → causal events → point-in-time observations → CSV adapter → unchanged TVIE engine → frozen experiment output → independent evaluation against truth.

Keep the latent state and export contract separate. Version the generator, schema, model parameters, random-number algorithm and evaluation protocol. Separate valid synthetic markets from explicit fault-injection datasets. Keep data exchange simple: current TVIE stock and ETF CSV schemas (113 and 20 physical columns) and documented sidecar metadata. Add new formats only when justified; generated internal price histories are not a production data source.

### Deployment boundary

Prefer a local Python package or research tool with a CLI and explicit configuration. Reuse existing authoritative fixtures and TVIE adapter contracts; avoid competing generators and duplicated production investment formulas. Generated datasets are disposable or locally retained by choice. Commit source, small fixtures, model specifications and seed manifests, not vast CSV archives. Keep research outputs and databases isolated from operational TVIE state. A GUI for SDO is optional and should follow stable scientific and CLI interfaces.

## 5. Scientific research domains and build-versus-reuse

SDO-01 must investigate existing research before selecting models. These are candidate methods, not approved implementations. Use published primary research, official library documentation and inspectable source; record assumptions, limitations and decision rationale. Literature review is an explicit next deliverable, not completed by this vision.

| Domain | Candidates and questions |
|---|---|
| Price processes | Geometric Brownian motion as a simple baseline; heavy-tailed innovations, jump diffusion, mean reversion and multi-factor returns. What is the smallest useful model? |
| Volatility and regimes | GARCH, stochastic volatility, Markov or hidden-Markov regimes; clustering, asymmetry, regime durations and shocks. |
| Cross-asset dependencies | Market/sector/company factor structure, covariance, copulas and stress correlation. Avoid unrealistic independence and ensure valid matrices. |
| Economic and accounting state | Heterogeneous company growth, margins, leverage, working capital, equity and cash-flow identities; fiscal vintages and price-sensitive valuation. |
| Events | Point-in-time earnings, guidance, forecast revisions, scheduled and unscheduled shocks; outcomes must not be predetermined by a detector's inputs. |
| Microstructure | Agent-based simulation only if daily research requirements justify it; order books and exchange protocols are not initial requirements. |
| Technical observations | Explicit SMA, RSI, ATR, ADX/DMI, Bollinger, Donchian, volume and performance conventions, warm-up, price basis and calendar alignment. |
| Statistical realism | Heavy tails, volatility clustering, returns dependence, drawdowns, cross-sectional diversity, regime behavior and financial ratios; specify target ranges and limitations. |

### Mandatory library investigation

Prefer existing numerical foundations (NumPy, Polars, standard library; evaluate SciPy where needed). Investigate arch, TA-Lib, Hypothesis, SynthFin, FSynth, FinMLSim, ABIDES and SDV as preliminary candidates, not selected dependencies. Compare domain-fit, scientific references, source quality, license, dependency burden, reproducibility, Windows/Python compatibility, maintenance, performance, extensibility, independent generation and truth access. Verify current package availability and provenance before adoption.

Own the domain architecture, scientific assumptions, event semantics, scenario controls and validation framework. Reuse mature numerical algorithms when appropriate. Specialized libraries may be production dependencies, research-only references, independent test oracles or rejected. For example, a transparent NumPy GARCH implementation could be tested against arch, and indicator conventions independently checked with TA-Lib after matching warm-up, smoothing and basis. Do not duplicate a reliable complex implementation solely to avoid a dependency. Equally, do not adopt a black-box generator that removes scientific control.

## 6. Dataset ocean and scenario catalogue

| Dataset family | Intended use |
|---|---|
| Standard | Representative 625-company, 14-ETF-role, 30-session market. |
| Opportunity Laboratory | 60+ sessions, randomized onset and matched successful/failed cases; independent challenge designs. |
| Adversarial | Small, explicit malformed, boundary, identity and qualification cases. |
| Performance | Configurable 100, 400, 625, 1,000, 1,650 and 5,000 companies; controlled session lengths. |
| Long History | 120–250+ sessions; multi-session behavior, rolling windows and regime diversity. |
| Monte Carlo ensemble (future) | Independent market realizations, parameter sweeps and model sensitivity. |

Support windows of 2, 3, 5, 10, 20, 30, 60, 120 and 250 sessions, with sufficient prior fictional warm-up for every exported indicator. The current 273-session warm-up is a prototype choice, not a universal requirement. At 625 stocks, 250 sessions represent 156,250 nominal stock-session rows plus 3,500 ETF-role rows, before changing membership. Generated paths should be extensible beyond one year subject to measured capacity.

### Scenario coverage

**Momentum and relative strength:** emerging leaders, gradual acceleration, sudden jumps without precursors, persistent underperformance, positive/negative crossovers, fading leadership, exhaustion and failed continuation.

**Technical setups:** consolidation, pullback/recovery/failure, false breakouts, directional compression and expansion, reversal and failed reversal, bullish and bearish ADX strengthening, sideways noise and high volatility without trend.

**Market and sector:** bull/bear/sideways regimes, rotation, weak stock in strong sector, strong stock in weak sector, correlated stress, recovery and conflicting benchmark directions.

**Company and events:** profitable/unprofitable businesses, growth/value/dividends, changing leverage, scheduled earnings, forecast and fiscal rollover, positive/negative surprise, price-driven valuation changes, splits and lifecycle changes.

**Data and mathematical traps:** duplicate/missing/nonconsecutive sessions, forming bars, missing/invalid values, currency and identity conflicts, changed ETF mapping, price-basis conflict, rolling-window reversals, MA/ATR-driven label changes, changing screener membership, ranking artifacts and rounding/denominator edge cases.

Each scenario has explicit causal parameters, timing, intended characteristics, acceptance checks and failure modes. Construct variations instead of repeating one canonical path. Do not guarantee an opportunity's success by definition; define ex-post outcome criteria separately from precursor conditions.

## 7. Quality, reproducibility and performance contract

### Engineering quality gates

- Document each formula, units, parameter domain, initialization, warm-up, randomness, missingness, numerical tolerances, applicability and limitations.
- Use stable random streams derived from master seed and component/entity identifiers where appropriate. Define reproducibility across process order, universe expansion, horizon extension, chunking and dependency versions; test required guarantees rather than assuming them.
- Preserve point-in-time visibility, stable identity, calendar ordering, currency consistency, OHLC bounds, positive prices, accounting identities, supported indicator bounds and return reconciliation. Deliberate violations must be labelled and isolated.
- Use independent reference computations, golden fixtures, property-based tests, metamorphic tests, boundary tests and statistical tolerance tests. Keep original TVIE mathematical regressions intact.
- Store generator revision, model version, environment/dependencies, configuration, seed streams, calendar, scenario catalogue, file checksums, expected dimensions, generation commands and evaluation protocol. Keep truth manifest separately protected from analytical inputs.
- Require model and code review, reproducible evidence, documented limitations and a decision record before scientific or release approval. Tests demonstrate specified behavior, not realism by themselves.

### Performance baseline and targets

DATA-01 replay benchmark on the owner's i7-7500U workstation (625 stocks, 14 ETF roles per session):

| Sessions | Median comparison | Reported peak worker memory |
|---:|---:|---:|
| 2 | 1.530 s | 178.2 MiB |
| 5 | 3.497 s | 193.3 MiB |
| 30 | 16.875 s | 198.7 MiB |
| 60 | 29.890 s | 199.3 MiB |
| 250 | 113.872 s | 197.0 MiB |

Thirty sessions met the under-20-second target in 2/3 trials; the slowest was 20.223 s. Memory is comfortably below the exploratory 500 MiB target. The earlier narrower replay reached 9.970 s at 30 sessions; it is not a like-for-like regression comparison. DATA-01 excludes fixture database preparation, client transport and browser rendering; long-history generation separately took 49.717 s. Normalization and existing engine materialization dominate, not temporal arithmetic.

Prefer sequential replay once per snapshot and compact projections, efficient NumPy/Polars arrays and explicit workload limits. Measure generation, validation, serialization, archive preparation, calculation, rendering and peak memory separately. No new production caching, workers or persistent stores until a demonstrated bottleneck justifies them. Target no regression in ordinary CSV import and zero external market-data calls in synthetic workflows.

## 8. Roadmap, governance and decision gates

### SDO-01: Scientific foundations (next formal phase)

| ID | Research deliverable |
|---|---|
| 01A | Literature review and synthetic data best practices; primary-source bibliography and evidence map. |
| 01B | Python library/framework evaluation and build-versus-reuse decision matrix. |
| 01C | Financial market simulation methods and candidate price/volatility/regime models. |
| 01D | Synthetic financial statements and valuation modelling. |
| 01E | Economic and cross-asset dependencies, ETF relationships. |
| 01F | Indicator generation conventions and independent reference validation. |
| 01G | Scenario and event engineering; negative controls and realistic variation. |
| 01H | Statistical validation, stylized facts, targets and uncertainty. |
| 01I | Reproducibility, random streams, provenance and versioning. |
| 01J | Ground truth, experimental design and leakage prevention. |
| 01K | Performance/scalability design and benchmark methodology. |
| 01L | Source-level DATA-01 gap analysis, final architecture, technology decisions and incremental implementation plan. |

The literature and library investigation should precede architectural lock-in. Audit DATA-01 source, guide, scenarios, formulas, truth generation, tests and raw outputs; distinguish retain, improve, replace and defer. Investigate repeated truth-manifest digests across same-seed datasets, and verify that case schedules, actual realized outcomes and horizon-specific truth are correctly separated. This is an audit question, not a proven defect.

### Subsequent proposed milestones

**SDO-02:** approve scientific specification, data contracts, validation criteria and reference architecture. **SDO-03:** implement and independently verify the smallest causal simulation core. **SDO-04:** expand coherent financial/event state and scenario catalogue. **SDO-05:** qualify statistical behavior, robustness, reproducibility and scale. **SDO-06:** establish versioned Investment Laboratory protocols and reusable experiment suites. Milestones may be refined after SDO-01; no arbitrary deadlines or unreviewed big-bang rewrite.

TVIE's parallel MATH-04C/D work can use the existing synthetic fixtures for descriptive two-session comparison and GUI, with current A–D context, setup/predicate transitions and 1M/3M benchmark evolution. Multi-session acceleration, persistence, direct returns where basis is unverified, opportunity scoring and predictive claims remain separate research decisions. MATH-05 real-world outcome validation is not replaced by synthetic evaluation. Future Earnings Event Intelligence is a natural SDO consumer.

## 9. Decision record and evidence basis

### Owner-approved direction

SDO is a long-term engineering project. Scientific credibility, mathematical consistency and maintainability take precedence over rapid delivery. Independently generated fictional markets are the development foundation. Existing libraries must be evaluated before reinvention; control of the scientific architecture remains a priority. ChatGPT provides research and design review; Codex provides implementation and evidence; the owner approves changes.

### Not yet decided

Final price, volatility, dependence, accounting and event models; specialized library adoption; package or repository placement; exact scientific acceptance thresholds; scale beyond measured configurations; whether individual DATA-01 components require replacement. These decisions depend on SDO-01. This charter does not authorize a merge, deployment, modification of operational archives or new production scoring.

### Evidence reviewed for this charter

- `DATA_01_CONSISTENCY.md`: generator, dataset inventory, checks, warm-up and reported test results.
- `MATH_04_SYNTHETIC_RESULTS.md`: two labs, fixed candidate rules, controlled outcome counts, contradictions and redundancy.
- `DATA_01_PERFORMANCE.md`: fresh-worker replay benchmark, trial limits and separate generation times.
- `FICTIONAL_SEQUENTIAL_SCALE_PERFORMANCE.md`: earlier, narrower sequential replay reference (uploaded with suffix `(1)`).
- `MATH_04C_SYNTHETIC_RECOMMENDATIONS.md`: narrow initial comparison scope and deferred research.
- `CLEAN_01_IMPLEMENTATION.md`: separate import workflow, replay JSON v2, SQLite schema v1 and reported regression results; before/after screenshots.
- `RUN_MANIFEST.json`: revision identities, dataset digests and artifact checksums (uploaded with suffix `(2)`).

The five principal Markdown reports match their SHA-256 entries in the uploaded manifest; the earlier performance report matches its earlier manifest entry. This verifies the supplied documents against the supplied manifest, not the claims against independent execution. Source code on the local branches, generated CSV payloads, detailed JSON traces, raw timing samples and full tests were not supplied for independent audit. All reported numerical results are treated as reported, not independently reproduced. No external literature review has been completed as part of this charter; SDO-01 will supply verified references and model choices.

**Founding principle:** Build a financial universe we understand, can reproduce, can challenge and can evolve. The ocean is valuable because we know how it was generated, where its assumptions fail, and what our investment mathematics can and cannot learn from it.
