# Method

Goal: predict near-future ES volatility, and check if order-flow features beat the standard
benchmark. Same-model baseline, error bars, and a rule to kill it if the gain is not real.

## Target

How volatile ES is over the next 1, 5, 10, and 30 seconds. Built from the tick mid price in
`forward_rv.py`. For each event we only look forward, so the target never uses past or current
data. We predict log volatility.

## Features

- HAR: past realized volatility at 10ms, 100ms, 1s, and 10s. The standard benchmark.
- Flow: order-flow features on top of HAR. Order-flow imbalance, VPIN, trade and quote counts,
  trade volume, spread, book pressure, book churn, and a few more. All look backward only. These
  measure how hard the book is being worked.

## Models

All tested out of sample, walk-forward, R2 against the train mean.

1. HAR, linear (Ridge). The classic benchmark.
2. HAR, boosted (GBM). Same model as the test. The fair bar.
3. HAR plus flow, boosted (GBM). The test.

Flow gain = model 3 minus model 2. Same model on both sides, so the gain is the features. If the
baseline were linear and the test boosted, the gain could be the model instead of the features.
Keeping the model equal removes that.

## Metrics

- R2 in log-volatility space. The research metric.
- AUC for calling a busy window. The desk only needs to know if the next window is busy, and
  this measures that. In `robustness.py`.
- Execution value. Trade only in the forecast-calm windows and measure the volatility traded
  through. In `execution_value.py`.

## Checks

- No leakage. The target is forward only, every feature is backward, and models train on earlier
  days and test on a later day.
- Fixed before running: the horizons, the features, the model settings, and the metric.
- Kill rule: if the flow gain does not clear zero across folds, order flow is not a volatility
  feature and we say so.
