# SDO-04A accounting ledger

The ledger models a fictional USD nonfinancial operating company with one share class. The accounting basis is `sdo-operating-accounting-usd-v1` and the mechanism is `sdo-ledger-v1`. Period closure produces evaluator-only records. Public releases, ratio compilation, economic drivers, and integrated TVIE financial fields belong to later packages.

## Transactions and accounts

Balances and postings use integer USD thousands. Debit movements are positive and credit movements are negative. Journal amounts are unsigned, and the versioned posting matrix determines both sides and the cash-flow classification. Nonzero assets and treasury equity have debit balances. Payables, debt, contributed capital, and revenue have credit balances. Retained earnings can carry either sign. Expense and revenue accounts are temporary. The statement reports assets, liabilities, revenues, and expenses as positive magnitudes where applicable, equity with its economic sign, and signed cash flows. Treasury equity is a positive deduction in the balance-sheet presentation.

| Journal operation | Debit | Credit | Tag |
|---|---|---|---|
| Credit sale | Receivables | Revenue | NONCASH |
| Customer collection | Cash | Receivables | OPERATING |
| Inventory purchase | Inventory | Payables | NONCASH |
| Cost of goods sold | COGS | Inventory | NONCASH |
| Supplier payment | Payables | Cash | OPERATING |
| Cash operating costs | Opex | Cash | OPERATING |
| Depreciation | Depreciation | Net PP&E | NONCASH |
| Capital expenditure | Net PP&E | Cash | INVESTING |
| Interest payment | Interest | Cash | OPERATING |
| Income tax payment | Tax | Cash | OPERATING |
| Constrained draw | Cash | Debt | FINANCING |
| Debt repayment | Debt | Cash | FINANCING |
| Share issuance | Cash | Contributed capital | FINANCING |
| Share repurchase | Treasury equity | Cash | FINANCING |
| Dividend | Retained earnings | Cash | FINANCING |
| Revenue close | Revenue | Retained earnings | CLOSING |
| Expense close | Retained earnings | Expense account | CLOSING |

Explicit zero economic entries reserve their transaction IDs and change no balance. Voluntary share trades require positive posted consideration. The ledger reserves system transaction IDs for authorized draws, reference tax settlement, and fiscal closing. Native amounts, signed balances, and statement monetary totals have a magnitude limit of 10¹⁵. Outstanding shares range from 1 through 10¹² native thousand-share units. Booleans and floating-point monetary inputs are rejected. Decimal transaction prices support up to twelve fractional digits in the admitted domain. Cash consideration and positive-pretax tax at 21% are rounded once using half-even before posting. Reports derive tax and cash from the amounts actually posted.

`Opening.reference()` supplies independently stated signed accounts, 10,000 thousand shares, and prior quarterly sales of 30,000. The opening identity is 78,000 assets, 28,000 liabilities, and 50,000 equity. Its credit basis of 120,000 annualized prior sales is an opening assumption. Explicit alternative opening accounts must already reconcile. Closing derives equity from its own accounts.

## Accepted period and share-day convention

A fiscal quarter is a month-aligned UTC date interval `[start, end)` of three months. Consecutive periods share the prior closing and next opening boundary. Transactions within a period are chronological, and caller order governs equal timestamps. The final microsecond of the last day anchors private fiscal closing and its noncash temporary-account entries. A transaction stamped exactly at the exclusive boundary belongs to the next quarter.

A share action includes a stable action and journal reference, positive share quantity, exact price, price basis, source reference, and UTC known-at time. The quote must be known by the effective instant. The effective UTC date receives the new share count for that full day. Share weighting has daily resolution. Each remaining date in the interval contributes one share-day. Actions on the next period boundary contribute to that next period. The action and cash posting settle atomically. The ledger keeps exact share-days and the reduced basic-EPS rational. Float64 values are for the final presentation of weighted shares and basic EPS. Price inputs are explicitly supplied for the fictional issuer. The source reference and clock are validated as input lineage. Coupling the issuer to market observations remains an integration obligation. [Accepted accounting conventions](SDO_DECISION_REGISTER_v1.0.4.md)

