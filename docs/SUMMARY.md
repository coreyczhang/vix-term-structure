# Research summary: one page

*What works, what doesn't, what's deployable. Every number is out-of-sample on real data, with error
bars. Details in [FINDINGS.md](../FINDINGS.md), [TERM_STRUCTURE.md](TERM_STRUCTURE.md), and
[VOL_STRATEGIES.md](VOL_STRATEGIES.md); live tools at https://coreyzhang76.github.io/es-position-sizing/.*

## Thesis
Short-horizon **volatility is forecastable** on ES. The clearly deployable use is **execution
timing**. The same volatility question at the macro scale is the **VIX term structure**, where a
calendar spread harvests the volatility risk premium while shedding most of the crash. Direction is
not tradable net of costs, and position sizing is risk control, not alpha.

## What works
1. **The vol forecaster.** Ranks the next few seconds calm-vs-busy at AUC 0.83–0.90 OOS on 14 days of
   real ES. Most of the power is HAR; order flow adds a real but modest short-horizon gain. *The core
   asset.*
2. **Execution timing, the deployable edge.** Trading in the forecast-calm third of windows cuts the
   volatility traded through ~29% (band 23–34%): ~0.8 bps/window less timing risk, and ~29% lower
   market impact **if child orders are sized to volume (POV)**. (FINDINGS §3, §10, §12.)
3. **VIX term structure.** The variance risk premium is real and large (VIX futures ~6 points above
   later realized vol, 91% of days). A front/next calendar spread harvests it at about a quarter of a
   naked short's crash beta (0.73 Sharpe gross, ~0.43 net in futures, ~0.73 net in liquid ETFs). The
   durable win is structural: trade the shape, shed the crash, not a free Sharpe. (TERM_STRUCTURE.md.)
4. **Options tail hedge.** The VIX call skew is steep (~149% IV at 1.2–1.5x forward vs ~98% ATM) and
   fairly priced: selling it nets negative once a spike hits. The useful side is buying it, long VIX
   calls are a capped-cost tail hedge, the crash floor the calendar spread lacked. (TERM_STRUCTURE.md.)

## What doesn't (tested and dropped)
- **Direction:** flow predicts the next move's sign strongly OOS, but the edge is sub-spread, ~zero
  net of the bid-ask. (FINDINGS §9.)
- **Sizing:** vol-targeting does not beat fixed on Sharpe at matched risk; it's drawdown/risk
  control. Conditional de-risking keeps Sharpe and cuts the tail. (FINDINGS §11.)
- **Cross-asset VIX:** adds nothing to short-horizon ES vol forecasting (level, change, flow all
  null). (FINDINGS §6.)
- **Selling the VIX skew:** a monthly short OTM call spread wins most months but one spike takes the
  full capped loss, so it is net negative even gross. The skew is fair pay for the tail. (TERM_STRUCTURE.md.)
- **Timing the curve by its slope; the curvature (butterfly) trade; dispersion; VIX sector rotation:**
  no edge net of cost, or off our lane.

## Deployable now vs needs more
- **Now:** the forecaster + a POV-sized calm-window execution scheduler on ES, on the CME feed we have.
- **Needs more:** booked bps from real desk execution logs; cross-regime validation on more
  feature-store months (the standing gate); longer ETF and VIX-options history to test the curve trade
  and the tail hedge outside one calm window; NQ/ZN cross-asset flow.

## Honest framing
The value is **execution and risk management driven by a working vol forecast**, plus a **crash-hedged
way to harvest the volatility premium**, not a new directional alpha. A smaller claim than "we found
alpha," and one the data supports end to end.
