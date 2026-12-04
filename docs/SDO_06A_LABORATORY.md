# Investment Laboratory

SDO-06A freezes research protocols and produces reproducible shadow-evaluation reports from qualified synthetic observations. Each dataset is qualified for its declared evidence scope. A completed report does not confer G6 or INVEST-LAB certification. The included development controls exercise the procedure. They carry no holdout evidence or claim about investment performance.

Independent review accepted the method identity, observable input, custody, ranking, outcome, censoring and paired-world comparison conventions described here for engineering procedure and development research.

## Roles and custody

| Stage | Inputs | Artifact or action |
| --- | --- | --- |
| Freeze protocol | ADEMP definition, cohorts, method requirements and parameters, rules and resource bounds | Content-addressed protocol with method, implementation, and dependency identities |
| Prepare or reuse | Previously qualified cutoff-limited blinded view | Existing SDO-05B projection and trusted receipt, with exact method scope, cutoff, interval, validator, lock and underlying source inventory |
| Register dataset | Projection receipts and curator's native outcome manifest identity, with generator and tree, model version, population, and scoped evidence | Private dataset registry record |
| Score and freeze | Admitted projection and fixed installed method | One immutable score artifact per dataset, cutoff and method plus an ordered set seal |
| Evaluate and report | Complete set seal and evaluator-controlled native bars, sessions and event records | Immutable per-world metrics and paired comparisons |

Outcome roots, scope designations, mechanism and world mappings, source provenance and reports stay in the evaluator's workspace. The worker receives the projection root, exact expected content hash, fixed method and parameters, and an opaque invocation token. Its filesystem is restricted using the existing Linux Landlock worker. The projection root excludes the original information tape, other treatments, future views, and the evaluator's ledger. On native Windows, the restricted path gives `IsolationUnavailable`. Passing `--illustrative` opts into a separate trusted public-input procedure. It cannot admit a holdout. Keep the evaluator's workspace and all private identities outside any worker root.

The curator supplies the dataset qualification claims and expected native manifest digest from existing admission. Registration records these claims. For development runs, the evaluator opens and verifies the native artifact only after all methods at all declared cutoffs freeze. It checks exact content provenance, qualified calendar clocks and listing joins, and reconciles available projected closes with the native bars when the experiment requests close inputs. The curator remains responsible for the treatment mapping and scientific evidence scope.

Confirmatory protocols can be recorded as proposals. All confirmatory execution returns **BLOCKED** before dataset admission, scoring or publication. Caller-supplied PASS verdicts, empty limitations and evidence digests cannot establish a holdout cohort. SDO-06B requires evidence-bound admission for an independently qualified, untouched holdout roster before confirmatory use.

Use the reviewed source and dependency revision in the receipt. The unchanged SDO-05B projection representation can be reused with the declared supported validator revisions; changed schema, validator, lock, field scope or content requires a new qualified receipt. Reopening verifies the sealed projection, without repeating full source verification or regenerating histories. Multiple methods reuse one immutable view per cutoff per invocation. Once reopened, the admitted in-memory copy stays fixed even if the file on disk changes. Each new restricted worker independently checks the original content digest.

| Method | Observable inputs | Scope |
| --- | --- | --- |
| Observed close | Qualified close in USD per share, one session | Existing descending ranking |
| Reported revenue | Qualified TTM revenue in thousands of USD, one session | Existing descending ranking |
| Close-return diagnostic | Complete qualified 30-session close window in USD per share | Existing last-close/first-close simple return, with ineligible incomplete histories |
| Independent random | Qualified close eligibility, one session | Fixed separate method seed, evaluation time and listing identity |
| Frozen TVIE | Exact supported TVIE v1.7.4 consumer at `6b4bc94efd52fdb97d48d7337dbfa526272537aa` | **BLOCKED** pending a qualified projection and restricted application adapter |

The experiment rules bind every method and its parameters. Ties use the ascending listing ID. Rows have the original observation references, score, rank, listing identity and alert clock. The prediction envelope binds the runtime, isolation, protocol, admitted source view, projection, cutoff and roster. Each result is compared with the deterministic ranking over the trusted admitted view. Resuming verifies completed units and freezes only missing units. Every admission and report remains bound to the same immutable inputs. Predicted row counts, alert detail counts, cutoff count, score units, world count and native bytes per world have explicit bounds. The evaluator processes one native outcome artifact at a time.

## Timing, labels and measures

Scenario labels use the recorded scheduled-open activation and positive attributed intervention component. A label denotes an assignment with a qualified activation. The forward outcome is measured separately. Earnings labels use qualified events with a positive observable score and an actual release preceding the first qualified regular open. Private mechanism assignments and latent inputs remain in evaluator custody. Each listing and activation is one eligible case when at least one of its roster and next-open pairs falls within the frozen matching window.

