# **How good is our synthetic universe, really?**

I would describe SDO as **a sophisticated controlled scientific simulator, but not yet a realistic replica of the US stock market.**

That distinction is extremely important.

We have built something considerably more useful than a random stock-price generator. Our companies have accounting histories, cash flows, debt, profitability, analyst expectations, earnings announcements and price responses. Their technical indicators and valuation ratios derive from underlying observations rather than independently generated random numbers.

However, mathematical consistency does not automatically establish economic realism.

To make this assessment concrete, I reopened the actual retained SDO standard dataset containing 625 companies and 113 stock columns, calculated its financial and technical distributions, and examined the implemented economic and market models.

My assessment is based on the actual generated data, not merely the number of passing tests.

## **1. Overall quality assessment**

### **My assessment of current SDO capabilities**

Mathematical consistency

**9.5/10**

Accounting integrity

**9.0/10**

Point-in-time information

**9.0/10**

Controlled causal experimentation

**9.0/10**

Technical indicator realism

**8.5/10**

Market statistical structure

**7.5/10**

Individual company economic realism

**5.0/10**

Cross-sectional market realism

**4.5/10**

Sector-specific economic realism

**2.5/10**

Real-world investment return predictability

**2.0/10**

Qualitative architectural assessment informed by existing qualification evidence and my new dataset inspection. These are not formally measured realism scores.

The strongest aspect is our ability to know precisely **why something happened** in a fictional market.

The weakest aspect is whether the frequencies, economic relationships and distributions of those events resemble what happens in actual markets.

# **2. Individual company level: how convincing is a synthetic company?**

## **What I genuinely like**

Our company is not a collection of randomly generated financial ratios. It is a simplified operating business.

**Economic activity**

Sales, purchases, operating expenses, investments

**Accounting transactions**

Cash, receivables, inventory, payables, debt

Income statement

Balance sheet

Cash flow statement

**Financial observations and expectations**

Revenue growth, margins, free cash flow, EPS, forecasts and valuation

This is one of our best architectural decisions.

If revenue increases, it does not necessarily mean EBITDA, net income or free cash flow increase. Different expenses, working-capital requirements and financing conditions influence the outcome.

The S09 financial research demonstrated this across 50,000 issuer-world histories and 600,000 requested quarterly periods.

| Financial behavior                                    | Recorded occurrences |
| ----------------------------------------------------- | -------------------- |
| Positive net income but negative operating cash flow  | 15,929               |
| Positive net income but negative free cash flow       | 48,103               |
| Negative equity quarters                              | 25,023               |
| Operating margin improvements                         | 275,282              |
| Operating margin deteriorations                       | 274,705              |
| Comparable revenue and FCF growth with opposite signs | 9,896                |

These are economically meaningful combinations, not independently randomized financial fields.

This makes SDO particularly useful for testing whether TVIE correctly interprets conflicting financial evidence.

## **Three actual companies from our dataset**

I selected three companies from the retained January 5, 2024 synthetic snapshot.

## **SYN000450**

Profitable but falling

Annual price performance

# **−43.74%**

Revenue growth

# **+10.29%**

| Financial metric  | Value    |
| ----------------- | -------- |
| TTM revenue       | $300.53M |
| Net income        | $53.86M  |
| Operating margin  | 23.43%   |
| FCF margin        | 16.17%   |
| Forward EV/EBITDA | 13.95×   |

A profitable, growing business whose share price has performed terribly. Useful for testing value traps and potential recovery candidates.

## **SYN000001**

Loss-making winner

Annual price performance

# **+24.28%**

Revenue growth

# **+7.49%**

| Financial metric | Value    |
| ---------------- | -------- |
| TTM revenue      | $316.26M |
| Net income       | −$35.86M |
| Operating margin | −10.57%  |
| FCF margin       | −12.48%  |
| Forward EV/sales | 10.78×   |

A business losing money and consuming cash, yet its share price continues to outperform. Useful for testing conflicts between technical strength and business quality.

## **SYN000611**

Profitable momentum

Annual price performance

# **+74.58%**

Revenue growth

# **+13.97%**

| Financial metric  | Value    |
| ----------------- | -------- |
| TTM revenue       | $452.88M |
| Net income        | $107.31M |
| Operating margin  | 30.57%   |
| FCF margin        | 20.60%   |
| Forward EV/EBITDA | 37.68×   |

Strong business performance accompanied by strong price momentum, but potentially demanding valuation.

Actual generated observations extracted from the SDO-04E standard dataset. The examples were selected to demonstrate contrasting financial and technical characteristics.

Looking at these companies individually, they are quite believable.

You could encounter similar combinations when researching actual companies in TradingView.

**But there is a fundamental weakness behind these convincing appearances.**

# **3. My biggest criticism: business performance and stock performance are insufficiently connected**

This is the most significant economic limitation in SDO today.

Our market generator primarily creates stock returns from market factors, sector factors, issuer-specific random innovations and explicit scenario or earnings-response contributions.

The economic engine generates company revenue, margins, expenses, cash flow and debt separately.

There is a connection through earnings events, but there is no general persistent valuation mechanism that anchors the background share price to the evolving economic value of the company.

I calculated the following Spearman correlations across all 625 companies in the standard snapshot.

### **Financial characteristics versus annual stock performance**

Revenue growth

**0.093**

Operating margin

**0.022**

Free cash flow margin

**0.006**

Expected annual revenue growth

**-0.027**

−1 correlation0+1 correlation

Descriptive cross-sectional correlations from one retained synthetic snapshot, not a prospective return-prediction study.

These correlations are almost zero.

Now, low contemporaneous correlations are not necessarily unrealistic by themselves. In real markets, prices reflect expectations, risk and valuation, not simply current accounting results.

The problem is that SDO's model architecture itself lacks a sufficiently developed long-term economic valuation relationship.

### **Why this matters for TVIE**

Suppose we improve the mathematical calculation of business quality so that it genuinely identifies companies with:

- Sustainable revenue growth.
- Improving profitability.
- Healthy cash generation.
- Low financing risk.
- Attractive valuation.

In the existing synthetic universe, those improvements may have little predictive relationship with subsequent prices outside the explicitly modeled response mechanisms.

Consequently, an excellent fundamental investment method might appear useless.

Conversely, a poor fundamental scoring method might appear just as successful because the subsequent price movements largely follow independent background innovations.

**I trust SDO to test whether a fundamental score is calculated correctly. I do not yet trust it to determine whether that fundamental score predicts superior long-term investment returns.**

# **4. Individual stock-price realism**

Here, SDO performs substantially better.

We have two important daily market models:

- F0, a deliberately simple Gaussian reference market.
- F4-R, a richer market with heavy-tailed returns, conditional volatility, asymmetric volatility responses and changing volatility regimes.

### **Demonstrated market behavior**

**Volatility clustering**

Large fluctuations tend to occur in clusters.

**Heavy-tailed returns**

Extreme returns are more frequent than under a normal distribution.

**Asymmetric volatility**

Negative shocks can increase subsequent volatility.

**Changing market regimes**

Quiet periods alternate with stressful periods.

Conceptual illustrations of mechanisms implemented and tested in SDO, not actual sampled price paths.

We did not merely implement these mechanisms. The S02–S06 studies demonstrated their statistical effects using independent worlds.

For the accepted F4-R configuration, 50 million observed price bars were generated without recorded numerical price failures.

That is a very solid foundation for research involving:

RSI, ATR, moving averages, Bollinger Bands, Donchian channels, ADX, volatility-sensitive thresholds and relative-strength calculations.

## **Where the price model is weak**

The daily candles are mathematically consistent, but their internal structure is simplified.

Volume is largely generated from a base volume, independent noise and the absolute size of the daily return. Event-specific volume mechanisms are available, but we do not have a genuine order book or investor trading process.

