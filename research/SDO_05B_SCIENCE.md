# SDO-05B study execution and evidence scopes

The accepted S07/S08 and S10 protocols retain their original estimands, model identities, eligibility and statistical thresholds. SDO-05B changes how the studies are sealed and executed. The review package distinguishes development, original pilot, retained qualification, and confirmation.

| Study | Accepted scope | SDO-05B execution |
| --- | --- | --- |
| S01 | F0 reference, including the original return-only scope | Preserve and reuse within the original configuration |
| S02–S06 | F4-R return mechanisms, cap sensitivity and applicable price-domain evidence | Preserve model-specific evidence. Broader integration stays separately qualified |
| S07 | F0 raw lag-1 equivalence and efficient event post-60 equivalence | Frozen 80-world confirmation |
| S08 | PEAD and reversal directional practical margins and evaluator risk-oracle equivalence | Same 80 worlds paired across the unchanged treatments |
| S09 | Actual-only and B01 correction, and the independently qualified expected-margin study | Preserve both original scopes and source identities |
| S10 | Six families on intact F4-R worlds, graded curves and independent F6 challenge | Frozen 80-world reference and 20-world descriptive challenger |

## Pre-confirmation execution record

S07/S08 retain the registered SHA-256 seed lanes for the confirmation phase, independent of the pilot lanes. The original return-only market transitions, independent risk contribution check, event ranking and complete post-60 analysis are retained. Each world creates one admitted economic and information history for the paired responses. Save raw returns and background arrays and the prespecified event fields, including day zero and the post-60 endpoint. An incomplete cohort is descriptive. The full analysis uses world replication, the original 90% interval/TOST for equivalence and Holm correction on the two original directional families.

S10 uses fresh, independently drawn 128-bit market and mutation lanes allocated before execution. The evaluator keeps the sealed assignment separate from any public scorer data. Each mutation family and strength has its own prespecified lane within a world. The F6 cohort has separate market lanes and 20 planned worlds. Its scope is descriptive and includes no similarity threshold. The cap remains F4-R's original cap. The two-sided exact confidence bounds, the 90% detection and 80% lower-bound criteria, the 40% intact-warning upper bound and the regime-support rule are unchanged. The any-flag frequency counts a world once when any supported detector flags. The regime contrast reports its missing support separately. A missing mutation target is excluded from detection support.

The accepted starting 80 worlds are the planned inferential unit, with precision assessed using the approved exact bounds and world-level sampling uncertainty. Prespecified intervals, support and practical margins govern the interpretation. Sequential execution uses operational wall-time and disk/memory reserves applied at world boundaries or during guarded generation. These limits do not depend on an observed result. An incomplete cohort reports its executed and frozen replication counts. Each completed world retains its source and cohort hashes. Incomplete attempts remain separate from completed worlds.

```text
uv run --locked --extra research python research/confirm_s07_s08.py freeze <private-plan>
uv run --locked --extra research python research/confirm_s07_s08.py run <results> --manifest <private-plan> --budget-seconds <budget>
uv run --locked python research/qualification_challenges.py confirmation freeze <private-plan>
uv run --locked python research/qualification_challenges.py confirmation run <results> --manifest <private-plan> --budget-seconds <budget>
```
