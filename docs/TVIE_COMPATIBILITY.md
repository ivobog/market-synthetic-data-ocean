# Integrated fictional datasets and TVIE

The SDO compatibility subsystem selects point-in-time financial, forecast, technical and benchmark observations and writes exact-layout CSV pairs over sealed market runs. The dataset contains CSV files, same-order native JSONL field evidence, a 133-column coverage receipt, a shared information directory and two integrity manifests. The separately retained source market artifacts and financial histories retain detailed evaluator evidence. The published dataset uses fictional issuer and role identities and contains only selected public records through its latest evaluation.

Each native field tuple is `[value, status, reason, unit, basis, availability UTC, source references, target]`. Ordinary stock identity and sector fields retain stable IDs. A blank paired currency cell accompanies an unavailable parent. Fields deliberately outside the scientific profile are withheld. See the approved physical catalogue and the concrete receipt for their exact disposition. Missing short-warm-up indicators, distress suppression, unqualified denominator domains and absent projections are recorded by reason.

The independently checked ZIP review evidence includes representative native rows and actual consumer results. The full resident reusable datasets can be consumed one snapshot at a time. CSV reading and archive replay each recheck the relevant source bytes.

## Reproduction

Use Python 3.12 and the locked SDO environment. From the repository root:

```powershell
uv sync --locked --extra verification --group dev
uv run --locked python research/prepare_tvie_compatibility.py <sealed-SDO-04D-standard-directory> <new-output-directory> --mode both
```

The first argument points to the fictional SDO-04D `standard` directory containing `measurement.json` and its sealed source products. With a new source directory and `--generate-retained`, the command deliberately regenerates the fictional source histories through the existing research workload. For repeated evaluation, keep and reuse the published dataset directory. Generation can use the retained economics, existing efficient and PEAD histories, and the admitted shared information. Generating those sources cold is a separate timing scope. The unit-test fixture takes a few seconds and uses three evaluation days around an exact after-close release.

Use a separate checkout of each verified TVIE tag and a fresh interpreter environment per checkout. Install the verified v1.7.4 pinned `prototype/requirements.txt` into each environment for the matched runtime comparison. The harness verifies the clean exact TVIE commit and tree before import.

```powershell
uv run --locked python research/run_tvie_compatibility.py <dataset-directory> <audit-directory> --checkout <disposable-v1.7.4-checkout> --python <disposable-v1.7.4-python> --tag v1.7.4 --mode detail --mutations
uv run --locked python research/run_tvie_compatibility.py <standard-dataset-directory> <performance-directory> --checkout <disposable-v1.7.4-checkout> --python <disposable-v1.7.4-python> --tag v1.7.4 --mode benchmark --treatment efficient
```

Repeat detail mode with v1.7.3 to compare the same qualified fictional inputs. The worker uses `tvie.calculate`, native history metadata and SQLite admission, and the real history-restore API. All database and log paths are disposable. The worker inhibits outbound networking. This probe verifies the approved separate directories and frozen imports and leaves native Windows C11 qualification **BLOCKED**.

## Qualification boundaries

Provider-specific indicators, forecasts and security classifications require separate equivalence evidence. The native technical compiler provides its existing rolling and Wilder values. Financial and real-estate compatibility labels identify role fixtures. TVIE's operational scoring status remains provisional for these uploads. The TVIE releases can replay individual snapshots; this harness compares their returned listing, score and strategy outputs across the saved sequence.

SDO-05B retains full cold integrated profiling, frozen confirmation and final G5. SDO-06A should preserve immutable source digests in the durable dataset store, retain observation and evaluation clocks with each snapshot, support bounded range reads, and journal admission and replay provenance as distinct phases. The compatibility format stores records shared across daily snapshots once per dataset.

## Historical admission and blinded handoff

The independent verifier reconciles historical balances, TTM and FY0 values, and growth during dataset admission. It uses only compatible quarterly reports published for the issuer by the evaluation cutoff. It checks the cited periods, clock, units and basis, and requires missing values when a period block or denominator lacks support. Published terminal-distress notices still suppress ordinary historical values.

The archive described here is a diagnostic integration artifact with named treatments and multiple snapshots. SDO-05A and SDO-06A must qualify a separate blinded handoff with opaque treatment identities and cutoff-limited observables. The scoring view must exclude future snapshots, unpublished information, private truth and response assignments. Qualified immutable reuse and efficient observation access remain requirements. See the [accepted v1.0.8 amendment](SDO_DECISION_REGISTER_v1.0.8.md).
