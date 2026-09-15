# Research summary

Forecasting and trading volatility at two scales: the ES order book over seconds, and the VIX
futures curve over months. Every number is out-of-sample on real data.

## Deployable now

| result | number | where |
|---|---|---|
| Volatility forecast, calm vs busy | AUC 0.83 to 0.90 out of sample | FINDINGS 1 |
| Execution timing off that forecast | 29% less volatility traded through, about 0.8 bps a window | FINDINGS 3, 10 |
| Extend the HAR ladder past 10 seconds | +0.037 R2 over the full 67-feature adopted block | HFT_REPORT |
| Calendar spread instead of a naked short | 13% of the crash exposure at the same Sharpe | TERM_STRUCTURE |

## Order book

**The HAR ladder in the feature store stops at `realized_vol_10s`, and that is the binding
limitation.** Adding trailing realized vol at 2 minutes and 10 minutes is worth +0.0370 R2 over
the adopted block, +0.0652 at the 30-second horizon, positive on 27 of 27 scored sessions
(t = 10.84). The 2-minute rung supplies 90% of it, so in practice this is one column. Stable
across two subsample densities and two opening filters, and replicated on 430 sessions of
1-second data by an opposite route.

For scale, the entire curated 63-feature flow block is worth +0.060 at 1s over HAR. Two rungs add
+0.0142 at 1s on top of that block.

**What did not work.** A level/slope/curvature reduction of the ladder and an MSP-based
signal/noise split both look strong against the baseline (+0.025 and +0.032) and add nothing over
the two raw rungs (t = -0.50 and +0.14). Both were indirect routes to the same information. The
store's 21 untested sub-10ms columns are not measurable: the gain moves by its own size across
subsample choices.

**Time of day alone forecasts nothing** at these horizons, with negative out-of-sample R2 at all
four. The existing forecasting results are not a restatement of the intraday seasonal.

## VIX term structure

The variance risk premium is real and large: VIX futures run about 6 points above the volatility
that follows, on 91% of days.

A front/next calendar spread harvests it while carrying **13% of a naked short's crash exposure**:
on the S&P's worst 5% of days it loses 0.48x what the S&P loses, against 3.68x for the naked
short, 2013 to 2026. It does **not** earn more per unit of risk: 0.51 +/- 0.58 against 0.50 +/-
0.57, paired bootstrap p = 0.94. Trade the shape and shed the crash. It is not a free Sharpe.

Rebuilt on free Cboe settlement data, so this half reproduces from a clean clone with no vendor
key.

**The VIX level as a forecasting feature** adds 0.05 to 0.08 out-of-sample R2 to a HAR baseline on
forward SPY realized vol, largest and only significant at 21 days, which is what a 30-day forward
measure should do. Low turnover, no cost hurdle.

**Options tail hedge.** The VIX call skew is steep and fairly priced: selling it nets negative once
a spike arrives. The useful side is buying it. Long VIX calls are a capped-cost tail hedge, the
crash floor the calendar spread lacks.

## Hedge ratio

Sizing the long leg against a short front position, on VXX against VXZ, 2018 to 2026.

**Estimator.** Dividing two VIX-shock betas is identically an instrumental-variables estimate with
the shock as instrument, and it inherits IV's behaviour when the denominator leg responds weakly.
It reached 31.9 uncapped against 2.8 for a direct regression of one leg on the other, and drifts
0.25 a month against 0.07. Return is not measurably different (p = 0.30), so this is a stability
argument. The quotient remains the correct target if the objective is shock-neutrality
specifically.

**Rebalancing.** The monthly roll of 1 + k units is 94% of all turnover; ratio adjustment is 6%. A
no-trade band cuts the 6% and inflates the 94%, because it leaves a larger ratio on the book. It
saves 1.8 units a year and costs 5.4. The roll date is the right cadence, and both legs already
trade that day.

**Costs.** Frictions consume 12 to 26% of the gross premium at 15bp, 39 to 85% at 50bp. Borrow is
priced and does not change any ranking below 19.7% a year.

## Data quality, which affects other users of the store

**143 of 311 columns in the ES feature store are forward-looking**, and three families are named
as though trailing. Using `signed_ticks_1s` as a feature gives an 88.7% out-of-sample direction
hit rate that would survive a walk-forward. Exclude by prefix. No work in this repo was affected.

**A handful of rows in the first millisecond after the open carry a dislocated book.** On 12% of
sessions those rows reach 20 to 62% of the session's measured variance, and removing them lowers
measured session volatility by up to 38%. `realized_vol_*` and the forward target are both built
from that mid. Latency on the rows is normal, so this is a price-definition problem: the midpoint
of a one-sided book is not a price. One-second sampling hides it entirely.

Detail and filters in FEATURE_STORE.md.

## Ruled out

- **Direction.** Predictable at about 88% out of sample, and sub-spread, so roughly zero net.
- **Position sizing.** Volatility targeting is risk control, not alpha.
- **Cross-asset VIX** adds nothing to short-horizon ES vol forecasting: level, change and flow all null.
- **ES order flow leading the VIX** intraday, tested twice, null both times.
- **Selling the VIX skew**, and the **curve-curvature butterfly**: both good gross, net negative.
- **Timing the curve trade by its slope** does not beat holding it always-on.
- **Conditioning the hedge ratio on VRP**: a lag-selection artefact, gone when the lag is varied.
- **The carry decay** as a finding: an artefact of a sample starting in 2018.

## Limits

The order-book work is 27 scored sessions across two months of one year, ESM6 only, robust to how
it was measured and untested out of period. The hedge-ratio work is the ETP proxy on daily closes,
indicative rather than exact for a futures book. R2 is not basis points anywhere; the execution
translation exists only for the original forecaster.

## Open work

**Test the ladder feature out of period.** The maintained store holds April and May only, so there
is nothing later to score on. This unblocks the moment June sessions are added. It is the gap that
matters.

**Reconcile the hedge-ratio level with the desk.** Both sides measure the short leg at about 1.0
against a move in the front contract. The difference is the long leg, where this work measures
0.191 and the desk's 2.15 implies about 0.47. That points at different maturities rather than
different method, and the desk can settle it by quoting its current long-leg sensitivity.

**Size the tail hedge.** Long VIX calls are recommended as the crash floor the spread lacks and
the combination is never priced. That needs a keyed options pull.

**Test a size filter on the book instead of a spread filter.** The store carries resting size at
the best bid and offer, so this is runnable. It was not reached.

One item is now known to be impossible rather than undone. Extending the VIX sample past 2013
would address the thinnest part of the evidence, and the Cboe settlement archive itself begins in
2013. Contracts expiring in 2006, 2008, 2010, 2011 and 2012 all return nothing.

## Where to read more

| doc | covers |
|---|---|
| FINDINGS.md | the intraday results, numbered by question |
| TERM_STRUCTURE.md | the curve trade |
| VOL_LADDER.md | the one-column finding on its own, with every check against it |
| HFT_REPORT.md | the order-book feature research and the data problems |
| HEDGE_RATIO.md | sizing the long leg, rebalancing, costs |
| FEATURE_STORE.md | which store columns are safe as predictors |
| GLOSSARY.md | every term used, in plain language |
| ../scripts/README.md | which script answers which question |
