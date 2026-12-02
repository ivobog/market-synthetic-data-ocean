# SDO Data Contracts v1.0

**Proposed for approval, 2026-12-02.** Normative logical schema and first interchange choice; no implemented schema or TVIE acceptance claim. Scope is fictional USD daily regular-session data and nonfinancial operating issuers. Compatibility target is audited TVIE v1.7.3 DATA-01 `db19b73`; do not modify its parser or registered fixtures. Future TVIE versions require a new adapter compatibility test. All contracts versioned independently.

## 1. Canonical identity and typed availability

Entity IDs immutable ASCII namespaced strings (`issuer:SYN000001`, `listing:SYN000001:XNYS`, `sector:XLK`, `fund:SPY`); generated identifiers are fictional, no valid real ISINs, CIKs or company names. Display ticker and exchange label are adapter attributes, not primary keys. Listing validity and membership effective intervals `[from,to)` separate from issuer existence and eligibility. Use stable issuer assignment and explicit entity mapping; never join on ticker alone. USD currency for this scope. Native prices/ratios finite float64; monetary accounts and shares integer thousands (explicit scale), session and fiscal dates ISO 8601 dates, timestamps UTC ISO 8601 with `Z`, no naive timestamp. Native rate values decimal fractions; points (RSI, DI, ADX) on [0,100]. Native monetary amount polarity explicit (e.g. dividends cash outflow negative in statement, positive magnitude for yield).

Every derived field has `value` (null when unavailable), `status` (`AVAILABLE`, `MISSING`, `INVALID`, `CONFLICT`, `WITHHELD`, `NOT_APPLICABLE`), `reason_code`, `basis_id`, `available_at`, source IDs and method version. Temporal comparison separately reports `QUALIFIED`, `PROVISIONAL`, `MISSING`, `INVALID`, `CONFLICT` or `WITHHELD`. A valid zero is not missing. CSV unavailable is empty cell, not zero or text NaN. Preserve explicit reason sidecar. No extra hidden fields in CSV. For known zero by model construction (e.g. no fund flows in profile) record valid zero and convention; unsupported mechanisms missing. No provider-equivalence claim from header matching.

## 2. Native records and keys

Native interchange first choice: UTF-8 JSONL per table, one record per line, sorted by primary key or documented chronological order; JSON canonical compact serialization (`sort_keys=True`, `ensure_ascii=True`, `allow_nan=False`, newline LF), typed versioned config/manifest JSON. Large histories streamed by session or fiscal partition; no DB or Parquet dependency initially. Float round-trip representation via Python JSON encoder; same locked environment reproducibility, cross-environment tolerance per validation. Full implementation schemas (JSON Schema or strict typed equivalent) must follow field contracts and be tested. Required primary and foreign keys below; `world_id` prefixes all records, omitted in shorthand.

