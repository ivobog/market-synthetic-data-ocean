# Core scenario engine and artifact workflow

SDO-03F generates fictional daily USD markets offline. The supported core full-price models are F0 and F4-R. The scope includes the existing fourteen benchmark roles, technical observations, paired interventions and exact 113/20 CSV serialization. Accounting, earnings, empirical realism, TVIE target import and investment-method qualification remain assigned to their roadmap packages.

## Run from the command line

Install with `uv sync --locked` or use the built wheel. Pass the directory containing the approved CSV contracts. The repository checkout and source archive both include them. Use separate local output parents and create them before invoking generation.

```powershell
$revision = git rev-parse HEAD
$lock = (Get-FileHash uv.lock -Algorithm SHA256).Hash.ToLowerInvariant()
New-Item -ItemType Directory run-out,pair-out,handoff-out,challenge-out
uv run --locked sdo generate --config docs/examples/core_control.json --out run-out --contracts contracts --revision $revision --lock $lock
uv run --locked sdo pair --config docs/examples/core_issuer.json --out pair-out --contracts contracts --revision $revision --lock $lock --checkpoint-at 5
```

Pass a returned run path as `$run` to validate, copy, and qualify it. The core runner reports missing evidence explicitly. Exit status 1 indicates insufficient profile evidence and status 2 indicates a malformed request or artifact.

```powershell
uv run --locked sdo validate $run --contracts contracts
uv run --locked sdo handoff $run --out handoff-out --contracts contracts
uv run --locked sdo adversarial $run --mutation docs/examples/adversarial_header.json --out challenge-out --contracts contracts
uv run --locked sdo qualify $run --profile MARKET-REF --contracts contracts --out qualification.json
```

Use `sdo freeze --help` to seal the fixed one-month SPY-relative ranking from the copied public root. Supply an explicit UTC cutoff and the 32-digit experiment ID. The scorer selects the latest qualified relative observation per listing that was available by the cutoff and breaks score ties by stable listing ID. The sealed protocol binds the public dataset digest and fixed method. The separate `sdo evaluate` command validates the frozen artifact and reports overlap with private intervention rows. The only execution assumption is a hypothetical next regular open without a modeled fill.

Admission, scoring and frozen verification reconcile an available relative record's economic session and anchors against the exchange calendar. Availability must reach the later of the accepted stock and fund clocks at the actual session close and any later matched source availability visible in the public technical table. Source references identify both input entities at the anchored endpoints. A deliberately omitted warm-up row does not invalidate the anchored reference. The actual exchange sessions still establish the minimum clock. Delayed availability remains valid and eligibility includes the exact qualified cutoff.

## Scheduling and causality

The only enabled mechanism in registry version 1 is `scheduled-return` version 1. It accepts market, sector or issuer targets with explicit regular-session dates, finite daily log contributions, and fixed durations. Bounds and the intraday contribution convention are recorded in the [accepted v1.0.3 amendment](SDO_DECISION_REGISTER_v1.0.3.md).

The named examples exercise a no-intervention control, sustained advance, negative issuer drift, failed advance, pullback/recovery, failed recovery, sector rotation and market stress. Explicit stable issuer and sector IDs are input configuration. The deterministic runtime consumes no scenario RNG draws. A future stochastic assignment must use its own semantic namespace. The current registry admits no state override mechanism. Its composition rule permits additive overlaps and refuses competing ownership of any registered exclusive state.

The engine computes the background first, then adds the scheduled delta. Overnight uses the background with the existing gap innovations. Close follows the total return, intraday is the total minus overnight, range uses the existing background scale, and volume uses total-return magnitude. Advanced variance, regime and factor innovations remain background-driven. Combined price and volume errors stop the affected invocation under the original domain policy, leaving an incomplete stage with an evaluator-side error record.

Private attribution identifies each contributing schedule separately. Activation is measured by exact assignment, session and contribution. The market outcome uses the mean realized log return accumulated across the full target window. An active schedule can yield an unfavorable realized result. Unstarted schedules stay pending, and truncated observed paths are right-censored. The export window filters payload rows after generation and does not affect activation.

The market checkpoint binds scenario configuration identity in addition to the original market and RNG identity. Immutable schedules plus the cursor reconstruct activation, including pending and overlapping episodes. Legacy checkpoints keep their original shape. In-process examples can interrupt and restore market state while preserving the compiler in memory. Once that process exits, the existing causal history replay is needed to rebuild rolling indicators. The integrated publisher leaves interrupted stages incomplete.

## Artifacts and public isolation

`--history latest` retains one session of native market, fund, indicator, relative and private factor/variance records. `observed` retains the chosen observed history. `full` adds the initial quote and warm-up rows. The engine always processes all warm-up and requested market sessions. `--snapshots latest` exports the final chosen stock and ETF pair; `all` exports each chosen observed session. Snapshot sidecars carry evaluated time, price and return bases, field coverage and reason counts. Native technical rows hold field-level availability and source references. Full observed histories can be much larger than latest-only output.

Evaluator folders contain the run manifest, complete resolved configuration, stream and invocation identities, checkpoint lineage, optional latent state and separate intervention and attribution records. Public folders contain an allowlisted, independently random dataset identity, observable schemas and no branch mapping. The public membership projection omits the private share fixture reference. File seals and exact-set verification detect corruption within controlled local directories. Atomic rename makes a completed run visible at once. Preserve failed or incomplete stages separately when needed for audit.

The handoff copies only the verified public subtree. By default frozen scoring requires a Linux Landlock worker on x86-64 or ARM64. The OS rule admits read-only access to the copied public root. A separate probe verifies public reads and denial of the evaluator root, truth root, private configuration, parent enumeration and path escapes. Scoring receives only the public root and the frozen method inputs. This boundary protects against unintended evaluator-data access by the fixed scorer. Broader hostile-code containment is outside scope. If no supported restriction is available, C11 stays BLOCKED. Use `--illustrative-unrestricted` only for an explicitly labelled public-only demonstration; it supplies no isolation evidence. [Linux Landlock documentation](https://docs.kernel.org/userspace-api/landlock.html)

Adversarial transformations operate on a clean sealed source and publish separately with a public challenge contract identifier. The mutation recipe and expected and observed responses remain evaluator-side. Challenge admission exercises header shape and order, uniqueness and identity, basis and currency, expected sessions, timestamps, denominators, lookback, and admissible rounding. Clean scoring refuses the challenge contract. The actual TVIE parser is assigned to SDO-04E.

## Qualification

FIXTURE, ADVERSARIAL, MARKET-REF, and MARKET-RICH report typed check records under separate G1–G6 gates. A required non-PASS prevents the scoped profile from certifying. C11 records temporal admission, paired causality, filesystem isolation and frozen prediction integrity separately. A verified pair and the scored public handoff must bind to the treatment under qualification. Native Windows C11 remains BLOCKED. Qualify the intended restricted scoring environment before blind investment-laboratory experiments. The historical return-mechanism studies retain their own source revisions. Performance and large evidence generation remain outside routine CI. No scoped core result substitutes for later financial, target TVIE, full statistical mutation or investment-laboratory qualification.
