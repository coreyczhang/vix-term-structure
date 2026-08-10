# Weekly progress report — order-flow & volatility research

*Prepared Aug 10, 2026. All numbers out-of-sample on real data, with caveats noted.*

**TL;DR.** Short-horizon ES volatility is forecastable (AUC ~0.90). This week I pinned down the one
clearly deployable use — **execution timing** — and confirmed it as real basis-point savings on the
actual order book. I also mapped the volatility-strategy landscape and measured the variance risk
premium on our own data. The honest through-line: the edge is **execution + risk management on a
working vol forecast, not a new directional alpha.**

## Shipped this week
- **Execution economics, end to end.** Turned the ~29% "less volatility traded through" timing
  result into basis points (timing risk + market impact), then **built a fill simulator on the real
  10-level ES book** and confirmed it: calm-tilting cuts vol-traded-through ~30% and is a *net*
  execution win for small orders (≤0.5% of daily volume); larger orders must spread over more days.
- **Sizing / vol-targeting settled.** Showed vol-targeting does *not* beat fixed on Sharpe — it's
  risk control, not alpha — and that *conditional* de-risking keeps Sharpe while cutting the tail.
  Built an interactive sizing tool (4 signals × fixed / vol-targeted / conditional).
- **Volatility-strategy landscape + VRP.** Reviewed VRP harvesting, dispersion, VIX sector rotation,
  and dynamic vol-targeting — which are runnable with our data (only VRP). Measured the VRP on our
  VIX-futures + ES data and built a roll-aware, net-of-cost short-vol carry backtest.
- **Tools & data.** Published the forecaster, sizing tool, and a one-page summary as live pages
  linked to the code; pulled the VX term structure and ES MBP-10 for the above.

## Headline results
- **Forecaster:** ranks the next seconds calm-vs-busy at **AUC 0.83–0.90** OOS on real ES.
- **Execution timing:** **~29%** less volatility traded through; net execution win at low
  participation (≤0.5%/day), confirmed on real book fills.
- **VRP:** premium is real and large (**+6.2 vol points, positive 91% of days**); a roll-aware carry
  nets **~0.31 Sharpe** after vol-targeting, with deep drawdowns.

## Honestly killed this week
- **Direction is not tradable** — 88% sign-hit but sub-spread; net of costs ≈ zero.
- **Sizing is not alpha** — risk control only (on ES, high-vol days pay, so blanket vol-targeting
  sells the winners).
- **VRP does not diversify a long-equity book** — it shares the crash (+0.6 tail correlation).
- **Cross-asset VIX** adds nothing to short-horizon ES vol forecasting.

## Live
Tools: https://coreyzhang76.github.io/es-position-sizing/ (sizing) ·
`/forecaster.html` · `/summary.html`. Code, methodology, and full findings in the
`order-flow-volatility` repo (FINDINGS §1–12, VOL_STRATEGIES.md).

## What I need / next
- **Desk execution logs or a calibrated impact model** (cross-team) — to convert the ~29% into
  *booked* basis points rather than a simulated estimate.
- **Compute to generate more feature-store months** — the standing gate on cross-regime validation.
- Next: NQ / ZN cross-asset flow; harden the execution scheduler; horizon-matched vol forecast if we
  ever want to monetize the forecaster through options.