| Record | Key | Required attributes and references |
|---|---|---|
| `universe` | entity_id | kind, issuer_id if listing, symbol, exchange MIC, currency, fictional description, sector/industry interval refs, existence interval |
| `membership` | portfolio_id, listing_id, effective_from | effective_to, membership reason, known_at, weight_policy_id |
| `session` | MIC, session_date | session_index, open_utc, close_utc, calendar version, regular-session flag |
| `market_bar` | listing_id, session_date, basis_id | open/high/low/close, volume, currency, bar status, available_at, previous session, model version; native truth inputs separate |
| `fund_bar` | fund_id, session_date, basis_id | NAV, price proxy OHLC, units, flows, AUM, portfolio construction/weights reference, status, available_at |
| `journal_entry` (truth) | issuer_id, transaction_id | occurred_at, fiscal period, debit, credit, amount_int, currency, scale, tag, share/action ref |
| `account_close` (truth) | issuer_id, period_end, account_id | opening, signed movement, closing, transaction digest, basis/version |
| `financial_report` | issuer_id, fiscal_period_id, vintage_id | period start/end, report type, currency/scale, accounting basis, issued/public time, flows, stocks, weighted/outstanding shares, supersedes ID, public status |
| `forecast` | issuer_id, analyst_id, target_period_id, metric, vintage_id | numeric value, basis, currency/unit, issued/public time, as-of history refs, withdrawn/superseded flags |
| `consensus` | issuer_id, target_period_id, metric, cutoff_id | aggregation version, eligible forecast refs, frozen value, coverage, dispersion, age, basis, cutoff timestamp, reasons |
| `guidance` | issuer_id, target_period_id, metric, vintage_id | range low/high/mid or explicit point, basis, public time, supersedes |
| `release` | event_id | issuer, event type, fiscal period, reported/guidance refs, planned timestamp vintage, actual publication UTC, observed_at, first affected regular session, executable_not_before, basis |
| `surprise` | event_id, metric, basis_id | actual ref, strictly earlier frozen consensus ref, raw difference, qualified normalized difference, denominator status, sign crossing |
| `observation` | listing_id, session_date, observed_at, field_id, method_version | value/status/reason, units/basis, source refs, effective session, fiscal target/vintage, window anchors |
| `intervention` (truth) | scenario_instance_id | mechanism, targets, params, branch ID, planned and actual times, activation status, expected predicate, measured outcome, censoring |
| `attribution` (truth) | listing_id, session_date, mechanism_id, event_id or background_id | component log return, state effect, source ref, availability phase, active kernel ID, version |
| `validation_result` | qualification_run_id, check_id, scope_id | typed result schema per validation spec; no hidden mutation of source |
| `prediction` | experiment_id, method_id, listing_id, alert_time | eligible observation IDs, frozen method digest, signal/rank, execution assumption, status; never truth |

Ledger and accounting truth are not public merely because they are generated. Only published financial report values enter observations; forecast rows are public only at publication. All records referencing unavailable source must be null/reasoned; no backward fill. Same target/vintage/units required across components of aggregate forecast and comparable actual. No supersession erases original view.

## 3. Artifact boundaries and manifests

```
<run-id>/
  run_manifest.json       # evaluator-only, resolved config, seed, RNG identity
  public/
    dataset_manifest.json # allowlisted metadata; no truth path, seed or scenario assignments
    native/...            # published records, no latent fields
    snapshots/<date>/stocks.csv
    snapshots/<date>/etfs.csv
    snapshots/<date>/observations.jsonl  # status/basis/clock sidecar
  truth/                  # evaluator-only, separate access root in blind mode
    ... journal, unpublished state, latent expectations, interventions, attribution, outcomes
  qualification/          # separate access if truth-derived
    profile.json
    results.jsonl
    report.md
  experiment/             # evaluator-owned; protocol/predictions frozen before truth join
```

Blind handoff MUST copy/mount only `public/` into scoring process; no config or seed that reconstructs ground truth, no parent listing permission; run evaluator separately with original manifest and frozen predictions. Public IDs must not encode scenario or label. Ground truth records may include event IDs also visible publicly; do not disclose latent cause, simulated future, branch success or oracle risk components. Hash and seal observable artifact and prediction output before truth join. Do not treat hashes as access control. Run identity: digest resolved config+schema+generator revision+dependency lock+calendar version+seed+model version, separate invocation ID for repeats. Record complete environment/hardware, commands, file sizes/digests, counts, statuses, run timestamps, seed stream version, checkpoint digest, model/profile and source artifact identity. Use relative safe paths, reject absolute paths, `..`, symlinks, duplicate records, mismatched hashes and unexpected files before loading. Atomic publish from temporary directory, never overwrite existing completed run. Incomplete run explicitly marked; no reuse as successful artifact. Public manifest `schema_version, dataset_id, fictional:true, contract_id, observed clocks, session range, price/return basis, counts, file paths/digests`; fictional flag alone not proof of origin. Verify bound manifest and hashes; clean/adversarial distinction outside production.

## 4. Exact TVIE compatibility adapter