Opening gaps, daily highs and lows are constructed from modeled distributions, not simulated intraday trading.

There are no genuine bid-ask spreads, market impact, order execution constraints or trading halts.

That makes SDO good for daily technical research but inappropriate for high-frequency trading, execution optimization or detailed intraday liquidity research.

# **5. Whole dataset level: the real weaknesses emerge**

A single company can look believable. But when we inspect all 625 companies simultaneously, the artificial characteristics become much more obvious.

I independently calculated the distributions of the actual retained standard stock CSV.

## **Financial and technical distributions**

### **Cross-sectional distribution**

625 synthetic companies. Bars represent the middle 50% of the population; whiskers represent the 5th–95th percentiles.

Revenue growth

Median: **4.86%**

Operating margin

Median: **7.29%**

FCF margin

Median: **3.82%**

Annual stock return

Median: **1.69%**

RSI (14)

Median: **49.01**

ATR % (14)

Median: **1.97%**

The revenue growth and profitability distributions are sufficiently diverse for testing financial formulas.

However, several other measurements are suspiciously homogeneous.

## **Problem A: Company size diversity is poor**

### **Market capitalization distribution**

Below $1 billion

**106 companies**

$1–10 billion

**519 companies**

Above $10 billion

**0 companies**

Smallest company

# **$370M**

Largest company

# **$6.74B**

There is no synthetic equivalent of Apple, Microsoft or Nvidia in this particular dataset.

Our opening economic size distribution is relatively narrow. It is designed to create manageable operating-company fixtures, not to reproduce the enormous differences between micro-cap companies and mega-cap corporations.

This matters greatly for:

- Market-cap weighting.
- Liquidity filters.
- Small-cap versus large-cap comparisons.
- Benchmark concentration.
- Size-dependent valuation.
- Stock opportunity capacity.

The synthetic SPY, QQQ and IWM proxies are internally coherent portfolios, but they are not realistic replicas of those actual funds.

## **Problem B: Valuations are questionable**

Median market cap / TTM sales

# **8.19×**

Median forward EV/EBITDA

# **49.47×**

Companies with forward EV/EBITDA above 100

# **120**

Largest forward EV/EBITDA

# **13,426×**

Forward EV/EBITDA was available for 450 of the 625 companies.

The extreme multiple is mathematically valid because projected EBITDA is positive but very small.

It is useful for testing denominator handling and valuation outliers.

However, the entire valuation distribution reflects the artificial relationship between initial stock prices, share counts and generated company earnings.

I would not use this universe to determine an appropriate universal EV/EBITDA threshold for TVIE.

## **Problem C: Too many companies have similar volatility**

The standard snapshot's median ATR is 1.97%, with the middle 50% between 1.82% and 2.12%.

All 625 companies have ATR between approximately 1.39% and 2.78%.

### **ATR distribution in the retained reference snapshot**

Reference snapshot, not the complete F4-R market distribution. The richer model provides greater conditional volatility variation.

This is too narrow for studying the complete diversity of actual equities.

A biotech company, regulated utility, mining company and speculative technology stock should not all necessarily share similar underlying risk characteristics.

F4-R improves temporal volatility variation, but we still need more structural differences between company risk profiles before claiming realistic cross-sectional behavior.

## **Problem D: Dividend behavior is completely absent**

All 625 companies in the standard snapshot have zero dividend payments and zero dividend yield.

That is an intentional limitation of the ordinary economic profile.

It means dividend-related formulas can be tested for structural zero handling, but not for investment discrimination across dividend-paying companies.

The same issue affects buyback research and several capital-allocation measurements.

# **6. Sector realism is probably the weakest part**

Our universe includes 11 synthetic sector roles. However, the companies assigned to those sectors largely follow the same generic operating-company economic mechanism.

Look at their actual median financial characteristics.

| Sector                | Operating margin | Revenue growth | ATR   |
| --------------------- | ---------------- | -------------- | ----- |
| Technology            | 9.45%            | 5.61%          | 2.10% |
| Energy                | 4.57%            | 7.19%          | 1.99% |
| Healthcare            | 7.58%            | 1.79%          | 1.92% |
| Finance\*             | 6.09%            | 3.22%          | 1.93% |
| Utilities             | 10.73%           | 6.72%          | 1.90% |
| Consumer durables     | 8.80%            | 2.99%          | 1.97% |
| Consumer non-durables | 4.74%            | 8.08%          | 1.97% |

\\\*The Finance compatibility classification includes separate financial and real-estate benchmark roles, both using generic operating-company fixtures.

There are differences, but they are not driven by genuinely different business models.

For example, the current economic architecture does not establish realistic models of:

| Industry      | Missing economic mechanisms                             |
| ------------- | ------------------------------------------------------- |
| Banks         | Deposits, lending, credit losses, regulatory capital    |
| Insurance     | Premiums, claims and underwriting cycles                |
| Biotechnology | Drug approval risk, clinical trials and financing needs |
| Energy        | Commodity prices and production economics               |
| REITs         | Rental income, occupancy, FFO and property valuation    |
| Utilities     | Regulated returns and infrastructure economics          |
| Technology    | R&D economics, subscriptions and network effects        |

The current sector model is much more useful for testing **market correlation and relative-strength behavior** than for testing sector-specific business valuation.

That is an important distinction for TVIE's Sector Intelligence page.

# **7. Earnings data: simultaneously excellent and dangerous**

I consider our earnings-information architecture one of the most valuable parts of SDO.

We have actual published financial statements, prior analyst expectations, frozen consensus, revenue surprises, guidance, revisions and separate publication clocks.

The S09 information study demonstrated genuinely conflicting earnings evidence.

### **Generated earnings-information diversity**

EPS and revenue surprises have opposite signs

**50.2%**

150,464 of 300,000 comparable events

EPS beat accompanied by adverse guidance

**13.7%**

34,222 of 250,000 comparable events

EPS miss accompanied by favorable guidance

**37.5%**

93,862 of 250,000 comparable events

This is extremely useful for our future Earnings Opportunities research.

A company beating EPS while disappointing on guidance is different from a company beating both earnings and forward expectations.

But there is a scientific trap.

## **We might rediscover the formula we programmed into the simulator**

Our synthetic earnings-response generator uses a latent version of an information score with approximately these weights:

### **Existing synthetic earnings-response score**

**45%**

**25%**

**30%**

EPS surprise

**45%**

Revenue surprise

**25%**

Forward guidance difference

**30%**

The price generator substitutes a private causal EPS expectation for the observable consensus in its latent score.

Suppose our first earnings research experiment discovers that combining EPS surprise, revenue surprise and guidance produces better results than EPS surprise alone.

That would be encouraging, but not particularly surprising.

**We explicitly programmed the synthetic market to respond to those three components.**

Even if a separate holdout confirms the result, it establishes generalization to new worlds generated under similar assumptions, not necessarily to real financial markets.

To make this research more convincing, we should eventually challenge the candidate against alternative mechanisms:

- Different information weights.
- EPS-only pricing.
- Guidance-dominated pricing.
- Nonlinear and asymmetric responses.
- Changes in risk premium.
- Negative-control markets with no information advantage.
- Mechanisms where the observable consensus poorly reflects actual market expectations.

We already have a good beginning with our efficient, PEAD, reversal, risk, attention and revision alternatives.

The key is to avoid allowing every competing universe to share exactly the same underlying information-to-price relationship.

# **8. What is particularly powerful about SDO?**

One of my favorite capabilities is something that no historical financial-data provider can directly offer us: controlled counterfactual worlds.

I extracted the following actual company from our retained paired earnings snapshots.

### **SYN000481: same company, alternative market reactions**

Actual retained paired observations at the same evaluation date.