Each alert is stamped at the admitted cutoff. Execution is at the first regular open after the cutoff, on the next session, when the listing has an executable bar. Earnings matching also requires the release to be public by the alert time. The evaluator chooses the nearest eligible activation, then the earlier session and lexicographic event ID on ties. Early, on-time and late refer to execution versus activation in regular-session units. The first match is a detection. Later matches to the same event/listing are repeats and consume precision denominator and daily alert capacity. Alerts without a qualifying match are false when the next open is in scope. A cutoff with no qualified next open or missing executable listing bar is unassessable. Its roster and alerts are reported separately from negatives and excluded from precision.

Precision uses distinct detections divided by assessable alerts. Recall uses distinct detections divided by eligible event/listing cases. Coverage uses scored roster slots divided by all eligible roster stock-days. False-alert burden uses false alerts divided by all eligible roster stock-days. Daily counts include zero-alert cutoffs, with nearest-rank median, 95th percentile and maximum. Zero denominators yield null. Forward returns are close-to-entry-open log differences over the frozen complete forward windows. Missing bars censor a window. Opening gap and activation-session intraday response are reported separately from executable returns. The opening gap does not accrue to a strategy entering at that open. No transaction-cost or realistic trading profit claims follow.

Each paired comparison gives the mean of candidate-minus-baseline differences per world and a seeded paired-world percentile bootstrap interval when at least two worlds support the metric. Unsupported pairs are counted explicitly. The fixture intervals describe a small engineering example. For a scientific test, the frozen protocol must specify its practical margins, multiplicity and precision design.

## CLI

Run from a clean SDO checkout with its locked environment. Installed uses can supply verified `--revision` and `--lock` before the subcommand. The `procedure_protocol.json` and `dataset_declaration.json` in the review ZIP illustrate the input shapes. Dataset roots in the examples are private evaluator paths. Use `prepare` for new compatible scopes and the existing trusted receipt when the scope already matches.

```text
sdo lab <private-workspace> freeze <protocol.json>
sdo lab <private-workspace> prepare <protocol-id> <qualified-view> <new-receipt.json>
sdo lab <private-workspace> register <dataset-with-receipts.json>
sdo lab <private-workspace> run <protocol-id> <dataset-id> [<dataset-id> ...] --max-new 2
sdo lab <private-workspace> run <protocol-id> <dataset-id> [<dataset-id> ...]
sdo lab <private-workspace> report <plan-id> <report-id>
```

Use the same dataset roster, protocol and execution mode to resume. The report can be published only after all candidate and baseline scores are sealed. The generated development example can be rebuilt with the qualification command from the review package. Regular experiments reopen retained worlds and projections.

## Preserved SDO-05B evidence and continuation

The matched trusted-process results were 32.2875 to 0.0232 s for median simple ranking and freeze, 15.9040 to 0.0199 s for median prediction verification, 0.2476 s for 10 sequential freezes, 0.2028 s for 10 verification calls, and 0.5991 s with 98.02 MiB peak for the 30-session reopen, freeze and verification exercise. These results cover the measured workloads. The laboratory separately measures worker startup and transport, scoring, reopen, publication, outcome work and reporting.

In the original SDO-06A hosted Linux development replay, resuming the final 17 score units spent 7.3401 s in restricted worker startup and transport and 0.0205 s in actual restricted scoring and admitted reading. Batching compatible methods within one cutoff-limited restricted invocation is a potential future optimization. [Original SDO-06A Linux measurement](https://github.com/ivobog/market-synthetic-data-ocean/actions/runs/47413015215/job/145321279177)

S10 stays PASS in its measured scope. S07/S08 stays INCONCLUSIVE with world 001 complete out of 80. Standard cold G5 remains FAIL. Long and scale workloads remain NOT_RUN. Exact historical replay remains INCONCLUSIVE. C08 and C10 retain their recorded limitations, native Windows C11 remains BLOCKED, and complete INVEST-LAB certification remains pending.

The continuation is a separate computation campaign. Reuse the original private frozen plan and output root from the SDO-05B review evidence. The expected execution revision is `be00c31db222a081df9a391bfba2c680d64a6a3d`.

```powershell
git worktree add --detach <separate-checkout> be00c31db222a081df9a391bfba2c680d64a6a3d
Set-Location <separate-checkout>
uv sync --locked --group dev
uv run --locked python research/confirm_s07_s08.py run <retained-run-root> --manifest <original-private-plan.json> --budget-seconds <approved-seconds>
```

The first world took 428.742 s and retained 530,638,405 bytes, about 506.06 MiB, with 1,512.75 MiB peak worker memory. At that rate, the remaining 79 worlds require about 9.41 hours and 39.04 GiB of new retained space. Before launch, check actual free space on the output volume for at least the estimate plus the runner's 4 GiB reserve and any operating headroom for staging variance. The runner checks free space and its 768 MiB available physical-memory reserve between worlds and within the campaign. It revalidates the frozen plan and completed output hashes and skips world 001. Preserve its existing raw records and seed commitments. [SDO-05B science record](../research/SDO_05B_SCIENCE.md)