## Accepted financing sequence

Use `post` for transactions that already occurred with the represented funding. Use `pay` to attempt a set of obligations at one UTC timestamp with a declared floor. The system verifies identity, chronology, debit and credit feasibility, and share availability before deciding how to fund the batch. A draw covers the exact difference between available cash and accepted payments plus floor. Capacity is the positive remainder under total debt of twice the positive last disclosed annual revenue. A known-at time and source reference accompany the input. A lower limit leaves existing debt outstanding and can eliminate new capacity. A receipt exposes that condition.

If total requirements exceed available cash and capacity, the batch declines whole discretionary items in the accepted order **repurchases, dividends, discretionary capital expenditure**. It declines earlier listed items first within a category. Accepted obligations retain their original posting order. This policy covers scheduled obligations in the current batch. Forward-looking treasury management remains outside its scope. If mandatory payments or the declared floor still cannot be funded, the receipt identifies the attempted obligations and shortfall, the batch posts nothing, and the issuer ledger enters terminal distress. Earlier actual transactions remain in the journal. Only completed periods receive statements. The same policy applies to automatic cash tax at close.

Accounting validity, funded liquidity, and economic equity are recorded independently. A funded company can have negative retained earnings or negative equity. A balanced company can fail a payment. The independent auditor reconstructs amounts, account sides, cash flows, share-days, financing, and statement components from the native opening and journal. It exercises the nine R7 mutations, including EBITDA and the balanced assets/equity mutation that exceeded the original R5 checker coverage.

The auditor uses the journal prefix at the payment receipt's offset to check the sequential noncash effects of every proposed obligation, including declined and unfunded items. A temporary negative cash balance is allowed during that check. Posted share actions have separate native records. An unposted repurchase receipt retains a proposed posting and its action reference. The quantity, execution price, price basis, source and known-at time are absent, so the auditor cannot independently verify the share-count effect, price lineage or rounding for that unposted action.

## Usage and private evidence

```python
from datetime import UTC, date, datetime
from sdo.finance import Facility, FiscalQuarter, Ledger, Opening
from sdo.finance.oracle import audit_company

quarter = FiscalQuarter.from_start(date(2024, 1, 1))
at = datetime(2024, 1, 1, tzinfo=UTC)
opening = Opening.reference()
book = Ledger("world:SYNEXAMPLE", "issuer:SYN000001", opening, quarter,
              Facility.reference(opening, at))
book.post(book.entry("sale:one", at, "sale", 1000))
statement = book.close()
checks = audit_company(book.records(), expected_opening=opening)
```

`Ledger.history` holds immutable typed commands. `Ledger.replay` recreates accepted entries, cash plans, share actions, and independent fiscal close boundaries. Replaying a later quarter preserves earlier canonical rows. `publish_ledgers` streams ledgers sorted by world and issuer through the existing atomic publisher. `audit_artifact` verifies the file manifest and reconstructs each issuer from the sealed native tables. The native tables are rooted at `truth/finance/`. They contain openings, journal entries, share actions, financing receipts, account closings, and private statements. Finance artifacts have no public dataset manifest. The public allowlist and TVIE compatibility projection remain unchanged.

The implementation covers deterministic C03 and the ledger portions of C07. C01 covers native identity and typed inputs, C08 covers replay and period continuity, C13 covers canonical evidence, and C14 covers sealed private publication and interruption. Full FINANCE certification remains outstanding. [Mathematical reference §7](SDO_MATHEMATICAL_REFERENCE.md#7-accounting-and-company-economics) · [Native contracts](SDO_DATA_CONTRACTS.md#2-native-records-and-keys) · [Validation specification](SDO_VALIDATION_SPECIFICATION.md#3-deterministic-check-catalogue-required-where-applicable)
