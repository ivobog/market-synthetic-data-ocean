# SDO-04B company economics and actual observations

This model represents fictional USD nonfinancial operating companies. The 04A journal is the source of private fiscal statements. The economic model, journal, terminal states and financial observation tables are evaluator evidence. The technical public allowlist and TVIE exports keep their existing scope.

## Model and streams

`Economy` binds the version `sdo-company-economics-v1`, a fixed January 1 UTC fiscal origin, an opaque world identifier, the root seed and optional shared and capital-investment settings. The default history is 12 quarters. Requests can extend the same origin to 24 quarters or beyond within the supported bounds. Technical windows have their own clock. The accepted 273 complete bars still require 274 warm-up calendar sessions.

| Input | Version 1 rule |
|---|---|
| Opening scale | Independently keyed discrete uniform from 5,000 through 30,000 basis points. Apply to reference accounts, sales and shares with half-even rounding. Set contributed capital once to the signed opening residual. |
| Revenue | Growth trait uniformly from −0.03 to +0.06 per quarter. Revenue state is 0.55 times its predecessor plus an independent Gaussian innovation with SD 0.035. |
| Planned and realized revenue | Sum log prior **posted** revenue, issuer growth, current shared influences and updated revenue state. Exponentiate that signal for the plan. Add the independent late shock before exponentiating realized revenue. Draw the late Gaussian with SD 0.04 from its dedicated stream until in [−0.20, +0.20]. Round realized revenue for the sale posting. |
| Shared macro and sector | Default both zero. Optional zero-mean Gaussian innovations have declared SDs. Common values are keyed by world or sector and calendar quarter. Market price factors supply no inputs. |
| Gross margin | Starting uniform [0.20, 0.60]. Add independent quarterly SD 0.025 Gaussian innovation to the previous margin target and bound to [0.05, 0.85]. Posted sales and COGS determine actual reported margins. |
| Cash operating expense | Base uniform [0.15, 0.45] plus fresh SD 0.02 Gaussian noise, bounded to [0, 0.80]. |
| Working capital | Persistent AR center uniform [0.32, 0.38]. Inventory and payables centers each uniform [0.27, 0.33]. Independently add uniform [−0.04, 0.04] to each quarterly center. Receivables use posted sales, inventory uses posted COGS, and payables use planned purchases. |
| Capital expenditure | Default 4% of posted sales. Optional independent uniform issuer spread about 4% and Gaussian quarterly rate shock. Bound the resulting rate to [0, 0.20]. |
| Depreciation, interest, tax | Opening PP&E divided by 40, opening debt divided by 80, and existing ledger tax of 21% of positive pretax income. |

Each trait has its own semantic purpose. Quarterly draws use the fixed world and fiscal origin namespace, a distinct component, issuer or shared scope, and the absolute quarter date. A draw for one component consumes no draw from another. Revenue state starts at zero. Working capital uses the exact 04A balances. Targets are rounded before computing feasible purchases, collections and supplier payments. Half-even posting uses exact rational arithmetic over the decimal coefficients represented by the modeled values. The mathematical target remains private evidence. The ledger records the actual amount.

## Settlement and availability

The issuer posts the sale at fiscal day offset 7, the credit purchase and COGS in that order at offset 14, collection at 21 and depreciation at 22. Offset 28 settles supplier payments, operating costs, interest and discretionary capex using a single constrained batch and a zero declared floor. The 04A ledger applies the accepted priorities and atomic funding. There is no future tax reserve. Automatic tax is considered separately at private quarter close under the same credit rules. Unfunded mandatory payments or tax end progression. Earlier postings and the distress receipt remain. Later requested periods are censored. Prices can still exist without an ordinary qualified finance observation.

Explicit same-issuer annual revenue inputs can update the facility at their qualified UTC availability time. The inputs carry a fiscal year and source reference. Private statements never change the facility. The latest qualified basis persists. Before any replacement becomes known, opening annualized prior sales are the labeled basis. Publication fixtures are deliberate evaluator inputs. No future scheduler is implied.

`DisclosedQuarter.bind` requires a compatible closed report, its digested transaction journal and an availability time after private close. The compiler admits only availability at or before evaluation. The latest eligible balance sheet supplies stocks. TTM needs exactly four consecutive eligible periods ending at the latest eligible quarter. FY0 uses the latest complete calendar fiscal year. TTM YoY needs eight consecutive records. Missing or conflicting input does not fill gaps. Weighted EPS sums exact share-days and days before division. TTM and FY0 include dividends from qualifying journal movements, including an actual structural zero. Historical growth requires positive prior value and a nonnegative current value. Positive to zero gives −100%. Negative crossings suppress the ratio while retaining the absolute change.

Native dollar totals are USD thousands, share counts are thousands, price and EPS are USD per share, fractional rates are fractions, and multiples are dimensionless. Leverage uses positive TTM EBITDA. Interest coverage uses positive TTM interest. Payout requires positive TTM net income. Negative net debt and earnings yield are valid. Market cap uses a qualified unadjusted USD close and effective, causally known outstanding shares. EV adds disclosed debt and subtracts disclosed cash. EV/EBITDA requires positive EV and EBITDA. Price-dependent rows retain the market session and available source clocks. Ratio output carries the exact numerator and denominator. Unsupported diluted EPS growth, short-term debt, ROIC, Sloan, buyback metrics, forecasts and ratings have explicit masks.

An explicit qualified distress notice suppresses ordinary values from its known-at time. A private event alone cannot alter an earlier as-of view. For the scoped accounting-to-IWM bridge, an explicitly known fixed share count is mapped into base shares at the existing benchmark interface. It must be effective and known strictly before the open. Ranking still uses previous-close capitalization, stable listing order and the ceiling of 30%. Changing capitalization can change membership and downstream IWM values. Other benchmark models retain their original methodology.

The integrated engineering workload uses the existing fictional market roles. Listings with XLF and XLRE labels are explicitly generic operating-company stress fixtures in that workload. The standalone economics study uses nonfinancial sector labels throughout.

The independent review accepted the model, fiscal, availability and fixed-share conventions for fictional use. The corrected S09 analysis uses the benchmark's 35-calendar-day delay from actual terminal distress to notice availability. Ordinary reports follow the existing causal eligibility rules until that notice arrives. The original study protocol and its execution provenance remain available. [S09 protocol clarification](../research/SDO_04B_S09_PROTOCOL.md#post-review-b01-protocol-clarification)

## Evidence and continuation

`CompanyHistory` supports fiscal-boundary deterministic replay. A checkpoint binds the model, trait and recurrence state plus canonical journal and economic digests. Replay reconstructs actual balances, facility and terminal state from the same qualified prefix. Absolute-quarter semantic keys reconstruct the required draw state without copying a mutable generator beyond a quarter. This is a finance-only checkpoint contract.

`HistoryRequest` seals model, issuing population, qualified financing inputs and horizon with exact Git revision and dependency lock. `iter_history_records` checks the identity and artifact manifest, then streams one issuer at a time for later as-of snapshots. Availability and valuation inputs must still be qualified at each new evaluation clock. Warm reuse is measured separately. The independent qualification path starts with retained traits, fixed innovations, original ledger data and explicitly disclosed inputs, and checks recurrence, native postings, chronology, source clocks, accounting and financial observation ratios. Model parameters remain illustrative.

[Accepted decisions and revised cold budget](SDO_DECISION_REGISTER_v1.0.5.md) · [Accounting ledger](ACCOUNTING_LEDGER.md) · [Mathematical reference](SDO_MATHEMATICAL_REFERENCE.md#7-accounting-and-company-economics)
