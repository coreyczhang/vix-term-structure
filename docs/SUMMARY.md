# Order-flow & volatility research — one-page summary

*What works, what doesn't, and what's deployable. Every number is out-of-sample on real data, with
error bars; nothing here is a paper result. Details in [FINDINGS.md](../FINDINGS.md) and
[VOL_STRATEGIES.md](VOL_STRATEGIES.md); live tools at
https://coreyzhang76.github.io/es-position-sizing/.*

## The one-line thesis
Short-horizon **volatility is forecastable** on ES, and that forecast has one clearly deployable
use — **execution timing** — plus a supporting role in **harvesting the volatility risk premium**.
Direction is not tradable net of costs, and position sizing is risk control, not alpha. The honest
edge is timing and risk management, not a new alpha signal.

## What works
1. **The vol forecaster.** Ranks the next few seconds calm-vs-busy at AUC 0.83–0.90 OOS on 14 days
   of real ES. Most of the power is HAR; order flow adds a real but modest short-horizon gain
   (curated feature block). *This is the core asset.*
2. **Execution timing — the deployable edge.** Trading in the forecast-calm third of windows cuts
   the volatility traded through ~29% (band 23–34%). In basis points: ~0.8 bps/window less
   timing risk, and ~29% lower market impact **if child orders are sized to volume (POV)** — dumping
   a fixed clip into thinner calm windows raises impact instead. (FINDINGS §3, §10.)
3. **VRP harvesting — a real but modest premium.** On our VIX-futures + ES data the variance risk
   premium is real and large (+6.2 vol points, positive 91% of days). A roll-aware short-vol carry
   nets ~0.31 Sharpe with −27% drawdowns after vol-targeting to a 12% book — a harvestable risk
   premium, not a high-Sharpe alpha, and it shares equities' crash (does not diversify a long book).
   (VOL_STRATEGIES.md.)

## What doesn't (tested and dropped, honestly)
- **Direction is not tradable.** Flow predicts the next move's sign strongly OOS, but the edge is
  sub-spread — net of the bid-ask it's ~zero. (FINDINGS §9.)
- **Sizing is not alpha.** Vol-targeting does not beat fixed on Sharpe at matched risk (on ES the
  high-vol days pay); it's drawdown/risk control. Conditional de-risking keeps Sharpe and cuts the
  tail. (FINDINGS §11, live sizing tool.)
- **Cross-asset VIX adds nothing** to short-horizon ES vol forecasting (level, change, and flow all
  null on this window). (FINDINGS §6.)
- **Dispersion / VIX sector rotation** — not runnable with our data/infra, or off our lane.

## Deployable now vs needs more
- **Now:** the forecaster + execution-timing scheduler (POV-sized), on ES, on the CME feed we have.
- **Needs work:** turn the ~29% into booked bps with real desk execution logs or a desk-calibrated
  impact model (cross-team). A book-replay execution simulator on real L10 book data now runs
  (FINDINGS §12): calm-tilting cuts vol-traded-through ~30% and is a *net* execution win for small
  parents (≲0.5% of daily volume), but larger orders must spread across more days. Also open:
  cross-regime validation on more feature-store months (the standing gate); NQ/ZN cross-asset flow.

## Honest framing
The value proposition is **execution and risk management driven by a working vol forecast** — not a
new directional alpha. That's a smaller claim than "we found alpha," and it's one the data supports
end to end.
