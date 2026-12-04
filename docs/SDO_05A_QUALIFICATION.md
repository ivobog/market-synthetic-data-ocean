# SDO-05A scoped qualification and blinded handoff

The publication contract `sdo-integrated-scoring-view-v1` supports a contiguous selection of retained snapshots for one private treatment ending at an exact evaluation cutoff. Its file set is declared by the session list. The scorer receives only the opaque directory, the fixed 113/20 TVIE schemas, native typed stock and proxy rows, their CSV counterparts and a projected tape of eligible publications. The view retains clocks, validity, reason, unit and basis. A published schedule may describe a future planned date. The corresponding release, actuals and later vintages remain subject to their own publication clocks.

The evaluator independently admits the original compatibility dataset. It reuses the immutable receipt to select byte-verified entries and publishes the minimized view in a separate directory. A per-view private HMAC key aliases source references. A paired invariance control explicitly shares its opaque namespace and key to compare byte equality. The scorer receives neither the key nor the original archive provenance. A scoped proof binds the view digest, method, evaluation cutoff and frozen predictions. This preserves reusable data access for other qualified methods without generating new histories. The trusted evaluator controls publication roots and private input paths. Linux Landlock provides the scoped read restriction. Native Windows isolation remains BLOCKED.

Use Python 3.12 and the source checkout to collect the compact chain and run the frozen pilot locally.

```text
uv sync --locked --extra verification --group dev
uv run --locked pytest -q -s tests/test_integrated_qualification.py tests/test_blinded_admission.py
uv run --locked python research/qualify_integrated.py <new-evidence-directory>
uv run --locked python research/qualification_challenges.py <new-pilot-directory>
```

For retained representative inputs, pass `--standard`, `--paired` and `--treated` with the existing sealed artifact paths. Assemble scoped profile results with `--assemble-only` and the recorded proof inputs. Each supplied proof file keeps unique content provenance. The standalone consumer script reuses the documented TVIE runtimes and the newly projected CSV pair. The input to that probe is an approved fictional diagnostic source and its output includes the consumed view. The two ranking methods are cutoff-integrity probes.

## SDO-05B and SDO-06A execution inventory

- Preserve S01–S06 and both S09 cohorts. Reuse original generator and model identities. Reuse unchanged financial histories and paired 04E archives after matching their complete seals and original scopes.
- Execute frozen S07/S08 on fresh inputs using the original efficient null and paired response sequencing. Keep the expected-margin applicability to the original S09 scope. Run the reserved S10 confirmation on fresh evaluator-sealed seeds and the separate challenger. Keep world-level evidence and exact denominators.
- Budget at least 80 independently generated F4-R worlds for S10. At 625 issuers and 1,500 generated sessions per world, one float64 return field alone is approximately 7.15 MiB per world or 0.56 GiB across 80 worlds. This excludes factor truth, diagnostics, the independent challenger and file-format overhead. Generate one world at a time and measure resident working set before choosing an execution batch size. The retained 625-issuer daily export is hundreds of MiB per dataset. Measure timing and size for the full analysis before materializing paired copies.
- Profile cold generation, semantic admission, cutoff-view construction, reopening, scoring and prediction freeze as distinct operations. Preserve all failed historical performance runs and their original boundaries. Match frozen TVIE replay on 2, 5 and 30 snapshots, including CSV read/digest, fresh calculation and archive restore, with separate memory and runtime verdicts.
- Carry immutable digest receipts, cutoffs, provenance, bounded selection and phase-specific memory measurements into the SDO-06A dataset-store design. Integrated checkpoint restoration, broader intervention applicability, final G5 and G6 require their own evidence.
