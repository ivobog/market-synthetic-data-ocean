# SDO Decision Register v1.0.4 — Accepted SDO-04A accounting conventions

The independent review of PR #6 at `8639c18792325e0a9023342e0d80ef5dd588580b` accepted these conventions for the fictional, single-class USD operating-company ledger. This amendment applies to the ledger scope of D05 and D17. The imported v1.0 register and the earlier amendments retain their original wording and provenance.

- Fiscal periods are explicit month-aligned three-month UTC intervals with an exclusive end. An action at the exclusive end belongs to the next fiscal period.
- A share action's effective UTC date uses the new share count for the entire day. Weighting uses daily resolution. Exact share-days and rational basic EPS are retained through final numeric presentation.
- When scheduled obligations in the current batch exceed available funding, decline discretionary repurchases first, then dividends, then discretionary capital expenditure. Preserve caller order within each category. Forward-looking treasury management remains outside this policy.
- Constrained borrowing and atomic payment settlement continue to apply. Unfunded mandatory obligations cause explicit terminal distress, preserve earlier valid postings and suppress the completed fiscal statement.

[Accounting ledger](ACCOUNTING_LEDGER.md) · [Independent review PR](https://github.com/ivobog/market-synthetic-data-ocean/pull/6)
