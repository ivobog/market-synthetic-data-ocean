# SDO Validation Specification v1.0

**Proposed for owner approval, 2026-12-02.** Consolidates R7 v0.1 and sets concrete initial engineering checks and experiment decision rules. Thresholds below are proposed mechanism-specific engineering criteria, not empirical realism bands. No current profile is certified. A scope can pass only when its required evidence is available, independent and adequate.

## 1. Quality gates and profile registry

G1 structural/software; G2 mathematical/economic; G3 temporal/experimental; G4 statistical credibility for declared purpose; G5 engineering scalability; G6 investment-lab fitness. Do not average gates. Each profile declares model/config version, scope, required checks, explicit applicability and exclusions. NOT_APPLICABLE only with reason; required non-PASS prevents certification. Adversarial profile passes if corrupt input is correctly recognized/rejected, not if corruption appears admissible.

| Profile ID v1 | Purpose | Required gates | Exclusions / prerequisites |
|---|---|---|---|
| FIXTURE | deterministic exact cases | G1,G2,G3,G5 (smoke) | no statistical/alpha claims |
| ADVERSARIAL | rejection and qualification behavior | G1,G2,G3,G5 (smoke) | intentional corruptions; cannot join clean lab |
| MARKET-REF | F0 OHLCV/portfolio/technical | G1–G5 | clustering and asymmetry not required |
| MARKET-RICH | F4-R full prices | G1–G5 | cap sensitivity, price-domain and mechanism checks required |
| FINANCE | scoped ledger/financial observations | G1–G5 | not full GAAP, no bank/REIT/dilution/default claims |
| EARNINGS | point-in-time data plus specified response models | G1–G5 | no strategy claims; timing and alternative nulls mandatory |
| INTEGRATED-TVIE | complete qualified compatibility for declared fields | G1–G5 | actual isolated TVIE engine acceptance required |
| INVEST-LAB | frozen methods and observable inputs | G1–G6 | all upstream profiles scoped PASS, no live-market claim |

## 2. Machine-readable evidence

Each record: `profile_id, profile_version, purpose, generator_revision, config_digest, input_digests, dependency_lock, platform, model_family, scope, check_id, gate_id, check_version, applicable, required, metric_definition, units, admissible_domain, tolerance_or_margin, reference_source, oracle_version, population, sampling_unit, seed_manifest, replication_count, support_count, exclusion_reasons, observed_value, uncertainty_method, interval, mcse, test_family, status, reason, evidence_path, evidence_digest, reviewer`. Null statistical fields allowed only where deterministic or unavailable with reason. `PASS`, `FAIL`, `INCONCLUSIVE`, `NOT_RUN`, `NOT_APPLICABLE`, `BLOCKED`. Scientific warning separate from verdict. Freeze protocol/config/check definitions and all candidate predictions before inspecting held-out results. Preserve failed runs, errors and prior evidence; append reruns with rationale. Evidence digest not correctness. No automatic promotion of exploratory output.

## 3. Deterministic check catalogue (required where applicable)

| ID | Gate | Required acceptance |
|---|---|---|
| C01 | G1 | Valid typed records, exact key uniqueness, order, allowed enum, finite domain, units/scale, full digest/manifest verification; every invalid challenge detected |
| C02 | G1 | Exact 113/20 compatibility header order, correct quote/currency normalization and base units, empty unsupported fields; parse through isolated target TVIE; no truth fields |
| C03 | G2 | Journal debit/credit equality and exact integer reconstruction of every account; each statement total and every derived field independently recomputed; opening/closing, cash, equity and shares reconcile; all nine R7 mutations plus sign/unit/classification/time faults rejected |
| C04 | G2 | OHLC price containment and finite positivity, integral nonnegative volume, explicit session/price basis; reject NaN/Inf/overflow and unsupported actions; no silent clipping |
| C05 | G2 | Benchmark weights nonnegative sum 1, known membership and prior inputs; reconstruct simple return/NAV/AUM/units/flows independently, no orphan role substitution |
| C06 | G2 | Technical first-valid indices and masks from math reference; hand-computed monotone/flat/alternating/step paths; correct true deltas, RSI/ATR/DMI/ADX zero policy; parity with independent reference under matched conventions |
| C07 | G2 | TTM/FY/NTM period aggregation, basis/denominator qualification, actual/forecast vintage alignment, growth and valuation independent calculations; financing facility respected or explicit distress; no unposted cash |
| C08 | G3 | Fixed-origin prefix at 30→60 and 60→250, reordered/added unrelated entity local invariance, repeat and checkpoint resume; test all selected engines, actual generated fields, not only RNG draws; shared aggregate exceptions documented |
| C09 | G3 | UTC publication cutoffs, strictly earlier consensus, no future guidance/revision/release values; pre-open/after-close, weekend, holiday, early-close, DST, equal-time and unknown release fixtures; as-of prefix equality and prior-vintage immutability |
| C10 | G3 | Every named scenario independently verified activation, exclusive conflicts rejected, disabled no effect, horizon pending not forced; separate adversarial artifacts, clean latent state unchanged by corruption |
| C11 | G3 | Paired causal intervention preserves declared pre-cutoff state/public data; actual divergence at valid time; truth and seed unavailable to scoring process, deny-by-default input schema, frozen prediction digests, future mutation invariance |
| C12 | G2/G3 | Event kernel signed contribution mass equals target over full horizon, no contribution before activation, truncation prefix stable; overlap and peer exclusion reconciled per event; no double-price of original information, oracle risk never observable |
| C13 | G5 | Same environment canonical output bytes/digests match on repeat; cross-platform exact identities/masks and explicit numerical tolerance; fail on unsupported dependency/platform or unqualified calendar |
| C14 | G1/G5 | Invalid config, path traversal, unexpected files, corruption, interruption and checkpoint tests; completed artifacts atomic, no overwrite, no production or network access |

