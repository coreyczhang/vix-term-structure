# Order-Flow Volatility

**Bottom line: this is worth running as a firm-owned feature-research side project. It already
produces a usable ES volatility forecast, and it shows order flow adds a small but real signal
over the standard benchmark. The next step is cross-asset flow, and the only thing I need is the
peer data loaded.**

## Recommendation

Keep this as a firm-owned side project in the hft-features lab. It delivers two things today: a
volatility forecast the desk can use for sizing and execution timing, and a clear read on how
much order flow adds as a feature. Neither needs new infrastructure.

## Why it is worth it

### 1. The forecast is strong and the desk can use it

On real ES, 14 days, out of sample, it sorts the next window as calm or busy at AUC 0.83 to
0.89. Used for timing, trading in the calm windows cuts the volatility you trade through by
about 27%. This is useful even though the earlier project showed we cannot predict short-term
price direction.

### 2. Order flow adds a real, modest signal

Over the standard HAR benchmark, order flow adds a clean gain at 1s and 10s, driven by trade and
quote intensity. At 5s and 30s the gain is positive but not significant yet. So order flow is a
genuine feature contribution at the short end, and an add-on rather than the engine.

### 3. The result is rigorous and honest

Same model on the baseline and the test, so the gain is the features and not the model. Error
bars across days, leakage-safe by construction, and a kill rule fixed before running. Where the
signal does not resolve, the writeup says so.

### 4. It builds on the prior work

This is the successor to
[opponent-modeled-toxicity](https://github.com/CoreyZhang76/opponent-modeled-toxicity), which
was a clean null on price direction. The idea comes from my poker engine,
[TiltStack](https://github.com/THETILTED1/TiltStack), and the transferable part is variance
thinking: judge how wild the next moment is, then size to it. Reading an opponent does not carry
over, and I do not claim it.

## Next step and what I need

Cross-asset flow, using NQ, VIX, and ZN order flow to predict ES volatility, is the strongest
lever to grow the order-flow signal. VIX is a volatility instrument, so it is the natural place
to look. It needs the peer instruments loaded into the store. After that, turning the 27% into
basis points with an impact model.

## Method

Three models, out of sample, walk-forward. HAR is the standard volatility benchmark, HAR boosted
is the fair bar, and HAR plus flow is the test. The two boosted models differ only by the flow
features, so the gain is the features and not the model. Detail in [METHOD.md](METHOD.md).

## Results

Full tables with error bars in [FINDINGS.md](FINDINGS.md).

| horizon | HAR AUC | HAR+flow AUC | flow R2 gain |
|---------|---------|--------------|--------------|
| 1s  | 0.826 | 0.845 | +0.052 |
| 10s | 0.886 | 0.892 | +0.039 |

## Run

```
uv sync
uv run python scripts/run_vol_es.py --days 10        # the three-model table
uv run python scripts/robustness.py --days 14         # gain, folds, AUC, drivers
uv run python scripts/execution_value.py --days 14    # the timing result
```

## Layout

```
README.md      this proposal
METHOD.md      how the test works
FINDINGS.md    the results
src/ofv/       forward_rv.py (target), features.py (features + loader), arms.py (models)
scripts/       run_vol_es.py, robustness.py, execution_value.py
tests/         smoke tests
```
