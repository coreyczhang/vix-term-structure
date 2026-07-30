# Findings

Evidence on the real ES-2026-04 store, 10 days, walk-forward, R2 in log-RV space against the
train mean. Short version: forward realized volatility is strongly forecastable from backward
microstructure features, and the order-flow block adds a real but modest increment over a
same-model HAR benchmark at the short horizons.

## 1. Forward realized volatility is strongly forecastable

`scripts/run_vol_es.py --days 10`. Forward log-RV at four horizons, three arms, all scored out
of sample on a held-out later day and rolled forward:

| horizon | HAR (Ridge) | HAR (GBM) | HAR+flow (GBM) |
|---------|-------------|-----------|----------------|
| 1s  | +0.066 | +0.137 | +0.195 |
| 5s  | +0.086 | +0.196 | +0.283 |
| 10s | +0.080 | +0.351 | +0.409 |
| 30s | +0.071 | +0.277 | +0.412 |

The forecast is real and usable. Out-of-sample R2 reaches about 0.41 at 10s and 30s. This is
the deployable core, and it is the opposite of the directional result in
[opponent-modeled-toxicity](https://github.com/CoreyZhang76/opponent-modeled-toxicity), where
OOS R2 on mid-direction was near 0.05 to 0.14 and nothing beat the grid. Volatility is the more
forecastable object, which is why the desk can act on it.

Nonlinearity matters a lot here. Gradient boosting on the same HAR ladder roughly doubles to
quadruples the linear HAR R2. This is exactly why the flow test has to use the same model on
both sides, or the model class would be mistaken for a feature effect.

## 2. Order flow adds a real but modest increment over HAR, same model

`flow gain = HAR+flow (GBM) - HAR (GBM)`, the marginal R2 of the order-flow block with the
model held fixed, with a 2-SEM band across the 9 folds:

| horizon | flow gain | 2 SEM band | verdict |
|---------|-----------|------------|---------|
| 1s  | +0.058 | [+0.037, +0.079] | clears 0 |
| 5s  | +0.087 | [-0.025, +0.198] | within noise |
| 10s | +0.057 | [+0.006, +0.109] | clears 0 |
| 30s | +0.135 | [-0.050, +0.320] | within noise |

Every point estimate is positive, and the gain clears zero at 1s and 10s. At 5s and 30s the
point estimate is positive but the band is too wide to call, because 10 days gives only 9 folds
and the longer-horizon target has overlapping forward windows that inflate fold-to-fold
variance. So the honest read is a clean short-horizon contribution and an unresolved longer
horizon that more days should tighten.

## Verdict

A working, deployable intraday volatility forecaster, benchmarked against HAR rather than a
straw man, with a real order-flow contribution at the short horizons. This is the positive,
deployable counterpart to the toxicity null: the same rigor moved from direction, where the
grid already spanned the flow, to volatility, where order flow measurably helps and the forecast
is strong enough to size and time against.

Two honest limits remain before this is called an edge in dollars. The R2 gain is in log-RV
space and still has to be translated into sizing and execution-timing terms. And the
longer-horizon bands need more days to resolve. Both are named in the next steps, not papered
over.

## Next steps

1. More days to tighten the 5s and 30s bands and confirm the decay-curve shape.
2. Economic translation: carry the forecast into position sizing and execution timing and
   measure the effect in basis points, not R2.
3. Cross-asset order flow: NQ, VIX, and ZN flow forecasting ES volatility, once the peer
   instruments are ingested. This is the natural extension and the strongest prior, since VIX
   is a volatility instrument by construction.

## Reproduce

```
uv sync
uv run python scripts/run_vol_es.py --days 10
```
