# Method

Goal: predict near-future ES volatility, and check if order-flow features beat the standard
benchmark. Same-model baseline, error bars, and a rule to kill it if the gain is not real.

## Target

How volatile ES is over the next 1, 5, 10, and 30 seconds. Built from the tick mid price in
`forward_rv.py`. For each event we only look forward, so the target never uses past or current
data. We predict log volatility.

## Features

- HAR: past realized volatility at 10ms, 100ms, 1s, and 10s. The standard benchmark.
- Flow: the order-flow block on top of HAR. The adopted set is curated6, defined in
  `src/ofv/families.py`: queue dynamics (counts, ages, size entropy, head of queue), trade flow
  (trade and signed volume, counts, VPIN), order events (add, cancel, and modify counts, book
  updates), level-1 imbalance and book pressure, book shape (depth ratios, slopes, gaps), and
  order-flow imbalance. All look backward only. The level-like MSP features are left out on
  purpose, because they extrapolate across days and hurt out of sample. How the block was chosen
  is in FINDINGS sections 7 and 8.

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
- AUC for calling a busy window. Sizing and execution only need to know if the next window is
  busy, not its exact level, and this measures that. In `robustness.py`.
- Execution value. Trade only in the forecast-calm windows and measure the volatility traded
  through. In `execution_value.py`.

## Checks

- No leakage. The target is forward only, every feature is backward, and models train on earlier
  days and test on a later day.
- Fixed before running: the horizons, the features, the model settings, and the metric.
- Kill rule: if the flow gain does not clear zero across folds, order flow is not a volatility
  feature and we say so.