Integer/enum/string/date/identity checks exact. For independent float64 reference recurrences and normalized dimensionless rates/ratios propose `abs(a-b) <= 1e-10 + 1e-10*abs(b)` with finite matched masks; price/monetary calculations after export roundtrip same relative tolerance, native integer account equality exact. Near-zero or unstable ratios must be qualified, not excused with huge tolerance. Summation conservation with documented numeric accumulation; use compensated or stable sum if needed, report actual error. TA-Lib conventions may differ; parity comparison requires aligned algorithm and seeds, otherwise report intentional semantic difference plus independent hand/SciPy oracle. Cross-platform numeric tolerances are proposed, validate using target run; do not loosen merely to pass. Data errors explicit exceptions, not assertions that disappear with optimization.

## 4. Scientific stochastic acceptance plan

R7 showed 11/40 baseline worlds flagged any illustrative single-world rule. Therefore do not reject intact random worlds based only on stochastic diagnostic excursions. Statistical qualification is ensemble-based and model-specific. Use new development/verification/held-out seeds; all previous R1–R7 seeds are consumed evidence. Minimum first confirmatory suite 80 independent worlds per selected profile, 625 issuers, 1000 observed sessions after 500 warm-up; same frozen configuration and paired seeds across contrasts; distinct scenario families for final challenger. This is a proposed starting budget, not demonstrated statistical power; run independent power/precision pilot on separate seeds, increase prespecified sample size before holdout if needed, otherwise INCONCLUSIVE. At zero independent failures, exact two-sided 95% upper bound at R=80 is about 4.5%, not zero. Never count stock-days or mutant branches as independent worlds. All outcomes retained, no optional stopping or removing inconvenient seed. Report world-level mean, median, quantiles, support, missingness and MCSE; paired difference uses paired world estimate. Use t intervals for suitably behaved replicate means, bootstrap across independent worlds only if prespecified and validated. For binary counts exact Clopper-Pearson intervals. Use Holm-adjusted one-sided tests for confirmatory family; require practical magnitude as well as sign. Reserve empirical realism bands for a defensible reference population; none currently approved.

### Proposed first mechanism qualification criteria (not market calibration)

| Check | Estimand / requirement | Decision rule |
|---|---|---|
| S01 F0 reference | empirical variance and same/cross-sector correlation against analytic covariance; world median raw lag1 ACF | 90% CI of mean world relative variance error inside ±10%, correlation difference inside ±.05, ACF inside ±.03; equivalence TOST at .05 |
| S02 volatility mechanism | F1 vs F0 paired median abs-return ACF lag1 | lower 95% bound of mean difference >.02 |
| S03 heavy-tail mechanism | F2 vs F1 paired frequency of >3 own-SD observations | lower 95% bound >.10 percentage points |
| S04 asymmetry | F3 vs F2 return/next abs-return correlation | upper 95% bound of paired mean difference <−.005 |
| S05 stress dependence | F4-R vs same model with regime scale disabled; stress minus quiet cross-sector correlation difference | lower 95% bound >.05; enough support per state (>=50 sessions each), report excluded support and if >10% worlds insufficient => INCONCLUSIVE |
| S06 cap policy | 9v,25v,100v and uncapped return-only ablation | report activation rates, tail/volatility/variance/drawdown differences; 25v candidate requires separate review of practical effect, no final cap-frequency band yet (required review BLOCKED until evidence) |
| S07 stochastic null | F0 raw daily ACF and efficient event post-return spread | 90% CI inside ±.03 ACF and ±.50 log pp post60 spread respectively; separate profiles, no assumption of no real PEAD |
| S08 event mechanism | paired PEAD minus efficient post60 observable score spread; reversal minus efficient | lower bound >+.50 log pp for PEAD; upper bound <−.50 pp reversal; original kernel conservation exact tolerance; risk-only oracle difference equivalence ±.50 pp vs efficient |
| S09 accounting variability | four comparable growth rates, expected margin | nondegenerate across supported observations; zero all-four identical except explicit deterministic fixture/ties, report actual distribution; both positive/negative margin changes across >=80 worlds; no arbitrary real-market frequency target |
| S10 validator detection | unmodified vs targeted strong mutations, subtle graded mutations and independent challenger | each strong mutation target flag ≥90% observed with exact lower 95% bound ≥80%; intact-world any-flag rate upper 95% bound ≤40% for diagnostic warning policy only; report sensitivity curve for subtle faults (threshold selection review before scientific release) |

