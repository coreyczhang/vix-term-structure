# Findings

Real ES data, 14 days, walk-forward, out of sample. Error bars are 2 SEM across the 13 folds.

Summary: the volatility forecast is strong and usable. Order flow adds a small, real gain at the
short horizons.

## 1. The forecast works

`scripts/robustness.py --days 14`

| horizon | HAR R2 | HAR+flow R2 | HAR AUC | HAR+flow AUC |
|---------|--------|-------------|---------|--------------|
| 1s  | +0.138 | +0.190 | 0.826 | 0.845 |
| 5s  | +0.187 | +0.248 | 0.878 | 0.883 |
| 10s | +0.318 | +0.357 | 0.886 | 0.892 |
| 30s | +0.297 | +0.379 | 0.874 | 0.880 |

The AUC is the number that matters. Sorting the next window as calm or busy hits 0.83 to 0.89.
The desk can act on that. Compare this to the direction project, where R2 was near 0.05 to 0.14
and nothing beat the current features.

## 2. Order flow adds a little

Flow gain = HAR+flow minus HAR, same model. ΔAUC is the same gain on the calm-vs-busy call.
folds+ is the share of the 13 folds where the gain is positive.

| horizon | flow gain | band | folds+ | ΔAUC | band |
|---------|-----------|------|--------|------|------|
| 1s  | +0.052 | [+0.036, +0.069] | 0.92 | +0.019 | [+0.011, +0.027] |
| 5s  | +0.060 | [-0.019, +0.139] | 0.85 | +0.005 | [-0.000, +0.010] |
| 10s | +0.039 | [+0.000, +0.077] | 0.85 | +0.006 | [+0.003, +0.008] |
| 30s | +0.082 | [-0.052, +0.217] | 0.69 | +0.006 | [-0.000, +0.012] |

Clean at 1s and 10s. Positive but not significant at 5s and 30s. The features that help are
trade and quote intensity: `n_bbo_changes_1s`, `trade_count_1s`, `trade_volume_1s`, `vpin_1s`.
How hard the book is worked in the last second adds something past volatility alone misses.

## 3. Execution value

`scripts/execution_value.py --days 14`, 10s horizon. Trade only in the third of windows the
model calls calmest, and measure what you trade through.

| selection | volatility traded through | vs uniform | half-spread paid (bps) |
|-----------|---------------------------|------------|------------------------|
| trade anytime | 2.83e-04 | | 0.209 |
| calm by HAR | 2.06e-04 | -27.2% | 0.216 |
| calm by HAR+flow | 2.04e-04 | -28.0% | 0.218 |

Trading in the calm windows cuts the volatility you trade through by about 28%, with a 2-SEM
band of 22% to 33% across folds. The spread does not improve, so the value is lower volatility,
not a tighter spread. Order flow picks slightly calmer windows than HAR, by about 1%.

## 4. Market-regime typing adds nothing

`scripts/regime_test.py --days 14 --k 4`. Cluster the market state into 4 regimes on the train
days, add the regime label to the model, and compare.

| horizon | base R2 | +regime R2 | regime gain | verdict |
|---------|---------|------------|-------------|---------|
| 1s  | +0.190 | +0.189 | -0.0004 | within noise |
| 5s  | +0.248 | +0.249 | +0.0016 | within noise |
| 10s | +0.357 | +0.355 | -0.0025 | within noise |
| 30s | +0.379 | +0.377 | -0.0019 | within noise |

The label adds nothing at any horizon. The boosted model already uses these features, so a
discrete type throws away resolution instead of adding it. This matches the bucketing result in
the toxicity project.

The regimes are still real and readable. Sorted calm to busy by forward vol: a calm regime about
32% of the time (forward vol 2.3e-04), a normal regime about 65% (3.0e-04), and a busy regime
about 3% (7.2e-04). So market types exist and can be named. They just do not help the forecast
beyond what the features already carry. This is the market-typing analog of poker opponent
typing: useful for description, not for accuracy.

## 5. Day-to-day stability

`scripts/robustness_stability.py --days 14`. Per test day, not just the mean. Two different
things vary, and separating them matters.

First, the absolute skill swings by day. At 10s the HAR AUC ranges from 0.785 to 0.977 across the
13 test days. So a single headline AUC is misleading. Report the range or the median, not a point.

Second, the flow gain is steadier at the short horizons. Below is the fraction of days with a
positive gain and a day-block bootstrap 95% interval for the mean, resampling whole days so the
overlap inside a day is respected:

| horizon | mean gain (AUC) | range across days | days positive | bootstrap 95% |
|---------|-----------------|-------------------|---------------|---------------|
| 1s  | +0.019 | -0.015 to +0.037 | 12/13 | [+0.011, +0.026] |
| 5s  | +0.005 | -0.011 to +0.020 |  9/13 | [+0.000, +0.010] |
| 10s | +0.006 | -0.003 to +0.014 | 12/13 | [+0.003, +0.008] |
| 30s | +0.006 | -0.008 to +0.035 |  9/13 | [+0.001, +0.013] |

At 1s and 10s the gain is positive on 12 of 13 days and the bootstrap interval clears zero. At 5s
and 30s it is positive on 9 of 13 and swings more, so those stay unresolved.

Caveat: this is within a single 14-day window. The bootstrap resamples those days, so it measures
day-to-day sampling variability, not a different month or regime. Cross-window robustness needs
data outside this window and is not tested yet.

## Verdict

A usable ES volatility forecast, with a real execution use and a small order-flow gain at short
horizons. Most of the power is HAR plus a boosted model. Order flow is an add-on, not the
engine. The 28% is a risk reduction, not booked basis points yet.

Two stability notes for anyone quoting this. The absolute skill is regime-dependent, so report
the AUC as a range, not a point. And the order-flow gain holds day to day at 1s and 10s but only
within this one window; a different month is not yet tested.

## Next

1. Cross-asset flow: NQ, VIX, and ZN flow to predict ES volatility. Best lever to grow the flow
   gain, since VIX is a volatility instrument. Needs the peer data loaded.
2. Turn the 28% into basis points with an impact model.
3. A bigger flow feature set, fixed in advance.

## Run

```
uv sync
uv run python scripts/run_vol_es.py --days 10
uv run python scripts/robustness.py --days 14
uv run python scripts/execution_value.py --days 14
uv run python scripts/robustness_stability.py --days 14
```
