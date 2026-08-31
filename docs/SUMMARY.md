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
   later realized vol, 91% of days). A front/next calendar spread harvests it at **13% of a naked
   short's crash beta** (downside beta +0.48 vs +3.68 on 2013–2026). It does **not** earn a better
   Sharpe than that naked short: the two are 0.51 ±0.58 and 0.50 ±0.57, and a paired bootstrap on
   the difference gives +0.01, p = 0.94. The durable win is structural: trade the shape, shed the
   crash, not a free Sharpe. Rebuilt on free Cboe data, so it reproduces from a clean clone.
   (TERM_STRUCTURE.md.)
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
- **A better version of the calendar spread:** the design space (which legs, hedge ratio, when to
  run) contains no Sharpe improvement that survives a paired test. What it does determine is crash
  exposure, from +1.70 downside beta to about zero. (TERM_STRUCTURE.md.)
- **The "carry decay" itself:** reported earlier as the edge weakening after 2023, it is an artefact
  of a sample beginning in 2018. On 2013–2026 three of the losing years are the earliest in the
  sample, a time trend and a 2024 break are individually insignificant, and per-contract open
  interest shows no crowding.
- **ES order flow leading the VIX intraday:** null in direction and in magnitude. Once the VIX's own
  recent volatility is in the model the order book adds nothing. (`scripts/es_vix_activity.py`.)

## Deployable now vs needs more
- **Now:** the forecaster + a POV-sized calm-window execution scheduler on ES, on the CME feed we have.
- **Needs more:** booked bps from real desk execution logs; cross-regime validation on more
  feature-store months (the standing gate); longer VIX-options history to test the tail hedge outside
  one calm window; NQ/ZN cross-asset flow. The curve trade itself now runs on 2013–2026 free Cboe
  data, so that caveat is closed.

## Honest framing
The value is **execution and risk management driven by a working vol forecast**, plus a **crash-hedged
way to harvest the volatility premium**, not a new directional alpha. A smaller claim than "we found
alpha," and one the data supports end to end.
