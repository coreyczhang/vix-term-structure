# Progress report for order-flow and volatility research (3-12 August 2026)

## Bottom line

Short-horizon ES volatility is forecastable (AUC 0.83–0.90, OOS), and its deployable use is execution
timing, confirmed as basis-point savings on the live order book. The same volatility question at the
macro scale is the VIX term structure, where a calendar spread harvests the variance risk premium
while shedding most of the crash. The edge is execution, risk management, and a crash-hedged premium
harvest built on a working volatility forecast, not a new directional signal. All results are
out-of-sample on Databento data.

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

## 3. The VIX term structure harvests the premium with far less crash risk

- The premium is large and persistent: VIX futures average 6.2 volatility points above subsequent
  realized volatility, positive on 91 percent of days.
- Shorting the front outright captures this premium but carries the full equity crash: a beta of 3.2
  to ES and an 89 percent gross drawdown, and only about a 0.31 Sharpe ratio once sized to an
  investable risk level (a 27 percent drawdown at that size).
- Trading the front-to-next calendar spread instead keeps more of the carry at approximately one
  quarter of the crash beta (0.73 Sharpe gross; roughly 0.43 net in futures and 0.73 net in the liquid
  ETF wrapper). The durable result is structural, trading the shape of the curve rather than its level,
  not a free Sharpe ratio.
- The intraday forecaster connects to this trade as a risk filter, flagging when to step out of short
  volatility, not as a predictor of the curve's direction.

## Deliverables

Interactive tools (VIX term structure, forecaster, position sizing, overview) are live at
coreyzhang76.github.io/es-position-sizing and linked to the code. New this week: an interactive VIX
term-structure page (coreyzhang76.github.io/es-position-sizing/term_structure.html) that steps from a
naked short to the calendar spread on real 2018-2026 data, showing the crash exposure fall away as the
next-month hedge is added.
