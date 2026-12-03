# SDO-03E technical observations

This compiler uses only observable native market bars, initial quotes, exchange sessions and declared universe metadata. Its optional share-count inputs are independent immutable fixtures accepted for benchmark construction only. The independent review approved the indicator origin, IWM capitalization selection and observation clocks described below. The compiler consumes no random numbers. F0 and F4-R use the existing market APIs.

## Usage

Use `iter_native(config, include_warmup=True)` to supply an unfiltered observable record stream. Compile from its initial quote context, then apply the observation window at the compiler. `compile_history(world, universe, calendar, initial_index, records, shares=..., window=(start, stop))` streams bounded snapshots. Use `ObservationCompiler` directly to copy or emit initial fund quotes or to explicitly submit the empty bar group for a missing expected session. `relative_rows(snapshot)` emits sector and SPY comparisons and accepts optional explicit fund role IDs. `Catalogue.load(Path("contracts"))` loads and verifies the three approved CSV contracts. `export_snapshot` returns stock and ETF byte payloads and a field coverage receipt.

## Open weights and proxy NAV

There are fourteen role IDs, eleven sector proxies, broad SPY, technology-sector QQQ and size-tilted IWM. At each regular open, select the fixed active membership using prior usable, available closes. The stock universe is sorted by stable listing ID, which also resolves capitalization ties. IWM takes ceil(30% × eligible count), ranking by previous closing capitalization. It requires complete positive, independently supplied immutable share counts known strictly before the effective session open. The count is at least one for a nonempty universe. The share fixture is used only for benchmarks. Financial CSV fields remain blank. A missing IWM input affects IWM alone. A member missed at the close cannot change weights formed at the open. A missing required prior close or an incomplete current portfolio leg marks that NAV unavailable. A broken NAV chain stays unavailable until prospectively qualified restart is defined. An empty role yields an explicit reason.

With initial NAV 100 USD, each fund compounds the equal-weight sum of constituent simple returns. Weighted open, high and low use the same weights against previous closes. The price basis `synthetic_equal_weight_proxy_nav_usd_v1` identifies an envelope built from weighted constituent extrema. The envelope does not model synchronized intraday prices. Funds use 1,000,000 fixed units, AUM equal to units × NAV and structural zero flows. A fund initial quote has no complete OHLC bar. ETF volume is unsupported. Constituent membership rows retain the effective session, previous-close sources, weight policy and share input references where relevant.

## Indicator support

Local technical index zero is the first complete bar at calendar index −W+1. The separately available initial close at −W supplies portfolio context only. It does not contribute to close-only indicators or seed the first TR, RSI or directional change. Consequently there must be 274 warm-up calendar sessions for 273 complete warm-up bars.

| Field | First valid local index |
|---|---:|
| SMA20 / SMA50 / SMA200 | 19 / 49 / 199 |
| Simple returns | 1 / 5 / 21 / 63 / 252 |
| Momentum10 | 10 |
| Donchian20 and Bollinger20 | 19 |
| Prior-channel comparison and 21-bar extrema | 20 |
| 252-bar extrema | 251 |
| Relative volume from previous 20, ETF log-volatility20 | 20 |
| Traded value30 | 29 |
| RSI14, ATR14, DI14, ATR percentage, signed DMI balance | 14 |
| ADX14 | 27 |
| SMA50 distance in ATR units | 49 |

The true first change is between complete bars 0 and 1. Directional movements require strict dominance, so equal movements give zero DM. Wilder uses the arithmetic mean for its seed and then the one-step recurrence. Valid flat RSI is 50. A valid zero ATR sets both DI values to zero and a valid zero DI sum sets DX and signed balance to zero. The compiler masks undefined denominators. Missing or invalid price bars reset price-dependent history. Invalid or absent stock volume resets volume support without changing price history. The rolling ring holds 253 slots per entity, and causal replay of earlier observable bars reconstructs it and all recursive states after restart. Market checkpoints alone cannot restore the compiler.

## Availability, basis and export

Stock technical observations become available at close +20 minutes and fund observations at close +25 minutes, or later when the source clock requires it. Default CSV evaluation uses close +30 minutes in UTC from the actual regular-session calendar. For later released inputs an eventual native observation carries its later timestamp. An explicit earlier cutoff yields a missing observation. Missing expected exchange sessions reset support. Exchange closures do not create a gap.

Relative observations compare aligned same-world, same-currency and calendar-qualified returns through `synthetic_usd_price_only_v1`. Scientific stock and fund bases stay distinct. Rolling levels, rolling changes in percentage points, log-spread changes and direct endpoint returns remain separate. An adjacent return requires consecutive calendar indices. A missing benchmark leg affects only that comparison.

An available direct endpoint return uses the later source availability for `available_at`. Its `observed_at` is the latest of that derived availability, either source observation time when present, and the explicit evaluation cutoff when supplied. All output observation times are in UTC. A cutoff strictly before either source availability makes the return unavailable. The source session dates and return-window anchors remain the economic dates.

The stock and fund CSVs use the exact 113 and 20 column contracts and emit finite numerics in .15g with rates in percentage points, UTF-8 without BOM and CRLF. The DATA-01 synthetic fixture sector captions provide the reviewed generic label for each role. The Finance caption is shared by the fictional XLF and XLRE fixture labels. Native sector identity retains the distinct roles, and unsupported provider industry classifications remain blank. USD companions require an available parent field. Valuation, finance and withheld columns stay blank. These artifacts cover header and serialization compatibility only. [Accepted scoped conventions](SDO_DECISION_REGISTER_v1.0.2.md) · [Data contracts](SDO_DATA_CONTRACTS.md)
