# Findings

Evidence on the real ES-2026-04 store, 14 days, walk-forward, out of sample. R2 is in log-RV
space against the train mean; the AUC is for ranking a high-volatility window. All bands are
2-SEM across the 13 folds, which treats each day as one observation and so is not inflated by
the overlapping forward windows inside a day.

Short version: the forward volatility forecast is strong and deployable, and the order-flow
block adds a real but modest increment over the HAR benchmark at the short horizons.

## 1. The forecaster is strong and deployable

`scripts/robustness.py --days 14`. Forward log-RV, gradient boosting, out of sample:

| horizon | HAR (GBM) R2 | HAR+flow (GBM) R2 | HAR AUC | HAR+flow AUC |
|---------|--------------|-------------------|---------|--------------|
| 1s  | +0.138 | +0.190 | 0.826 | 0.845 |
| 5s  | +0.187 | +0.248 | 0.878 | 0.883 |
| 10s | +0.318 | +0.357 | 0.886 | 0.892 |
| 30s | +0.297 | +0.379 | 0.874 | 0.880 |

The headline is the AUC. Ranking the next window as calm or busy is the execution-timing use,
and it reaches 0.83 to 0.89 out of sample. The desk does not need the exact level of future
volatility to act, it needs to know whether the next window is busy, and the forecast calls
that well. This is the deployable core, and it is the opposite of the directional result in
[opponent-modeled-toxicity](https://github.com/CoreyZhang76/opponent-modeled-toxicity), where
OOS R2 on mid-direction was near 0.05 to 0.14 and nothing beat the grid.

## 2. Order flow adds a real but modest increment over HAR, same model

`flow gain = HAR+flow R2 - HAR R2`, same model on both sides, so the gain is the order-flow
block and not the model class. `ΔAUC` is the matching gain on the high-vol ranking. `folds+`
is the fraction of the 13 walk-forward folds with a positive flow gain:

| horizon | flow gain | 2 SEM band | folds+ | ΔAUC | 2 SEM band |
|---------|-----------|------------|--------|------|------------|
| 1s  | +0.052 | [+0.036, +0.069] | 0.92 | +0.019 | [+0.011, +0.027] |
| 5s  | +0.060 | [-0.019, +0.139] | 0.85 | +0.005 | [-0.000, +0.010] |
| 10s | +0.039 | [+0.000, +0.077] | 0.85 | +0.005 | [+0.003, +0.008] |
| 30s | +0.082 | [-0.052, +0.217] | 0.69 | +0.005 | [-0.000, +0.012] |

The gain is clean at 1s, where the R2 band clears zero, 12 of 13 folds are positive, and the
AUC gain clears zero as well. At 10s the R2 gain just clears zero and the AUC gain is clean. At
5s and 30s the point estimates stay positive but the bands do not resolve even with 14 days,
because the longer-horizon target is noisier and the folds carry it. So order flow is a real
short-horizon contributor and an unresolved longer-horizon one, stated plainly.

The gain is interpretable. The order-flow features that move with forward volatility are quote
and trade intensity: `n_bbo_changes_1s`, `trade_count_1s`, `trade_volume_1s`, and `vpin_1s`.
How hard the book is being worked in the last second carries information the backward RV ladder
does not, at the shortest horizons.

## 3. Economic translation: the forecast is worth about a quarter of execution-window vol

`scripts/execution_value.py --days 14`, 10s horizon. The setup: you must execute across the
session but can choose when inside a tolerance. Concentrate trading into the third of windows
the model calls calmest and measure what you trade through, out of sample, walk-forward.

| selection | realized vol traded through | vs uniform | half-spread paid (bps) |
|-----------|-----------------------------|------------|------------------------|
| uniform (trade anytime) | 2.83e-04 | | 0.209 |
| calm by HAR | 2.06e-04 | -27.2% | 0.216 |
| calm by HAR+flow | 2.04e-04 | -28.0% | 0.218 |

Timing into the forecast-calm windows cuts the realized volatility traded through by about 27%
against trading uniformly. That is the deployable value, and it is the volatility itself, the
timing risk, that falls. The half-spread does not fall; it is flat to marginally wider in calm
windows, so the value is reduced volatility and not spread capture. Stated plainly so the pitch
does not claim a spread saving the data does not support.

The order-flow block adds a small but clean improvement over HAR in the calm selection: it picks
windows with realized vol lower by about 1%, 2.3e-06 on the 2.0e-04 base, with a 2-SEM band that
clears zero across folds. On half-spread the flow-vs-HAR difference is within noise. So order
flow helps the timing decision, and by a small margin.

## Verdict

A deployable intraday volatility forecaster for ES, benchmarked against HAR rather than a straw
man, with a real order-flow edge at sub-10s horizons and a concrete execution use. The value is
the forecast itself, which ranks busy windows at AUC 0.83 to 0.89 and cuts execution-window
volatility by about 27% when used to time trading, plus a modest, interpretable order-flow
increment on top. This is the positive, deployable counterpart to the toxicity null: the same
rigor moved from direction, where the grid already spanned the flow, to volatility, where the
forecast is strong, has a dollar-facing use, and order flow measurably helps at the short end.

Two honest limits remain. The order-flow increment is small, and most of the forecasting skill
is HAR plus nonlinearity, so order flow is an addition and not the engine. And the execution
result is a timing proxy on realized volatility, not a full market-impact model, so the 27%
is a risk reduction rather than a booked basis-point saving.

## Next steps

1. Cross-asset order flow: NQ, VIX, and ZN flow forecasting ES volatility. This is the strongest
   lever to grow the order-flow increment, since VIX is a volatility instrument by construction,
   and it becomes available once the peer instruments are ingested.
2. A fuller impact model: turn the realized-vol reduction into a booked basis-point number under
   a stated participation rate, rather than the timing-risk proxy used here.
3. A richer order-flow block: add, cancel, and modify intensities, queue ages, and book-shape
   dynamics, pre-registered as one block so the test stays honest.

## Reproduce

```
uv sync
uv run python scripts/run_vol_es.py --days 10     # the three-arm marginal-R2 table
uv run python scripts/robustness.py --days 14      # full battery: gain, folds, AUC, drivers
```
