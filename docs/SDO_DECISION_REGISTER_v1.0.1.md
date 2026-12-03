# SDO Decision Register v1.0.1 — SDO-03D amendment

**Status:** accepted for the declared experimental scope, 2026-12-03. This amendment records the independent review of PR #3 at `15be3ee1619384f7b0e570fbbe4ec70d3aa14b85` and applies to D07, D15 and the cap-policy portion of O01. The imported v1.0 baseline and its historical dispositions retain their original wording and provenance. [Decision Register v1.0](SDO_DECISION_REGISTER.md)

| Decision | Accepted scope |
|---|---|
| S06 variance cap | Retain 25v as the F4-R engineering default, 9v and 100v for sensitivity, and uncapped F4 as a return-only research control. The decision reflects the measured aggregate variance effect, passing matched-cap contrasts and tested price-domain behavior. |
| F4-R range reference | Use beginning-of-session conditional issuer volatility from the current latent component variances, current regime scales and issuer factor loadings. Exclude the realized shock and next-session variance. |
| Advanced gap and volume | Use independent standardized bounded-uniform innovations `sqrt(3) * (2U - 1)`. F0 retains its Gaussian gap and volume innovations. The advanced observation distributions are illustrative and mathematically admissible. |

The 25v cap activated 903 times across 50,960,000 observed component updates, with activations in all 80 confirmatory worlds. Relative to the uncapped reference, the ratio of world-mean return variances gives a reduction of approximately 0.223%. All seven mechanism contrasts were independently recomputed and accepted. Individual-world effects, protocols, results and provenance remain in the original evidence. The acceptance sets no universal cap-frequency threshold and makes no empirical calibration claim. Full MARKET-RICH certification remains pending. [Advanced market implementation](ADVANCED_MARKET.md#accepted-s06-policy) · [Independent review PR](https://github.com/ivobog/market-synthetic-data-ocean/pull/3)