| Financial observation | All three worlds |
| --------------------- | ---------------- |
| TTM revenue           | $288.92M         |
| Revenue growth        | 14.81%           |
| Operating margin      | −0.64%           |
| TTM net income        | −$3.74M          |

| Price-dependent observation | Efficient | PEAD    | Reversal |
| --------------------------- | --------- | ------- | -------- |
| Share price                 | $99.30    | $99.65  | $98.98   |
| RSI                         | 31.16     | 30.28   | 31.95    |
| 1-month return              | −9.61%    | −10.72% | −8.60%   |
| Forward EV/sales            | 6.26×     | 6.28×   | 6.24×    |

The underlying company is the same. Its accounting reports and expectations are the same. The response mechanism differs.

This gives us a controlled way to ask:

- Does TVIE react appropriately to different market interpretations?
- Does a valuation score change when only the market price changes?
- Can a mathematical method distinguish delayed pricing from reversal?
- Does the method mistake ordinary background volatility for an earnings opportunity?

With historical data, we observe only one realized trajectory. With SDO, we can investigate several alternative trajectories under controlled assumptions.

**This is SDO's greatest scientific advantage over ordinary historical backtesting.**

# **9. How useful is SDO specifically for TVIE?**

| TVIE research area                    | Current usability | My assessment                                            |
| ------------------------------------- | ----------------- | -------------------------------------------------------- |
| Technical indicator verification      | Excellent         | Independently reconstructible underlying prices          |
| Technical score robustness            | Excellent         | Broad market conditions and controlled faults            |
| Point-in-time financial calculations  | Excellent         | Strong accounting and publication architecture           |
| Early opportunity detection           | Very good         | Controlled advances, failures and background behavior    |
| Relative-strength acceleration        | Very good         | Causal histories and benchmark comparisons               |
| Earnings-information interpretation   | Very good         | Diverse surprises, guidance and revisions                |
| Market regime response                | Good              | Rich volatility mechanism, limited economic coupling     |
| Sector rotation detection             | Good              | Synthetic sector factors and benchmark proxies           |
| Fundamental ranking                   | Moderate          | Strong inputs, weak evidence for future price prediction |
| Valuation ranking                     | Limited           | Artificial multiples and missing forward EBIT            |
| Dividend and buyback investing        | Poor              | Ordinary mechanisms absent or deferred                   |
| Real-market profitability forecasting | Unqualified       | Requires external empirical validation                   |

This is why I support starting with the two current SDO-06B experiments.

We are investigating the areas where our synthetic universe has some of its strongest scientific capabilities.

# **10. Does SDO need to become more realistic?**

Eventually, yes. But I would not attempt to make it more realistic in every possible dimension.

We should improve it according to the research questions we actually need to answer.

### **Potential future improvements, ranked by scientific value**

**1. Economic value and share-price coupling**

Very high

Allow changes in business fundamentals and expectations to influence a persistent valuation anchor.

**2. Company archetypes**

Very high

Introduce different economic and market-risk characteristics for growth, value, distressed, speculative and mature companies.

**3. Alternative earnings-information relationships**

Very high

Challenge investment formulas against different surprise weights, nonlinearities and competing explanations.

**4. Empirical distribution calibration**

High

Measure actual financial and technical distributions and compare them with synthetic populations.

**5. Realistic capitalization and liquidity diversity**

High

Represent companies with much wider differences in size, volatility, trading activity and benchmark weight.

**6. Economic sector specialization**

Medium–high

Model distinct business drivers rather than applying only different sector labels.

**7. Corporate lifecycle mechanisms**

Medium–high

Dividends, issuance, dilution, acquisitions, delisting and distress-related price behavior.

## **The improvement I would investigate first**

A future model could introduce a latent economic valuation anchor.

For example:

\\[ P_t^\*=\frac{V_t^\*}{N_t} \\]

where:

- \\(V_t^\*\\) is an evolving fictional company equity value.
- \\(N_t\\) is outstanding shares.
- \\(P_t^\*\\) is the latent value per share.

Actual prices could evolve according to a combination of market innovations, earnings news and gradual adjustment toward that anchor.

\\[ r_t=\mu+\beta_m M_t+\beta_s S_t+\epsilon_t +\kappa\ln\left(\frac{P_t^\*}{P\_{t-1}}\right)+J_t \\]

The parameter \\(\kappa\\) would govern the strength of adjustment toward economic value, and \\(J_t\\) would represent separately defined information effects.

This is a conceptual future model, not an approved formula. In particular, the valuation adjustment and earnings-response mechanism would have to be jointly designed to avoid pricing the same information twice.

Different worlds could use different strengths of economic coupling, including zero.

That would allow us to ask whether TVIE's business-quality and valuation improvements remain useful across several plausible economic explanations.

I would retain the existing F0 and F4-R models permanently as independent negative controls.

# **11. We should eventually compare SDO against actual market data**

There is a scientific quality dimension that we have deliberately not addressed so far: **external empirical fidelity**.

We have extensively validated internal relationships. We have not established that our synthetic population resembles your actual TradingView universe.

Your existing historical TVIE CSV archive provides a potentially excellent starting point for a lawful empirical comparison, subject to applicable data-use permissions.

We could compare distributions such as:

**Univariate distributions**

Revenue growth, margins, RSI, ATR, capitalization, valuation multiples.

**Joint distributions**

Growth versus valuation, profitability versus cash flow, volatility versus liquidity.

**Sector distributions**

Different financial and technical characteristics across industries.

**Temporal behavior**

Return autocorrelation, momentum persistence, drawdowns and volatility.

**Earnings behavior**

Surprise distributions, gaps, revisions and subsequent returns.

**Tail and failure behavior**

Extreme returns, negative earnings, distress and missing observations.

The comparison should also account for your screener's selection filters. A prefiltered universe of approximately 625 attractive research candidates is not equivalent to the entire listed US equity population.

This could become a future SDO research project, perhaps **SDO-R08: Empirical Fidelity and Economic Realism**, rather than another prerequisite that delays the experiments already underway.

I would not modify the current simulator until we have measured the differences.

# **12. My final verdict**

### **Usability depends on the question being asked**

| Can SDO expose incorrect financial or technical calculations?           | Yes             |
| ----------------------------------------------------------------------- | --------------- |
| Can it test a mathematical method against controlled market mechanisms? | Yes             |
| Can it help discover weaknesses in TVIE rankings?                       | Yes             |
| Can it establish optimal real-market scoring weights?                   | Not yet         |
| Can it predict actual investment profitability?                         | Not established |

My recommendation is **do not interrupt Codex's current experiments**.

The existing synthetic universe is already sufficiently sophisticated to support valuable mathematical discoveries, particularly in technical analysis, relative strength and earnings-information interpretation.

The limitations I identified should influence how we interpret those discoveries, rather than prevent us from making them.

For transparency, my new numerical analysis uses one complete retained 625-company standard snapshot and three paired treatment snapshots. I also inspected the implemented market, economic and earnings-response model documentation and earlier scientific qualification results. I have not generated a new population or performed a matched empirical comparison against real TradingView data in this assessment.

Full scientific certification also remains outstanding, including the incomplete S07/S08 confirmation.

Ultimately, I would judge SDO by three stages:

**SDO discovers the mathematical idea → historical market data challenges the idea → live prospective observations establish whether the idea has practical investment value.**

The first stage is where SDO is already becoming exceptionally useful.


# **SDO: Objective improvement roadmap and scientific limits**

The most important principle for the future development of SDO should be:

**Improve the simulator where additional realism increases its scientific usefulness. Preserve simplifications where they make experiments more interpretable. Refuse to invent predictability where the evidence does not support it.**

A financial simulator can become more complicated without becoming more accurate. Worse, it can become more convincing while becoming less scientifically trustworthy.