`contracts/tvie_stock_headers.csv` and `tvie_etf_headers.csv` are one-row header records extracted from audited fixture headers; `tvie_field_mapping.csv` contains all 133 physical fields, binding, kind, role, selected status and mapping rule. Compare exact header order and width (113/20) against audited manifests; do not inject columns. Source SHA-256 in evidence index. Native adapter export canonical UTF-8 CSV with standard quoting, CRLF (versioned serializer), no BOM initially (TVIE parser supports UTF-8 BOM). Finite decimals serialized `.15g` for compatibility; canonical native data retained for precise verification; tolerance on roundtrip. Money export base USD units: multiply ledger USD thousands by 1000; shares thousands ×1000; EPS USD/share unchanged. Rate header `%` fields use percentage points (fraction ×100), not decimal fractions, consistent with DATA-01 exact CSV conventions. Fields typed `number` require individual semantics: RSI/DI/ADX points, multiples unitless, price SMA/upper/lower quote units. Preserve exact labels/aliases accepted by adapter (NYSE, NASDAQ, NYSE Arca from canonical MIC). Use `SYN` fictional symbols, description explicitly fictional; blank ISIN, do not invent valid identifiers. All fourteen benchmark symbols are compatibility roles only (XLK XLF XLE XLV XLI XLY XLP XLC XLB XLU XLRE SPY QQQ IWM); mark descriptions `Synthetic ... role` and manifest fictional. Match sector classifications to TVIE mapping using audited compatibility manifest, not name guessing. Generic financial firms under finance/real-estate sector role only as explicit generic operating-company stress fixture; no normal financial score claim for banks/REITs.

Initial core technical export fills only supported fields; finance blanks expected and does not satisfy integrated TVIE scoring profile. Integrated adapter computes qualified financial fields per mathematical reference. `eps_growth_ttm` header specifically diluted EPS growth: blank until actual dilution model or formally qualified no-dilutive-instruments equivalence with declared basis. `short_debt`, ROIC, Sloan, analyst ratings, premarket change, buyback yield, buyback ratio, forecast FCF/EBIT where unsupported remain blank; never invent provider definition. Net income/EPS actual and forecasts must share target and basis; analyst ratings not inferred from price return. Upcoming earnings date uses latest *known scheduled date* at cutoff, not future actual time. Next 12-month valuation ratios use same NTM target (sales from NTM projections, not FY1 annual sales); all positive domains checked. Cash dividends signed outflows consistent with audited fixture convention; zero only where model explicitly no dividends. `etf_volatility` is synthetic 20-day daily log-return SD, not provider volatility parity. Native companion flags label benchmark range bounds and provider-specific unverified semantics. See mapping for stage/field support; mapped fields must still have valid observations, not assumed available.

## 5. Time and comparison contract

Session source from versioned exchange calendar; XNYS/XNAS/ARCX mappings verified in target bootstrap, never fallback to weekday approximation. Stock and fund observation clocks independent; propose close+20/+25 minutes, evaluated at +30 only if after both and before next appropriate session. After-close events may be known by one cutoff but not reflected in that close. Record quote and disclosure timestamps independently; no forming-close classification. Forecast baseline strictly `< publication_utc`; release public iff `public_at <= observation_cutoff`; ingestion/observed time cannot precede publication unless explicit nonpublic truth. Tradable regular session determined by release phase/calendar, not by fiscal date. For paired snapshot comparisons verify distinct sessions, same qualified canonical identity/issue, compatible currency/return basis, anchors and benchmark mapping; if a sector remap invalidates only sector leg keep eligible broad leg. Adjacent direct return requires exact consecutive session; gap endpoint labeled, rolling changes separate from endpoint returns. Provider observations remain provisional if exact anchors/basis not proven; synthetic metadata never elevates an operational provider import. Replay and scoring remain owned by TVIE.

## 6. Integration and preservation

No SDO import dependency inside TVIE. SDO writes local artifacts and a compatibility harness invokes existing TVIE engine in disposable isolated workspace/database under explicit command and exact version. Use independent generated data and frozen original regression fixtures; no production archive access or restart. Validate header, row/column count, normalized units, field evidence/coverage and score behavior for actual fixtures, including missing fields. Record expected unsupported inputs; require full known-basis scoring where profile demands it. Exact adapter qualification is a work package; header mapping alone does not certify actual import. Legacy 91-column layouts deferred; current 113/20 first. No real-data payloads included in SDO package or GitHub.