For S02–S05/S08, additionally apply Holm control at .05 over directional mechanism test family (tests against listed practical margins, not just zero); confidence intervals individually reported, no simultaneous CI claim. For S01/S07 require all prespecified equivalence components; report TOST p values, do not conflate nonsignificance and equivalence. If interval crosses criterion, INCONCLUSIVE unless sufficient evidence of noncompliance; if incompatible by interval, FAIL. Metrics not applicable to F0 (heavy tails, clustering, asymmetry) explicitly omitted. For F4-R ablations repeat corresponding contrast with cap consistently applied; R3 uncapped return-only comparison separate. Reference/challenger parameters are illustrative, not approved market resemblance. Report drawdown, return quantiles, raw/abs/squared ACF 1/5/20, tail frequency, kurtosis when meaningful, sector/regime correlation, tail coexceedance, regime durations, volume/range relationships, price overflow, cap events and portfolio reconciliation as descriptive diagnostics. Report economic growth/margins/leverage by scope, distress and exits, analyst coverage/dispersion, forecast errors and surprise disagreement; no imposed calibration bands. R7 strong-mutation results (237/240) and baseline warnings (11/40) motivate S10; they do not pass new holdout policy automatically.

### Event dependence and scientific experiment contract

ADEMP protocol: aims, DGM and parameter domain, estimand, methods, performance measures, target replication precision/power, exclusion/censoring, family of tests. For simulation compare independent world metrics, paired where justified. Within-world event inference requires qualified dependence-aware method for overlapping windows, repeated issuers, dates and sector dependence; no iid event inference. R7 balanced date-cluster test (45.35% iid false rejection vs 4.95% clustered) is a demonstration only. Retain equivalent, inconclusive, materially different outcomes. Explicitly separate day0, post1..k and executable-entry windows; overlapping disclosures and risks tracked. Blind holdout includes efficient/no-drift, reversal, risk, later-news and attention scenarios plus background prevalence, multiple DGMs. No latent score/oracle as investment feature. Report precision, recall, false alerts per eligible stock-day, alert burden per day (incl max and quantiles), early/on/late, missed cases, alert-time forward outcomes/censoring, baseline comparison, coverage and uncertainty. No threshold for strategy profitability; G6 decision is specific to preregistered research purpose, not a buy/sell system.

## 5. Engineering workload and platform acceptance

Target Windows Python 3.12, user's 2C/4T i7-7500U 16 GiB laptop baseline; run with fixed dependency lock and report actual hardware. Linux CI useful but does not replace Windows evidence. Before core adoption execute R4 target harness for arch fixed residual, TA-Lib indicator convention, Polars if selected, Hypothesis if selected; pin exact version and record output. Core must not require optional oracle packages for generation. If optional candidate not adopted, document reason and alternate independent oracle; if required claim depends on missing package, BLOCKED. Test XNYS, XNAS and ARCX calendar dates, DST and early closures, no silent substitution.

| Workload | Proposed qualification criterion |
|---|---|
| Smoke 100×5, tech and finance fixtures | completes and all deterministic checks pass, under 30 s, ≤500 MiB process peak |
| Standard 625×30 + 273 technical warm-up; integrated finance warm-up 12 quarters | 5 fresh sequential processes, median generation+compile+write ≤30 s, every trial ≤60 s, every peak ≤500 MiB; separately validate time |
| Long 625×250 | 3 trials, median generation+compile+write ≤180 s, every peak ≤750 MiB; report output bytes and validation cost |
| Scale 1650×30 and 5000×30 | 3 trials each, every peak ≤1 GiB, median generation+compile+write ≤180 s; report CPU and disk, no distributed infrastructure |
| TVIE replay 625×2/5/30 in matched DATA-01 workload | median <2/5/20 s respectively, 5 trials each, every peak <500 MiB; report max and number exceeding target, do not claim all trials <20 if not true |

These are owner-review engineering budgets newly proposed for SDO, not measured results. Workload definitions include actual supported fields, active mechanisms, history length, filesystem and exact timed boundary; no comparing narrower test to richer workload as speedup. Measure separately launch, generation, compilation, serialization, validator, archive preparation, replay, transport. Use Windows peak working set/RSS with method noted, whole process not array bytes; no concurrent heavy tasks; cold and warm distinguished. No app import slowdown claim without actual matched TVIE test. If budgets missed, investigate and present evidence; optimize measured bottleneck or request explicit scope/target change; no automatic caching or parallelism.

## 6. Release and unresolved requirements

G1–G3 hard tests independently reviewed. G4 model claims require prespecified diagnostics and evidence, including price cap, full regime/volatility combination and subtle mutation sensitivity. G5 target qualification pending. G6 only at Investment Laboratory, with upstream checks and preregistered method-specific acceptance. Empirical market realism, external provider parity, trading profitability and full economic viability outside first release; cannot infer them from a PASS. Retain R7 original evidence unchanged and extend independent oracle coverage. All mandatory non-PASS states block relevant certification. Do not use tests passing as approval to publish or deploy.
