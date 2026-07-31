# Order-Flow Volatility

A firm-owned feature-research project for the hft-features lab, on futures order books. It asks
a single question: does the order-flow block forecast forward realized volatility over the
standard HAR benchmark, and at which horizon does that information live? The answer is a feature
block the lab can deploy for volatility forecasting, position sizing, and execution timing.

## Why volatility, and why this is not the toxicity null

The prior study, [opponent-modeled-toxicity](https://github.com/CoreyZhang76/opponent-modeled-toxicity),
established a clean null: for short-horizon mid-price *direction*, the hand-crafted grid already
spans the order flow, and neither a linear nor a learned encoder added tradable edge. That is a
real result, and it points somewhere useful. Direction at millisecond horizons sits inside the
spread and is close to spanned. Volatility is a different object. It clusters, it is one of the
most forecastable quantities in market data, and the desk uses a good volatility forecast every
day for sizing and for choosing when to execute. So a volatility edge is deployable even where a
directional edge is not. This project moves the same rigor from direction, where it found a null,
to volatility, where the signal is real.

## The poker origin

The idea comes from my poker engine, [TiltStack](https://github.com/THETILTED1/TiltStack). The
transferable piece is variance estimation, not opponent modeling. In poker you size a bet to the
distribution of outcomes and your risk of ruin, which means reading the table state to gauge how
wild the next spot is likely to be, then acting on that variance estimate rather than on a point
guess. Here the analog is reading the order-flow state to forecast the variance of the near-future
price path, which the desk then sizes and times against.

| TiltStack (poker) | This project |
| --- | --- |
| Estimates the variance of outcomes before sizing a bet | Estimates the variance of near-future price moves before sizing and timing |
| Reads the table state, stacks, board, and action, to gauge risk | Reads the order-flow state, OFI, VPIN, and book churn, to gauge risk |
| Sizing responds to the volatility of the spot, not the mean alone | Sizing and execution respond to forecast volatility, not direction alone |

The order-flow-as-opponent framing from the toxicity work does not carry, because order flow is a
continuous aggregate of many agents rather than one discrete adversary. Variance estimation is the
honest transfer, and it is the part of TiltStack that actually applies.

## Question

Forecast forward realized volatility of ES at 1s, 5s, 10s, and 30s from backward features, and
measure whether the order-flow block adds predictive power over the HAR ladder. HAR is the
benchmark every volatility forecast has to clear. The order-flow block is the candidate feature
family.

## Method

Three arms, scored out of sample, walk-forward, R2 in log-RV space. Full detail in
[METHOD.md](METHOD.md).

1. `har_lin`: Ridge on the HAR ladder. The classic linear benchmark.
2. `har_gbm`: gradient boosting on the HAR ladder. Same model as the test arm, the fair bar.
3. `flow`: gradient boosting on HAR plus the order-flow block.

The headline is `flow gain = flow - har_gbm`, the marginal R2 of the order-flow block with the
model held fixed, so a gain is order flow and not nonlinearity the linear HAR could not fit. This
is Lucia's same-model point from the toxicity review, applied from the start.

## Result

On the real ES store, 14 days, walk-forward, the forward volatility forecast is strong and
deployable. It ranks the next window as calm or busy at AUC 0.83 to 0.89 out of sample, which
is the quantity the desk acts on for execution timing and sizing. That is far above the
near-0.05 to 0.14 R2 that mid-price direction managed in the toxicity study. On top of that,
the order-flow block adds a real but modest increment over a same-model HAR benchmark: the gain
is clean at 1s and 10s, in both R2 and the high-vol ranking, and stays positive but within
noise at 5s and 30s. The drivers are quote and trade intensity, which is interpretable. Put to
work for execution timing, concentrating trading into the forecast-calm third of windows cuts
the realized volatility traded through by about 27% against trading uniformly. The full tables
with 2-SEM bands are in [FINDINGS.md](FINDINGS.md). This is the positive, deployable counterpart
to the toxicity null.

## Deployables

- A deployable intraday volatility forecaster for ES that ranks calm-vs-busy windows at AUC
  0.83 to 0.89, benchmarked against HAR rather than a straw man, with the horizon where the
  order-flow information lives identified from the decay curve.
- The order-flow feature block that adds to HAR at sub-10s horizons, with the driving features
  identified as quote and trade intensity.
- A forward realized-vol target builder that is causal by construction and reusable for other
  instruments in the store.
- The honest translation step: any R2 or AUC gain is carried into sizing and execution-timing
  terms before it is called deployable.

## Scope

- The baseline is the gradient-boosted HAR, not the linear one, so a win is the order-flow block
  and not model class.
- R2 is the research metric. A clean R2 gain still has to survive the economic translation to
  count as deployable.
- Cross-asset order flow, NQ, VIX, and ZN flow forecasting ES volatility, is the natural next
  extension once the peer instruments are ingested. It is out of scope for this first pass, which
  runs on the single-instrument ES store available today.
- Leakage-safe: the target is strictly forward, every feature is backward, and models are fit on
  train days and tested on later days, rolled forward.

## Reproduce

```
uv sync
uv run python scripts/run_vol_es.py --days 10        # three-arm marginal-R2 table
uv run python scripts/robustness.py --days 14         # full battery: gain, folds, AUC, drivers
uv run python scripts/execution_value.py --days 14    # economic translation: timing value
```

## Layout

```
README.md      this project
METHOD.md      the three-arm, forward-RV, decay-curve method
FINDINGS.md    the evidence on the real ES store
src/ofv/       forward_rv.py (causal target), features.py (HAR + flow, loader), arms.py (arms)
scripts/       run_vol_es.py (three arms), robustness.py (full battery), execution_value.py (timing)
tests/         smoke tests: target causality and flow-gain detection
```
