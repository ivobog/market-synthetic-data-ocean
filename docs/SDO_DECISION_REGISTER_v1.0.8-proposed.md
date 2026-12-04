# SDO decision amendment v1.0.8 proposed

The SDO-04E owner authorization approves sequencing the frozen S07/S08 confirmation into SDO-05B. The original confirmatory seed discipline, 80-world design, exclusions, analysis and acceptance criteria continue to apply. S07/S08 confirmation remains **NOT_RUN**.

## Compatibility conventions submitted for independent review

- The exact 113-column stock and 20-column ETF catalogue is the interchange boundary. The integrated public receipt gives the native unit, clock, basis and source lineage of each observation. The compatibility CSV uses UTF-8, CRLF and finite `.15g` numbers. Decimal roundtrip relative tolerance is `6e-15`.
- TVIE v1.7.3 at `530a8dc9376a444bb1a265dbbbc9f96a7db1d347` remains the frozen regression baseline. TVIE v1.7.4 at `6b4bc94efd52fdb97d48d7337dbfa526272537aa` is the supported integration target. Both use application services in disposable checkouts, scratch directories and SQLite archives.
- Stock availability uses close plus 20 minutes, benchmark availability close plus 25, and evaluation close plus 30. The quote's closing instant remains distinct from the publication instant of a same-day disclosure.
- Fiscal CSV dates are inclusive period-end labels derived by subtracting one calendar day from the disclosed exclusive end. Quarterly consensus requires both metrics for the immediate quarter following the latest admitted financial period, using the same analyst vintages and forecast basis. The analyst EPS binding carries qualified basic FY1 EPS as contextual data. Its native basis remains explicit.
- Flow and balance values declared in USD thousands convert to base USD. Known outstanding shares convert to base shares. Actual capex is positive spending in the consumer's CFO-minus-capex bridge. Dividends crossing the boundary are signed cash outflows. Structural zero retains a populated companion currency when applicable.
- Valuation uses the selected treatment's closing quote and causally known outstanding shares. TTM, calendar FY0/FY1 and rolling NTM retain independent definitions and source vintages.
- XLF uses the Finance classification with Financial Conglomerates, and XLRE uses Finance with Real Estate Development. These are generic operating-company stress fixtures. The compatibility labels select distinct TVIE roles and carry no sector-specific accounting claim.
- TVIE treats generated files on its ordinary import path as provisional exports. The SDO dataset independently declares fictional provenance. The consumer's four provisional assumptions are explicit during the replay only, and its thresholds remain unchanged.

## Pending qualification

Native Windows C11 remains **BLOCKED**. Final integrated G5 and full profile certification remain pending. SDO-04C's 115.29 s median and SDO-04D's 356.2453 s workload and 662.9844 MiB peak are retained scoped cold failures against the 60 s and 500 MiB budgets. The SDO-04D paired PEAD run took 68.1893 s and its market-bar readback took 0.4181 s.
