# Progress report — order-flow and volatility research

*Week ending 10 August 2026. All results are out-of-sample on real data.*

## Bottom line

Short-horizon ES volatility is forecastable (AUC 0.83–0.90, out-of-sample). Its one deployable use
is execution timing, now confirmed as basis-point savings on the live order book. The edge is
execution and risk management built on a working volatility forecast, not a new directional signal.

## Recommendation

Continue as a firm-owned research effort. Two inputs are required to advance it: access to desk
execution records or a calibrated impact model, to convert the timing result into booked basis
points; and compute to generate additional feature-store months, to validate across regimes.

## 1. The forecast works and has a deployable use

- The forecaster ranks the next seconds calm versus busy at AUC 0.83–0.90, out-of-sample on real ES.
- Scheduling execution into the forecast-calm windows reduces the volatility traded through by
  approximately 29 percent.
- This was confirmed on the real ten-level order book: the reduction holds, and it is a net
  execution gain for orders up to about 0.5 percent of daily volume. Larger orders concentrate into
  thinner windows and must be spread across more days.

## 2. Direction and sizing are not sources of alpha

- Direction is predictable (88 percent sign accuracy) but sub-spread: the edge is smaller than the
  bid-ask spread, so net of transaction costs the return is approximately zero.
- Volatility targeting does not improve the Sharpe ratio at matched risk; it is risk control.
  Conditional de-risking preserves the Sharpe ratio and reduces drawdown.
- Cross-asset VIX adds nothing to short-horizon ES volatility forecasting.

## 3. The variance risk premium is harvestable but modest

- The premium is large and persistent: VIX futures average 6.2 volatility points above subsequent
  realized volatility, positive on 91 percent of days.
- A roll-aware, cost-inclusive short-volatility carry returns a Sharpe ratio of approximately 0.31
  after volatility targeting, with substantial drawdowns.
- It does not diversify a long-equity book; it shares the equity crash.

## Deliverables

Interactive tools (forecaster, position sizing, summary) are live at
coreyzhang76.github.io/es-position-sizing and linked to the code. Methodology and full results are
in the `order-flow-volatility` repository (FINDINGS sections 1–12; VOL_STRATEGIES.md).