I would therefore distinguish five different improvement objectives.

| Objective           | Meaning                                                               | Current SDO position         |
| ------------------- | --------------------------------------------------------------------- | ---------------------------- |
| Internal validity   | Mathematical, accounting and causal correctness                       | Strong, within tested scopes |
| Empirical fidelity  | Resemblance to actual market observations                             | Largely unmeasured           |
| Research coverage   | Ability to investigate different investment questions                 | Good but incomplete          |
| Mechanism diversity | Ability to challenge hypotheses under competing economic explanations | Moderate                     |
| External validity   | Whether research findings transfer to actual markets                  | Not established              |

We should not try to maximize all five simultaneously.

For example, F0, our deliberately simple Gaussian reference market, has relatively poor empirical realism. Nevertheless, it is scientifically valuable because it provides a controlled negative benchmark. Making it more realistic would destroy part of its usefulness.

## **1. Scientific principles for future development**

There are several well-established lessons in quantitative finance that should guide SDO.

Rama Cont's foundational research on the statistical properties of financial returns identifies recurring characteristics such as heavy tails, nonlinear dependence and volatility clustering. More recent work revisiting these characteristics emphasizes that their manifestation depends on the market and measurement context. This supports our existing rich market model, but not the assumption that one parameterization represents all equities.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://doi.org\&sz=32)

doi.org+1



Financial simulation research also identifies a fundamental problem: multiple substantially different mechanisms can reproduce similar observed market statistics. Matching return distributions and correlations does not establish that the underlying economic explanation is correct.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://doi.org\&sz=32)

doi.org+1



This leads to four principles for SDO:

- **Empirical resemblance is not proof of causal correctness.**
- **A successful synthetic experiment is conditional on its generating assumptions.**
- **More parameters require more evidence, not merely more computation.**
- **Negative results and deliberately unrealistic controls are valuable scientific assets.**

These principles should become permanent design policies.

# **PART I. Near-term improvements**

These are improvements that could meaningfully increase SDO's research value without replacing its existing architecture.

I would undertake them incrementally after SDO-06B, based on what the first experiments reveal.

## **2. Establish an empirical fidelity benchmark**

**Priority: Critical | Complexity: Medium | Scientific risk: Low**

This should be our next dedicated research project.

Before changing the simulator, we should systematically measure how different it is from the real market.

I would call this project **SDO-R08: Empirical Fidelity and Model Diagnostics**.

The objective is initially measurement, not calibration.

### **What should we compare?**

| Dimension                     | Measurements                                            |
| ----------------------------- | ------------------------------------------------------- |
| Company size                  | Market cap, revenue, assets, outstanding shares         |
| Growth                        | Revenue, EBITDA, earnings and FCF growth                |
| Profitability                 | Gross margin, operating margin, net margin              |
| Financial health              | Leverage, liquidity, interest coverage, cash generation |
| Valuation                     | EV/sales, EV/EBITDA, earnings yield                     |
| Market risk                   | ATR, realized volatility, beta, drawdowns               |
| Technical behavior            | RSI, ADX, relative strength, momentum persistence       |
| Earnings information          | Surprises, analyst dispersion, guidance and revisions   |
| Market response               | Opening gaps, subsequent returns, reversal and drift    |
| Cross-sectional relationships | Correlations, rankings and sector differences           |

Comparing averages alone would be insufficient.

Suppose we discover that both the actual and synthetic market have median ATR of 2%. That would look encouraging until we examine their distributions.

### **Why matching averages is insufficient**

&#x20;Narrow synthetic population

&#x20;Illustrative heterogeneous market

Conceptual distributions, not measured real-market data. Similar central values can conceal substantial differences in dispersion and tail behavior.

### **Recommended mathematical comparison methods**

| Method                        | Purpose                                                    |
| ----------------------------- | ---------------------------------------------------------- |
| Quantile comparison           | Identify differences in typical and extreme values         |
| Wasserstein distance          | Measure distributional differences                         |
| Kolmogorov–Smirnov statistic  | Detect differences in cumulative distributions             |
| Spearman correlation matrices | Compare relationships between financial characteristics    |
| Tail exceedance frequencies   | Compare extreme market behavior                            |
| Conditional distributions     | Compare companies within equivalent size and sector groups |
| Autocorrelation functions     | Compare temporal behavior                                  |
| Maximum mean discrepancy      | Investigate differences in multivariate distributions      |

Statistical significance should not be our only acceptance criterion. With sufficiently large datasets, even economically insignificant differences can become statistically significant.

We need practical discrepancy tolerances, uncertainty intervals and a clear explanation of why a difference matters to a particular research method.

### **Where can we obtain reference data?**

