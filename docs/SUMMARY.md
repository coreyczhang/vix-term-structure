# Research summary

*What works, what doesn't, what's deployable. Every number is out-of-sample on real data. Details in [FINDINGS.md](../FINDINGS.md), [TERM_STRUCTURE.md](TERM_STRUCTURE.md), and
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
3. **VIX term structure.** The variance risk premium is real and large: VIX futures run ~6 points
   above the vol that actually shows up, on 91% of days. A front/next calendar spread harvests it
   while carrying only **an eighth of a naked short's crash risk** (on the S&P's worst 5% of days it
   loses 0.48x what the S&P loses, against 3.68x for the naked short, 2013–2026). It does not earn
   more per unit of risk than that naked short: 0.51 ±0.58 vs 0.50 ±0.57, paired bootstrap p = 0.94.
   Trade the shape, shed the crash, not a free Sharpe. Rebuilt on free Cboe data, reproduces from a
   clean clone. (TERM_STRUCTURE.md.)
4. **The VIX level as a vol-forecast feature.** Walk-forward against a HAR baseline (trailing
   realized vol at 5, 21, 63 days) on forward SPY realized vol, the front VIX price adds 0.05 to
   0.08 out-of-sample R2. Largest and only significant at the 21-day horizon, which is what a
   30-day forward measure should do. Low turnover, so no cost hurdle. (`scripts/curve_feature_wf.py`.)
5. **Options tail hedge.** The VIX call skew is steep (~149% IV at 1.2–1.5x forward vs ~98% ATM) and
   fairly priced: selling it nets negative once a spike hits. The useful side is buying it, long VIX
   calls are a capped-cost tail hedge, the crash floor the calendar spread lacked. (TERM_STRUCTURE.md.)

## What doesn't work (tested and dropped)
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
- **A better version of the calendar spread:** across the configurations tested (far leg, hedge
  ratio, vol-gating) the plain version was the best on risk-adjusted return, with everything landing
  within noise of everything else. The choices only set how much crash risk you carry, from +1.70
  downside beta to about zero. Shock-beta sizing is tested separately in `scripts/shock_hedge.py`.
  (TERM_STRUCTURE.md.)
- **The "carry decay":** reported earlier as the edge weakening after 2023. It is an artefact of a
  sample that started in 2018. On the longer history 2013, 2014 and 2015 lost money too, and those
  are the first years in the data, long before the trade could have been crowded. Neither a time
  trend nor a 2024 break is significant on its own, and open interest shows no crowding.
- **The curve's shape as a feature:** slope and curvature add +0.02, +0.01 and -0.01 OOS R2 on top
  of HAR plus the VIX level, at 5, 10 and 21 days, none of them significant. Slope looks strong in
  sample (t -4.7) but it is correlated -0.54 with the level and is largely reading the level back.
  Ship the level, not the shape. (`scripts/curve_feature_wf.py`.)
- **ES flow leading the VIX intraday:** the ES book does not predict the front VIX future over the
  next 1 to 5 minutes, in direction or size. An earlier +0.13 was inflated by aligning 46M
  order-book rows onto ~3,300 independent VIX minutes and benchmarking against zero. Against the
  VIX's own recent vol the book adds nothing. (`scripts/es_vix_activity.py`.)

## Deployable now vs needs more
- **Now:** the forecaster + a POV-sized calm-window execution scheduler on ES, on the CME feed we have.
- **Needs more:** booked bps from real desk execution logs; cross-regime validation on more
  feature-store months (the standing gate); longer VIX-options history to test the tail hedge outside
  one calm window; NQ/ZN cross-asset flow. The curve trade itself now runs on 2013–2026 free Cboe
  data, so that caveat is closed.
