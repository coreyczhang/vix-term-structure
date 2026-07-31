# Method

The object is a forward realized-volatility forecast for ES, and the question is whether the
order-flow block adds predictive power over the standard HAR benchmark. The design follows the
same discipline Lucia asked for on the toxicity work: a strong same-model baseline, marginal
R2 with error bars, decay curves across horizon, and a pre-committed kill.

## Target

Forward realized volatility over the open interval `(t, t+H]`, built from the tick mid path in
`forward_rv.py`. For an event at time `t`, the target sums the squared log-mid returns of the
events that fall strictly after `t`, up to `t+H`, and takes the root. Returns into `t` are
excluded, so the target never sees the present or the past. We forecast `log(RV + eps)`, the
standard scale for realized volatility, at horizons 1s, 5s, 10s, and 30s.

Every predictor feature is backward or contemporaneous as of `t`. The forward window is the
only forward-looking quantity, and rows whose window would run past the RTH close are dropped.

## Features

- HAR: a ladder of backward realized-vol windows (`realized_vol_10ms`, `_100ms`, `_1s`,
  `_10s`). This is the intraday analog of the Corsi HAR model and the benchmark any volatility
  forecast has to clear.
- FLOW: the order-flow block on top of HAR. Order-flow imbalance and VPIN at 100ms and 1s,
  signed and total trade volume, trade and quote counts, book-revision bursts, spread, level-1
  imbalance, book pressure, time since last trade, consecutive same-side trades, and tick runs.
  These are the quantities theory ties to volatility: how hard the book is being worked.

## Three arms

All arms are scored out of sample, walk-forward, with R2 measured against the train mean.

- `har_lin`: Ridge on the HAR ladder. The classic linear benchmark.
- `har_gbm`: gradient boosting on the HAR ladder. The same model as the test arm, so it is the
  fair bar.
- `flow`: gradient boosting on HAR plus the order-flow block.

The headline is `flow gain = flow - har_gbm`, the marginal R2 of the order-flow block with the
model class held fixed. This is the point Lucia made on the toxicity work: if the baseline is
linear and the test arm is boosted, a gain can be nonlinearity the baseline never had a chance
to fit. Holding the model fixed removes that confound. `har_gbm - har_lin` is reported
separately so the nonlinearity in HAR itself is visible.

## Decay curve, not a scalar

Score every arm across horizons and compare the curves. How the flow gain grows or fades from
1s to 30s is more informative than any single number, and it is what tells the desk which
horizon the order-flow information actually lives at.

## Decision metric

R2 in log-RV space is the research metric, and it is not what the desk acts on. So the battery
in `robustness.py` also scores a decision-relevant quantity: the AUC for ranking the next window
as high-volatility, defined as the top tercile of forward RV by a threshold taken from the train
days only. This is the execution-timing use, where the desk needs to know whether the next
window is busy rather than its exact level. Both arms are scored, and the gain is reported
alongside the R2 gain so a small R2 move can be read in terms the desk understands.

## Robustness

- Per-fold consistency: the fraction of walk-forward folds with a positive flow gain, so a
  result is not one lucky day.
- Interpretability: the order-flow features that move with the target, by univariate
  correlation, so a gain can be tied to a mechanism rather than left as a black box.

## Baseline, latency, economic significance

- The bar is `har_gbm`, the same strong model as the test arm.
- R2 and AUC are research and decision metrics. A statistically clean gain still has to be
  translated into economic terms, position sizing and execution timing in basis points, before
  it counts as deployable. R2 alone is not the claim.

## Leakage and pre-registration

The scaler and every model are fit on the training days only and evaluated on a held-out later
day, rolled forward. Fixed before running: the horizons, the HAR ladder, the flow block, the
GBM config, the marginal-R2 metric, and the kill. The kill: if the flow gain does not clear
zero out of sample across folds, the order-flow block is not a volatility feature and the
result is written up as such.