| Source                                                                                                                          | Potential use                                                    |
| ------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------- |
| Your existing TVIE CSV archive                                                                                                  | Matched financial and technical cross-sections                   |
| EODHD                                                                                                                           | Historical prices, financial data and supported earnings records |
| [SEC EDGAR](https://www.sec.gov/search-filings/edgar-application-programming-interfaces?utm_source=chatgpt.com)                 | As-filed company financial statements                            |
| [Kenneth French Data Library](https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html?utm_source=chatgpt.com) | Historical factor returns and portfolio-level relationships      |
| [FRED](https://fred.stlouisfed.org/?utm_source=chatgpt.com)                                                                     | Macroeconomic reference series                                   |

SEC EDGAR provides publicly accessible filing and XBRL information. The Kenneth French library provides research portfolios organized around characteristics such as size, profitability, value, investment and momentum. Neither replaces a complete historical point-in-time stock and analyst database.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://www.sec.gov\&sz=32)

EDGAR Application Programming Interfaces (APIs)+3



We must verify the relevant data-use permissions before using commercial archives for automated calibration.

Also, your prefiltered 625-company TVIE universe should be compared against an equivalently selected synthetic population, not an unrestricted synthetic market.

### **Expected deliverable**

A versioned **SDO Empirical Fidelity Report** containing:

- Measured differences.
- Confidence and uncertainty.
- Source and population definitions.
- Research consequences.
- Prioritized calibration recommendations.
- Characteristics that cannot currently be assessed.

This would be far more valuable than arbitrarily adjusting our generator parameters.

## **3. Generate specialized datasets for specific research questions**

**Priority: Very high | Complexity: Low–medium | Scientific risk: Low**

I would abandon the idea that every SDO dataset must represent the entire financial universe.

Instead, we should have a family of specialized research profiles built from the existing shared mechanisms.

**Shared SDO scientific engines**

Accounting · Market · Information · Earnings · Qualification

**Technical laboratory**

OHLCV, trends, volatility, indicators

**Relative-strength laboratory**

Stock and sector relationships

**Fundamental laboratory**

Growth, profitability, financial conflicts

**Earnings laboratory**

Surprises, guidance, price responses

**Valuation laboratory**

Economic value, expectations, pricing

**Adversarial laboratory**

Failures, missingness, corruptions

For example, if we want to investigate whether RSI combined with relative-strength acceleration improves early stock detection, we do not need to generate several million analyst forecasts.

Similarly, a study of financial scoring behavior may not require 1,000 trading sessions.

### **Purpose-specific generation**

| Research objective            | Required data                                   | Unnecessary data            |
| ----------------------------- | ----------------------------------------------- | --------------------------- |
| RSI threshold research        | Price histories                                 | Financial statements        |
| Relative-strength persistence | Stocks and benchmarks                           | Analyst forecasts           |
| Financial-quality scoring     | Accounting histories                            | Detailed market paths       |
| Earnings drift                | Financial information and event-adjusted prices | Unrelated corporate actions |
| Valuation research            | Financial projections and price coupling        | Intraday order books        |
| Robustness testing            | Targeted adversarial fixtures                   | Full realistic population   |

This approach improves both scientific clarity and computational efficiency.

Simulation methodology explicitly encourages defining the generating mechanisms according to the study's aim, estimand and method rather than attempting to construct one universal dataset. This is consistent with the ADEMP framework we already adopted.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://doi.org\&sz=32)

doi.org+1



The existing complete integrated dataset should remain available for full-chain qualification.

## **4. Improve individual company heterogeneity**

**Priority: Very high | Complexity: Medium | Scientific risk: Low–medium**

One of the clearest weaknesses identified in our previous inspection is the similarity of the companies' structural characteristics.

The first improvement should be **company archetypes**, before attempting complete sector-specific economic modeling.

### **Proposed archetypes**

| Archetype                 | Revenue characteristics         | Financial characteristics                    | Market characteristics               |
| ------------------------- | ------------------------------- | -------------------------------------------- | ------------------------------------ |
| Mature compounder         | Moderate stable growth          | Consistent profitability and cash generation | Moderate volatility                  |
| High-growth company       | Higher but uncertain growth     | Reinvestment, variable profitability         | Higher valuation uncertainty         |
| Established value company | Slow or cyclical growth         | Strong assets or cash flows                  | Variable valuation discount          |
| Speculative company       | Highly uncertain revenue        | Losses and financing dependence              | High volatility                      |
| Turnaround company        | Previously deteriorating sales  | Potential margin recovery                    | Uncertain price recovery             |
| Distressed company        | Contracting or unstable revenue | Financing stress                             | High downside exposure               |
| Cyclical company          | Expansion and contraction       | Variable margins                             | Economic-cycle sensitivity           |
| Defensive company         | Relatively stable demand        | More predictable cash flows                  | Lower conditional market sensitivity |

These are probabilistic profiles, not deterministic investment outcomes.

A high-growth company must be able to fail. A defensive company must be able to experience severe losses. A distressed company must sometimes recover.

### **From homogeneous companies to overlapping economic populations**

Mature

Growth

Speculative

Distressed

Illustrative architecture. Archetype populations should overlap, rather than create perfectly separable investment categories.

### **Why this is important**

A TVIE method should not succeed because every profitable company belongs to one easily identifiable artificial cluster.

We need realistic ambiguity.

I would implement archetypes as versioned parameter distributions over the existing company economics and market engines. This is considerably less expensive than implementing eight completely different business simulators.

## **5. Improve capitalization, volatility and liquidity diversity**

**Priority: High | Complexity: Low–medium | Scientific risk: Low–medium**

This is probably one of our highest-return technical improvements.

The previous reference snapshot contained companies with market capitalization between approximately $370 million and $6.74 billion. The observed ATR distribution was also relatively narrow.

We need broader structural variation, calibrated against the target population.

### **Illustrative expanded capitalization coverage**

**Micro-cap**

Below $300M

**Small-cap**

$300M–$2B

**Mid-cap**

$2B–$10B

**Large-cap**

$10B–$200B

**Mega-cap**

Above $200B

Illustrative size bands, not proposed population frequencies or universally standardized classifications.

We should jointly generate:

- Company scale and outstanding shares.
- Initial equity valuation.
- Structural issuer volatility and factor sensitivity.
- Average dollar trading volume.
- Liquidity variability and trading activity.

These must not be sampled independently without regard to economically important relationships.

For example, the distribution of average dollar volume conditional on market capitalization is more informative than average share volume alone.

This would improve small-cap opportunity research, liquidity screening, capitalization-weighted benchmarks and sector comparisons.

It would also help prevent TVIE thresholds from being accidentally optimized for a narrow artificial risk population.

## **6. Improve the diversity of earnings-response mechanisms**

**Priority: Very high | Complexity: Medium | Scientific risk: Medium**

This is particularly relevant to our current earnings experiments.

The existing model already includes efficient pricing, PEAD, reversal, risk, attention and revision alternatives.

However, several of those mechanisms share the same underlying latent information construction.

We should introduce independently specified challenger relationships between information and price.

### **Illustrative competing earnings-information worlds**

Existing reference

45%

25%

30%

EPS-dominant

80%

10%

10%

Guidance-dominant

15%

15%

70%

Revenue-dominant

15%

70%

15%

Balanced

34%

33%

33%

EPS

Revenue

Guidance

Except for the existing reference weights, these are hypothetical challenger configurations, not empirically estimated market coefficients.

Additional alternatives could include nonlinear threshold effects, disagreement between analysts and investors, asymmetric reactions to positive and negative information, changing response strengths and heterogeneous adjustment speeds.

The objective is not to find the supposedly correct universal earnings formula.

It is to identify mathematical methods that are robust across several plausible alternatives.

The PEAD literature itself contains competing risk-based, behavioral and trading-friction explanations. Research has also found important differences according to liquidity and trading costs. We should preserve that uncertainty in our simulator.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://www.sciencedirect.com\&sz=32)

sciencedirect.com+2



## **7. Improve missingness and exceptional financial conditions**

**Priority: High | Complexity: Low–medium | Scientific risk: Low**

Real financial datasets are incomplete in complicated ways.

Currently, SDO already has strong missing-value and causal-availability handling. We can extend the variety of the conditions under which values become unavailable.

Examples worth generating include:

| Condition                          | Research value                    |
| ---------------------------------- | --------------------------------- |
| No analyst coverage                | Expectations-score robustness     |
| Sparse or interrupted coverage     | Forecast reliability              |
| Conflicting fiscal targets         | Period-alignment validation       |
| Delayed financial reports          | Point-in-time integrity           |
| Restated historical reports        | Vintage selection                 |
| Temporary trading suspension       | Missing technical observations    |
| Negative or near-zero denominators | Valuation stability               |
| Changing listing eligibility       | Historical screening integrity    |
| Irregular fiscal calendars         | Quarterly and annual calculations |

Missingness should sometimes depend on the company characteristics.

A company with limited analyst coverage may also have lower liquidity or higher uncertainty. Missing data is not necessarily an independent random event.

However, we should not invent precise frequencies for these relationships without evidence.

## **8. Complete the most relevant existing qualifications**

**Priority: High | Complexity: Low development effort, substantial computation**

Some improvements do not require new data-generation mathematics.

| Outstanding obligation           | Why it matters                                           |
| -------------------------------- | -------------------------------------------------------- |
| S07/S08 confirmation             | Confidence in the specified earnings-response mechanisms |
| C08 integrated continuation      | Reliable long-history generation and reuse               |
| C10 scenario applicability       | Broader controlled opportunity experiments               |
| Evidence-bound holdout admission | Genuine independent confirmation                         |
| Actual isolated TVIE baseline    | Direct incumbent-versus-candidate research               |

In particular, completing the remaining 79 S07/S08 worlds would improve our confidence in the implemented earnings-response model.

It would **not** establish that those mechanisms accurately describe actual stock-market earnings reactions.

That distinction must remain explicit.

# **PART II. Long-term improvements**

These represent more substantial scientific development. They should each begin with a clearly defined research question and independent design review.

## **9. Connect business economics to persistent share-price valuation**

**Priority: Critical for fundamental research | Complexity: Very high | Scientific risk: High**

This is the largest missing economic relationship in the current simulator.

At present, much of the market background is generated separately from the operating business. Earnings events provide one important connection, but they do not establish a comprehensive persistent valuation mechanism.

A future SDO architecture should investigate the following relationship:

**Company economic development**

Sales, margins, investments, financing, distress

**Changing expectations**

Expected future cash flows and uncertainty

**Latent economic valuation**

Not directly observable by the investment method

Risk premiums

Market expectations

Liquidity and sentiment

New information

**Observable market price**

### **A possible mathematical starting point**

We could investigate a discounted expected cash-flow anchor:

\\[ V_t^\*=\sum\_{k=1}^{H} \frac{\mathbb{E}\_t[FCFE\_{t+k}]}{(1+d\_{t,k})^k} +\frac{TV_t}{(1+d\_{t,H})^H} \\]

where the expected cash flows, discount rates and terminal value depend on the fictional company's evolving economic state.

This would produce a latent equity-value hypothesis, not an objective observable fair value.

The price could react to innovations in that valuation, while also experiencing market and issuer-specific shocks.

We must investigate several competing models.

| Alternative          | Economic coupling                        |
| -------------------- | ---------------------------------------- |
| Null                 | None                                     |
| Efficient valuation  | Rapid response to information            |
| Gradual valuation    | Delayed response                         |
| Noisy valuation      | Large deviations from the anchor         |
| Time-varying risk    | Changing required returns                |
| Behavioral valuation | Persistent overreaction or underreaction |

The null model must remain.

**The danger of this development is that we could accidentally program our preferred fundamental investment philosophy into the price generator.**

If our TVIE business-quality score subsequently performs well, we might simply have rediscovered our own assumptions.

We must prevent mechanical profitability, growth or valuation premiums from becoming guaranteed exploitable returns.

## **10. Introduce genuinely different sector economics**

**Priority: High for sector-specific financial research | Complexity: Very high**

Company archetypes are the simpler first step. Eventually, some industries require different accounting and economic mechanisms altogether.

| Sector        | Potential specialized model                                  |
| ------------- | ------------------------------------------------------------ |
| Banking       | Loan portfolios, deposits, interest spreads, credit losses   |
| Insurance     | Premiums, claims, reserves and investment portfolios         |
| Energy        | Commodity exposure, production capacity and extraction costs |
| Real estate   | Rental income, occupancy, property values and refinancing    |
| Biotechnology | Development milestones, financing and commercialization      |
| Utilities     | Regulated revenues, infrastructure and capital intensity     |
| Software      | Recurring revenue, customer retention and development costs  |
| Manufacturing | Capacity utilization, inventory and input costs              |

I would prioritize specialized sector models only when a particular TVIE research question needs them.

Building a full simulation of all industries would be a substantial economic modeling undertaking, potentially larger than the existing SDO project.

For ordinary technical sector rotation research, our existing synthetic sector factors and benchmark roles may remain sufficient.

## **11. Model corporate lifecycle and capital allocation**

**Priority: High | Complexity: High**

The ordinary company profile currently omits or simplifies several important corporate behaviors.

Future modules could support:

- Dividend initiation, growth, reduction and suspension.
- Share issuance, dilution and repurchases.
- Stock splits and reverse splits.
- Debt maturities and refinancing.
- Initial public offerings and delisting.
- Bankruptcy, restructuring and recovery.
- Mergers and acquisitions.

These events must be integrated with the accounting ledger, ownership quantities, publication clocks and adjusted price histories.

They should not simply change a few CSV columns.

For example, a share repurchase simultaneously affects company cash, outstanding shares, per-share earnings and potentially financing risk. Its effect on shareholder wealth is not automatically positive.

This capability would substantially expand TVIE's supported fundamental and valuation research.

## **12. Improve the whole-market economic structure**

**Priority: Medium–high | Complexity: High | Scientific risk: High**

Our current market has shared market and sector factors, including changing volatility regimes.

Longer-term research could add:

| Mechanism                    | Potential contribution                 |
| ---------------------------- | -------------------------------------- |
| Interest-rate regimes        | Discount rates and financing costs     |
| Commodity shocks             | Industry-specific economic effects     |
| Credit conditions            | Refinancing stress and distress risk   |
| Inflation shocks             | Revenue and expense changes            |
| Economic cycles              | Demand and margin dynamics             |
| Supply-chain relationships   | Transmission of operational shocks     |
| Time-varying factor exposure | Changing cross-sectional risk          |
| Contagion                    | Correlated company and sector failures |

The important improvement is connecting these factors to both the operating companies and the market.

For example, an interest-rate shock could affect a highly leveraged property company differently from a debt-free software company.

But we should not assume a universally fixed stock-price reaction to interest-rate changes. The market response also depends on expectations and contemporaneous information.

These mechanisms should be optional, documented alternatives rather than compulsory rules.

## **13. Add independent challenger generators**

**Priority: Very high | Complexity: High**

Perhaps the best way to reduce dependence on SDO's assumptions is not to make its primary generator increasingly elaborate.

It is to create alternative generators that disagree with it.

### **Multi-model research architecture**

**Structural SDO**

Accounting and explicit causal mechanisms

**Historical resampling**

Empirical return blocks and dependencies

**Alternative statistical model**

Different volatility and factor dynamics

**Adversarial generator**

Boundary cases and assumption violations

**Same frozen investment hypothesis**

**Cross-model robustness assessment**

Where does the method succeed, fail or become inconclusive?

Possible challengers include historical block bootstrap, alternative stochastic-volatility models, regime-switching factor models and eventually carefully validated generative machine-learning models.

These alternatives need not all provide complete accounting or causal truth. Their permitted research scopes would differ.

A mathematical method performing reasonably well across substantially different generating mechanisms is a more interesting research candidate than one performing spectacularly in a single favorable simulator.

# **PART III. What synthetic data realistically CANNOT achieve**

Here we need to distinguish engineering limitations from fundamental limits of knowledge.

Some missing capabilities could be implemented with sufficient resources. Others cannot be made reliably accurate merely by improving the generator.

## **14. Exact prediction of future individual stock prices**

**Fundamental limitation.**

SDO cannot establish what the price of a particular real company will be next week, next month or after its next earnings announcement.

Future prices depend partly on events that have not happened and information that does not yet exist.

We can improve probability distributions, conditional scenarios and risk estimates.

We cannot eliminate irreducible uncertainty.

Research by Goyal, Welch and Zafirov provides an instructive example. Their large reexamination of equity-premium predictors illustrates the continuing difficulty of obtaining stable out-of-sample forecasting performance. Their study concerns aggregate equity-premium prediction rather than our specific swing-trading problem, but the broader warning about predictive instability is relevant.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://academic.oup.com\&sz=32)

academic.oup.com+1



## **15. The true expectations of market participants**

**Fundamentally unobservable in full.**

Analyst consensus is observable if we have the appropriate data. Actual market expectations are not.

Consider a fictional earnings announcement:

### **Three different expectations**

Published consensus

# **$1.00**

Reported EPS

# **$1.10**

Latent market expectation

# **$1.20?**

Published surprise

# **+10%**

Hypothetical investor disappointment

# **−8.33%**

Illustrative example. The private expectation is hypothetical, not something we can recover with certainty from the public surprise.

The company beats analyst expectations, yet the market could react negatively.

Our simulator can generate alternative latent expectations. It cannot establish the unique real expectations that existed among thousands of different investors.

This is why the distinction between observable consensus and latent market belief must remain.

## **16. Exact causes of historical price movements**

**Fundamental identification limitation.**

Suppose a stock falls 15% following excellent earnings.

Possible explanations include:

- Excessively optimistic prior expectations.
- Weak guidance.
- Changes in required returns.
- Institutional selling.
- Liquidity problems.
- An unrelated macroeconomic shock.

Several explanations can operate simultaneously.

Even complete historical price and financial data may not allow us to determine their individual causal contributions.

SDO can create one known hypothetical explanation at a time and investigate whether a method behaves appropriately.

It cannot establish that this was the explanation behind a particular historical event.

This is the identification problem discussed extensively in financial simulation research. Different underlying models can produce similar observable behavior.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://doi.org\&sz=32)

doi.org+2



## **17. Universal optimal investment scoring weights**

**No defensible universal solution.**

We cannot realistically expect synthetic experiments to discover one permanently optimal combination of:

- Business quality.
- Expectations.
- Valuation.
- Technical strength.
- Sector conditions.

The usefulness of these characteristics can depend on market conditions, investment horizon, population, liquidity and the evaluation objective.

We can investigate robust weights, conditional methods and parameter sensitivity.

We cannot establish a universally optimal TVIE formula through synthetic data alone.

## **18. Unprecedented events and structural changes**

**Fundamental uncertainty about unknown future conditions.**

SDO can generate hypothetical crashes, systemic stress, changes in economic regimes and extreme earnings events.

It cannot reliably determine the probabilities of entirely new events, such as an unprecedented technology disruption, regulatory transformation or financial crisis mechanism.

We can perform stress tests without pretending that the assigned scenario frequencies are accurate forecasts.

**A hypothetical stress scenario is useful even when its actual probability is unknown.**

## **19. Real-world investment profitability**

**Cannot be established using synthetic evidence alone.**

Even an excellent simulator cannot prove that a mathematical method will make money in the real market.

Synthetic experiments can establish whether the method correctly detects a specified mechanism.

Historical experiments can establish how it would have behaved under recorded past conditions.

Prospective real-world testing provides evidence about whether its usefulness transfers to actual decisions.

### **Scientific evidence hierarchy**

1\. Mathematical verification

Does the formula calculate the intended quantity?

2\. Synthetic experimentation

Does it work under defined generating mechanisms?

3\. Independent historical evaluation

Does it transfer to actual unseen historical observations?

4\. Prospective shadow evaluation

Does it remain useful as new information arrives?

5\. Real execution evidence

Does the effect survive actual trading constraints?

The stages answer different questions. Passing an earlier stage does not establish the conclusions of a later one.

This is an important permanent limitation, not a temporary defect.

# **PART IV. What SDO deliberately SHOULD NOT improve**

This is perhaps the most important part of your question.

There are capabilities that are technically possible to implement but scientifically undesirable without sufficient supporting evidence.

## **20. Do not make successful companies automatically profitable investments**

Imagine programming the following rule:

\\[ r\_{t+1}=\text{market return} +0.02\times\text{business quality} +\epsilon\_{t+1} \\]

This would give companies with better business quality higher expected returns by construction.

We could then develop an excellent business-quality score and demonstrate impressive synthetic profitability.

But what have we discovered?

Almost nothing about actual investment returns. We have demonstrated that the score identifies the premium we assigned.

Good businesses can be overpriced. Poor businesses can be undervalued. A growing company can have disappointing future expectations.

Any relationship between business quality and future returns must be a declared experimental assumption, not a universal generator rule.

## **21. Do not make technical indicators inherently predictive**

This is another serious temptation.

We could program the market generator so that:

| Technical condition      | Programmed effect        |
| ------------------------ | ------------------------ |
| RSI below 30             | Price recovery           |
| Golden cross             | Bullish continuation     |
| High ADX                 | Profitable trend         |
| Price above SMA200       | Positive future return   |
| Strong relative strength | Continued outperformance |

Such a simulator would be extremely useful for demonstrating how wonderful technical analysis is.

It would also be scientifically circular.

The underlying price-generating mechanisms should produce price behavior. Technical indicators should subsequently describe that behavior.

We may generate explicitly declared momentum, reversal and trend-persistence alternatives, but should not use the exact TVIE signals under investigation to determine their own success.

## **22. Do not make earnings surprises universally profitable**

There is insufficient scientific justification for rules such as:

- EPS beat means the stock should rise.
- Positive guidance means the stock should continue rising.
- A large surprise guarantees post-announcement drift.

Our existing efficient, reversal and risk alternatives are scientifically valuable precisely because they challenge these simplistic relationships.

We should strengthen the alternatives rather than make every universe increasingly favorable to an earnings strategy.

## **23. Do not optimize the simulator to improve TVIE's backtest results**

This should be an explicit prohibition in the SDO decision register.

SDO must be independent of the investment method being evaluated.

### **Correct process**

Independent generator

Frozen TVIE method

Measured outcome

Success or failure is accepted.

### **Circular process**

Generator

TVIE method

Unsatisfactory result

Change generator until the method wins.

Financial research has a well-documented multiple-testing and backtest-overfitting problem. The risk increases when numerous model configurations are evaluated and only favorable results are retained.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://doi.org\&sz=32)

doi.org+1



Our ability to execute experiments in milliseconds makes this problem more important, not less.

Fast research needs stronger experimental discipline.

## **24. Do not force synthetic distributions to match historical distributions perfectly**

Historical calibration is valuable. Perfect imitation is not necessarily desirable.

Actual historical data represents particular realized conditions.

A simulator that replicates those conditions too closely may fail to generate alternative crises, changed correlations or unfamiliar opportunities.

We should distinguish three dataset families.

| Dataset family           | Purpose                                         |
| ------------------------ | ----------------------------------------------- |
| Empirically calibrated   | Resemblance to measured historical populations  |
| Hypothetical challengers | Plausible alternative market mechanisms         |
| Stress and adversarial   | Extreme or intentionally unfavorable conditions |

All three have value.

If we calibrate every SDO profile toward the same real-market distribution, we lose some of the controlled experimental diversity that makes synthetic data useful.

## **25. Do not introduce an artificial answer to disputed economic theories**

Several important market relationships remain debated or context-dependent.

| Scientific question                             | Recommended SDO treatment                   |
| ----------------------------------------------- | ------------------------------------------- |
| Is momentum caused by behavioral underreaction? | Competing mechanism alternatives            |
| Is value investing rewarded because of risk?    | Risk and mispricing alternatives            |
| Is PEAD caused by inefficient pricing?          | Efficient, drift and risk alternatives      |
| Does high profitability predict excess returns? | Zero and nonzero conditional relationships  |
| Does volatility predict lower returns?          | Multiple plausible risk models              |
| Does investor attention create opportunities?   | Alternative attention and liquidity effects |

We should not settle these debates by choosing one mechanism and labeling it reality.

Instead, SDO should help investigate which investment methods remain useful under different explanations.

This makes the simulator a laboratory for scientific uncertainty rather than a machine for confirming financial beliefs.

## **26. Do not pursue unnecessary artificial intelligence complexity**

I would be cautious about introducing autonomous LLM-driven traders, reinforcement-learning agents, GANs or other deep generative models simply to make SDO appear more advanced.

They could eventually provide useful challenger mechanisms.

However, they introduce problems involving:

- Reproducibility.
- Interpretability.
- Calibration.
- Hidden statistical dependencies.
- Memorization.
- Computational cost.
- Independent verification.

Agent-based financial modeling is a legitimate scientific discipline, but its calibration and identification remain challenging. Adding sophisticated agent behavior does not automatically establish that the simulated agents represent actual investor behavior.&#x20;

[image](https://www.google.com/s2/favicons?domain=https://doi.org\&sz=32)

doi.org+1



For daily swing-trading mathematical research, our current explicit numerical mechanisms have a significant advantage: we can understand and independently verify them.

I would preserve that advantage.

# **PART V. Objective assessment of improvement feasibility**

## **27. What can be improved, and how far?**

The following assessment describes potential scientific usefulness after further development, not guaranteed achievable accuracy.

### **SDO capability improvement potential**

**Financial accounting**

Current: High

Very high

**Technical observations**

Current: High

Very high

**Market-cap diversity**

Current: Limited

Very high

**Volatility heterogeneity**

Current: Moderate

High

**Company economic diversity**

Current: Moderate

High

**Empirical distribution fidelity**

Current: Unmeasured

High

**Sector-specific economics**

Current: Limited

High within selected sectors

**Earnings response diversity**

Current: Good

High

**Fundamental-price coupling**

Current: Limited

Moderate–high

**Investor behavioral realism**

Current: Limited

Uncertain

**True market expectations**

Current: Latent assumptions

Partially identifiable

**Exact future price prediction**

Current: Not established

Fundamentally limited

Qualitative assessment of feasible improvement potential. No empirical scoring methodology or formal numerical capability measurement is implied.

## **28. Improvement priority versus implementation cost**

1

Empirical fidelity audit

2

Specialized datasets

3

Company archetypes

4

Size and risk diversity

5

Alternative earnings mechanisms

6

Economic-price coupling

7

Independent challenger generators

8

Corporate lifecycle

9

Sector specialization

10

Full agent-based market

Relative engineering and scientific priorities for the current TVIE research objectives. Positions are judgment-based, not measured effort estimates.

The combination of highest expected benefit and relatively manageable implementation complexity is:

1. Empirical fidelity measurement.
2. Purpose-specific research datasets.
3. Structural company diversity.
4. Improved capitalization and risk distributions.
5. Alternative earnings relationships.

# **PART VI. Proposed future SDO roadmap**

I would not extend our current 15-package implementation program indefinitely.

After SDO-06B, we should close the initial construction program in its approved scope and create independent, research-driven increments.

## **29. Near-term research increments**

**SDO-R08: Empirical Fidelity**

Measure synthetic-versus-real differences. Establish a reference benchmark suite. No initial generator changes.

Deliverable: empirical fidelity report and prioritized discrepancies.

**SDO-R09: Company Diversity**

Introduce calibrated size, volatility, liquidity and economic archetype distributions.

Deliverable: heterogeneous population alternatives with independent validation.

**SDO-R10: Earnings Mechanism Diversity**

Investigate independent information weights, nonlinear responses, expectation uncertainty and competing price-adjustment mechanisms.

Deliverable: earnings challenger worlds.

## **30. Longer-term research increments**

**SDO-R11: Economic Valuation Dynamics**

Investigate alternative persistent relationships between company economics, expectations, discount rates and market prices.

Principal prerequisite for more meaningful fundamental investment experiments.

**SDO-R12: Corporate Lifecycle and Sector Economics**

Add corporate actions and selected specialized business mechanisms when justified by research requirements.

**SDO-R13: Multi-Model Robustness**

Introduce independent statistical, structural and historical-resampling challengers.

These are proposed projects, not commitments to implement every capability.

Each should be approved only when its intended research benefit justifies the effort.

# **PART VII. Permanent scientific development rules**

## **31. Every future improvement should pass a decision test**

Before authorizing a new simulator mechanism, I would require answers to these questions.

### **SDO new-mechanism approval checklist**

0 of 8 considerations satisfied

Does a concrete research question require this mechanism?

Is the current limitation demonstrated by actual evidence?

Is there credible scientific or empirical support?

Can the mechanism be independently verified?

Can we preserve a simpler reference or negative-control model?

Does it avoid mechanically favoring the investment method?

Can the new capability be isolated as an optional versioned profile?

Is the expected scientific benefit worth the complexity and computation?

Further justification required before implementation.This is a proposed development decision aid, not a substitute for independent qualification.Reset checklist

## **32. Preserve all existing qualified models**

New mechanisms should not overwrite the existing F0, F4-R or earnings-reference implementations.

Our future model catalogue could conceptually contain:

| Profile                  | Scientific role                           |
| ------------------------ | ----------------------------------------- |
| F0                       | Simple analytical reference               |
| F4-R                     | Rich statistical market reference         |
| Existing financial model | Generic accounting and economic reference |
| Heterogeneous model      | Expanded company diversity                |
| Calibrated model         | Empirically measured parameterization     |
| Valuation-coupled model  | Fundamental-price research                |
| Challenger models        | Alternative assumptions                   |
| Adversarial models       | Failure and robustness research           |

The original simple models remain valuable even after more advanced ones become available.

**More realistic is not always more scientifically useful.**

# **33. The future standard of evidence for TVIE improvements**

I would establish the following research-result classifications.

| Level | Meaning                            | Permitted conclusion                                       |
| ----- | ---------------------------------- | ---------------------------------------------------------- |
| R0    | Mathematical verification          | Formula is correctly implemented                           |
| R1    | Synthetic development              | Promising under investigated assumptions                   |
| R2    | Independent synthetic confirmation | Generalizes to fresh worlds of the tested model            |
| R3    | Cross-model robustness             | Survives competing generating mechanisms                   |
| R4    | Historical holdout evaluation      | Transfers to the tested unseen historical sample           |
| R5    | Prospective evaluation             | Remains useful on newly arriving observations              |
| R6    | Execution evaluation               | Evidence of practical usefulness under trading constraints |

This is a proposed research classification, distinct from the existing SDO qualification gates.

Currently, our first SDO-06B experiments belong primarily to R1.

This gives us a clear language for evaluating their results without overstating their significance.

A candidate can be worth investigating further at R1 even though it has not passed R4 or R5.

# **34. Selected scientific references**

These are the publications and research resources I would retain alongside this document.

| Reference                                                                                                               | Relevance to SDO                                    |
| ----------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------- |
| [Cont, 2001: Empirical properties of asset returns](https://doi.org/10.1080/713665670?utm_source=chatgpt.com)           | Statistical market characteristics                  |
| [Revisiting Cont's stylized facts, 2025](https://doi.org/10.1080/14697688.2025.2530637?utm_source=chatgpt.com)          | Modern reassessment of market characteristics       |
| [Morris, White and Crowther, 2019](https://doi.org/10.1002/sim.8086?utm_source=chatgpt.com)                             | ADEMP simulation research methodology               |
| [A review of Post-Earnings-Announcement Drift, 2020](https://doi.org/10.1016/j.jbef.2020.100446?utm_source=chatgpt.com) | Competing earnings-response explanations            |
| [Bailey et al.: The Probability of Backtest Overfitting](https://doi.org/10.21314/jcf.2016.322?utm_source=chatgpt.com)  | Model selection and false discoveries               |
| [Harvey, Liu and Zhu, 2016](https://doi.org/10.1093/rfs/hhv059?utm_source=chatgpt.com)                                  | Multiple testing in financial factor research       |
| [Goyal, Welch and Zafirov, 2024](https://academic.oup.com/rfs/article/37/11/3490/7749383?utm_source=chatgpt.com)        | Out-of-sample predictability limitations            |
| [Agent-Based Modeling in Financial Markets, 2026](https://doi.org/10.3934/nhm.2026043?utm_source=chatgpt.com)           | Simulation validation and identification challenges |

# **35. Final recommendation**

If I were responsible for SDO's long-term scientific direction, I would allocate future development effort approximately as follows.

### **Proposed allocation of future research effort**

Actual mathematical experiments

Empirical validation and comparison

Independent confirmation and robustness

Infrastructure improvements

Targeted simulator improvements

Suggested strategic allocation, not a measured project budget.

We have already invested heavily in infrastructure and mathematical construction.

Now the majority of our effort should shift toward experiments and learning.

My immediate recommendation is:

- Complete SDO-06B.
- Examine what its actual experiments reveal.
- Preserve the existing scientific universe.
- Start empirical fidelity research before undertaking substantial new generator changes.
- Improve only those mechanisms that materially limit a defined research question.

This analysis builds on our preceding SDO review, retained project findings and the scientific literature cited above. I have not performed a new empirical real-market calibration, estimated implementation durations or independently qualified the proposed future mechanisms. Their priorities and architecture are recommendations for subsequent owner approval.

## **The long-term vision**

I would not define SDO's success as building the world's most realistic artificial stock market.

I would define it as building a scientifically transparent environment in which we can investigate investment mathematics under many different assumptions, identify which methods are fragile, discover which ones deserve further research and understand precisely where our conclusions stop being reliable.

**The ultimate objective is not to simulate the market perfectly. It is to become much better at understanding which mathematical ideas survive the market's imperfections.**
