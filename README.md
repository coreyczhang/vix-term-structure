# Order-Flow Volatility

Firm-owned feature research for the hft-features lab, on futures order books. One question: do
order-flow features help predict near-future volatility better than the standard benchmark? On
real ES data the answer is yes, by a small amount, and the volatility forecast itself is strong
enough to use.

## What it does

Predicts how volatile ES will be over the next 1 to 30 seconds from order-book features, then
checks whether order-flow features add anything over the standard volatility benchmark (HAR).

## Why volatility

The earlier project,
[opponent-modeled-toxicity](https://github.com/CoreyZhang76/opponent-modeled-toxicity), showed
we cannot beat the current features at predicting short-term price direction. Volatility is
different. It is predictable, and the desk already uses a volatility forecast to size trades and
to pick when to execute. So this is useful even where a direction forecast is not.

## Poker origin

The idea comes from my poker engine, [TiltStack](https://github.com/THETILTED1/TiltStack). The
useful part is estimating variance, not modeling an opponent. In poker you size a bet by how
wide the range of outcomes is. Here you size and time trades by how volatile the next few
seconds will be.

| TiltStack (poker) | This project |
| --- | --- |
| Judge the spread of outcomes before betting | Judge the spread of price moves before trading |
| Read the table to gauge risk | Read the order flow to gauge risk |
| Size the bet to volatility | Size and time the trade to volatility |

## Method

Three models, all tested out of sample on later days. The baseline and the test use the same
model, so any gain is the features and not the model.

1. HAR: the standard volatility benchmark, built from past volatility at several windows.
2. HAR, boosted: same features, gradient boosting. The fair bar.
3. HAR plus flow, boosted: adds the order-flow features.

The result is the gap between 3 and 2. Details in [METHOD.md](METHOD.md).

## Results

Real ES, 14 days:

- The forecast is strong. It sorts calm from busy windows with AUC 0.83 to 0.89.
- Order flow adds a small, real gain at 1s and 10s. At 5s and 30s the gain is positive but not
  significant.
- Used for timing, trading in the calm windows cuts the volatility you trade through by about
  27%.

Full numbers in [FINDINGS.md](FINDINGS.md).

## What you can deploy

- A volatility forecast for ES that flags calm vs busy windows.
- The order-flow features that help at short horizons, which are trade and quote intensity.
- A forward-volatility target builder that works for any instrument in the store.

## Run

```
uv sync
uv run python scripts/run_vol_es.py --days 10        # the three-model table
uv run python scripts/robustness.py --days 14         # gain, folds, AUC, drivers
uv run python scripts/execution_value.py --days 14    # the timing result
```

## Layout

```
README.md      this file
METHOD.md      how the test works
FINDINGS.md    the results
src/ofv/       forward_rv.py (target), features.py (features + loader), arms.py (models)
scripts/       run_vol_es.py, robustness.py, execution_value.py
tests/         smoke tests
```
