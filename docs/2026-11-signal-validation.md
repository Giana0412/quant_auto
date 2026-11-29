# What didn't work, and why — validating return signals on S&P 500 stocks and ETFs

*November 30, 2026 · @Giana · [한국어](2026-11-signal-validation.ko.md)*

In November 2026 I tested nine return signals on US large caps and ETFs using free price and filing data. Eight were negative. The one positive was volatility forecasting (HAR-X + earnings calendar). The most useful result was not a new signal: it was confirming that the two rankings my daily briefing had been presenting as buy candidates actually cost 3–7 percentage points a year.

## Results at a glance

None of the nine studies produced a profitable signal. Only volatility forecasting kept an improvement, and that improvement does not depend on trading costs. Every study ran on the S&P 500 (with historical index membership, including removed names) or on 19 GICS sector / region / style ETFs.

| Study | Question | Key numbers | Verdict |
|---|---|---|---|
| Cross-sectional return prediction | Can ML predict next-month excess returns? | Every model OOS R² < 0, IC ≤ 0.02, LightGBM · MLP no better than Ridge | Negative |
| Volatility forecasting | Can we beat HAR? | QLIKE −5.7% (1-day) · −18.2% (5-day); 61–72% of the gain comes from the earnings calendar | **Positive** |
| Earnings surprise | Does predicting surprises make money? | AUC .69 / .75, but the predictable part is already in the price (t 9); DSR .06 | Negative |
| Lazy Prices | Do firms whose filing text changes underperform? | IC ≤ 0.008; 31 variants, Holm p 1.00 | Negative |
| PEAD | Can post-earnings drift be harvested? | drift20 Q5−Q1 +0.72% (t 3.6) only after 2020; with full costs, a $10M long book earns +0.95%/yr, Sharpe 0.11 | Negative |
| Agent alpha | Can an LLM agent find signals by looking at backtests? | Feedback arm: dev Sharpe 0.64 → test 0.05; exploration 0.25 · one-shot 0.23 | Negative |
| Filing event calendar | Do scheduled events disclosed in 10-K/10-Q flag large moves? | 4σ hit-rate ratio 1.05–1.58, variance ratio ≈ 1, best z 2.3 (Holm p ≈ .10) | Negative |
| Stock screener replacement | Do the production ranking or five alternatives beat equal weight? | Production ranking −3.6 pp/yr (t −1.96); best alternative PEAD+ Holm p .25 | Negative |
| ETF rotation | Does following the briefing's ETF ranking win? | Production rule −7.0 pp/yr (t −4.4); every alternative also fails in the unseen 2000–09 period | Negative |

Details, tables and code for each study: [`ml/research/STUDIES.md`](../ml/research/STUDIES.md), [`ml/pead/`](../ml/pead/).

## How I tested

I applied the same framework to every study. The goal was to make it hard to say "it worked."

1. **Write the decision rule first.** For the screener and rotation studies, the pass criterion (e.g. Holm-adjusted p < .05 after 10 bp costs, *and* positive in both sub-periods) was written in the code header before running.
2. **Keep an unseen test period.** Agent alpha sealed 2023–26; the ETF rotation follow-up used 2000–09 as its test period.
3. **Plant the answer to check the plumbing.** Feeding next month's return in as the score should win by a lot (+17 to +224 pp). Planting a return from before entry should give zero.
4. **Shake the signal timing.** Lag the signal one day, shift the rebalance start date 21 ways, and check that the conclusion holds.
5. **Discount for how much you looked.** Holm correction when testing several signals at once; Deflated Sharpe when running many backtests.
6. **Isolate the agent.** Only the parent process holds the labels; agent code runs in a macOS sandbox with network and file writes blocked; features come as snapshots with month and stock ids randomized.

## Why it didn't work

Most negative results point the same way as already-known effects. They are less a new finding than a confirmation that those effects hold in this data.

- **One-month momentum sits on the wrong side of reversal in large caps.** The production ranking (21-day relative return ÷ √volatility) was negative for both stocks and ETFs — the same direction as short-term reversal (Jegadeesh 1990).
- **Equal weight is hard to beat.** Both the 6-stock book and the 5-ETF book did worse than simply holding everything (consistent with the 1/N result of DeMiguel et al. 2009). For ETFs, the book rule itself left the excess above the 20% cap in cash (19% on average), which caused more than half the loss.
- **Predictable ≠ profitable.** Surprises are predictable, but that part was already in the price before the prediction date. PEAD survives, but its round-trip breakeven is ~40 bp, so it disappears once all costs are included.
- **Feedback amplifies overfitting.** The more backtests the agent saw, the better its dev results and the worse its test results. Test Sharpe peaked at ~10 backtests (0.35) and fell to 0.04.
- **Large caps rarely move on a single event.** Outside earnings, 4σ moves are only 0.38% of stock-days, and scheduled events in filings barely raise that probability.
- **The remaining positive is where the information is.** Most of the volatility-forecasting gain came not from the model but from one input: *when is the earnings release?*

## What changed in production

The results went straight into the daily morning briefing. Every ranking signal that could be read as "buy this" is now informational only.

| Item | Before | After | Evidence |
|---|---|---|---|
| Stock ranking `[스크리닝]` | Buy candidates | Marked informational | Screener replacement study |
| Model book `[포지션 사이징]` | Top 6 ranked stocks, inverse-vol | Equal weight across all stocks passing the filter (~200) | Screener replacement study |
| ETF ranking `[지역]` / `[섹터]` / `[스타일]` | Rotation signal | Marked informational | ETF rotation study |
| `[백테스트]` line | Hit rate over last 12 rebalances | First line shows the 2009–26 long-run result | ETF rotation study |
| Paper tracking | Records the 6-stock book | Records and grades the equal-weight book as a separate kind | Screener replacement study |
| Agent opinion | LLM opinion on the 6-stock book | Skipped when the book is equal weight | Screener replacement study |

Code: PRs [#28](https://github.com/Giana0412/quant_auto/pull/28)–[#31](https://github.com/Giana0412/quant_auto/pull/31).

## Limitations

The negative verdicts here are reliable; positive or "almost worked" numbers should be discounted.

- **The same data was looked at many times.** Each study followed its own pre-registered rule, but several studies reused the same S&P 500 2014–26 period, and the rules were set by the same person who had seen earlier results.
- **The production universe is approximated.** The real screener uses top ETF holdings (half small/mid-cap) and an ACWI benchmark, which cannot be reconstructed historically, so S&P 500 and SPY stand in.
- **Some tests have low power.** Agent alpha has 15 sessions, so test-period differences between arms are |t| < 0.4. A 6-stock book's one-year record can barely tell a good signal from a bad one.
- **Costs are simplified.** Fixed one-way bp; hedging costs, borrow fees and market impact are included only for PEAD. Delisting returns are set to zero.
- **Review was internal only.** Independent review was done by a separate agent reviewer; there was no human peer review.

## Next

I am stopping the search for return signals in US large caps and ETFs with free price data. Most market participants have already combed this area, so the same methods are likely to keep producing negatives.

- **Move to the risk side.** The one positive, volatility forecasting, is now in the [risk-lab](https://github.com/Giana0412/risk-lab) VaR, but violations still cluster in time (independence test p .002).
- **Look at markets with more information asymmetry.** Thinly covered markets such as Korean small/mid caps are worth re-examining with the same framework.
- **Keep the framework.** Pre-set decision rules, sealed test periods, planted-signal checks and multiple-testing correction go in front of any new signal.
