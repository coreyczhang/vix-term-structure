# The VIX term structure trade

Trade the shape of the VIX curve, not its level. The goal is to earn the volatility risk premium while
dropping most of the equity-crash risk that comes with an outright short. All results are out-of-sample
on real data, and every weak version of the idea is reported, not hidden.

## Update, 31 August 2026: rebuilt on 2013-2026

Everything below was Databento, 2018-2026. The curve is now rebuilt from Cboe's free per-contract
settlements. Five extra years, the Aug-2015 spike, per-contract open interest, and no vendor key
(`scripts/pull_free_data.py`, checked by `scripts/curve_build.py`).

Three claims below do not survive it.

1. **The spread does not make more money than the naked short.** Per unit of risk they are the same,
   0.51 +/-0.58 against 0.50 +/-0.57. The paired bootstrap puts the difference at +0.01 with p =
   0.94, so there is no gap to speak of. The 0.73 against 0.48 reported below was a point estimate
   on eight years with no error bar, and the gap sat well inside that error.
   (`scripts/spread_long_window.py`)
2. **What it does buy is crash protection, and that is bigger than reported.** On the S&P's worst 5%
   of days the naked short loses 3.68x what the S&P loses; the spread loses 0.48x. That is an eighth
   of the crash exposure, not the quarter claimed below. On 5 Feb 2018 the front went 15.6 to 33.2 in
   a day, so a one-lot short lost more than the whole notional behind it, which is a wipeout rather
   than a drawdown. The spread lost 20% across that week, and 17% against 84% in March 2020.
3. **The trade did not decay, it has bad years.** The stability section below reads 2024 onward as
   real weakening. On the longer sample the losing years are 2013, 2014, 2015, 2018 and 2024, and
   the first three are the start of the data, long before anyone could have crowded the trade.
   Neither a downward time trend nor a 2024 break is significant on its own, and open interest shows
   no crowding, with the heaviest-positioned quartile not the worst performing. Multi-year flat
   stretches are the normal behaviour of this trade. (`scripts/carry_decay.py`)

Two more. The plain version was the best of the configurations tested: across far leg, hedge ratio
and vol-gating, nothing beat it on risk-adjusted return and every variant landed within noise of the
rest. Shock-beta sizing, which the desk uses, is tested separately in `scripts/shock_hedge.py`. What those choices do set is crash exposure, which runs
from +1.70 downside beta down to about zero, so the decision is how big a crash you can accept
rather than how to earn more. And the curve's slope does not predict the trade that harvests it. The
vol level does, modestly and out of sample, but gating on it improves drawdown rather than return.

## Why selling volatility pays
The volatility risk premium is real and large. Front VIX futures average 20.9, while the volatility
that actually shows up over the next 21 days (ES realized vol) averages 14.7. That is a **6.2 point
premium, positive on 91% of days**, and it is widest when volatility is already high
(`scripts/vrp_measure.py`). Put simply, the market overpays for volatility insurance, so selling it
earns a steady premium. The whole question is how to collect it without the crash.

## The idea
It started as a poker engine, where the edge is judging *how wide the range of outcomes is* and then
sizing to it. That carried into markets as an **intraday volatility forecaster** built from order flow
(calm vs busy, AUC 0.83 to 0.90; see the main README and `FINDINGS.md`). The VIX term structure is the
same question at the big-picture scale: the market's own forecast of volatility across different
horizons, and its shape is tradable. The forecaster is the foundation and the link; the term structure
is where it becomes a trade.
An outright short of the front VIX future collects that premium, but it takes the full equity crash. It
blows up in a spike (2018, 2020) and piles onto a long-equity book. So instead of shorting the front on
its own, trade the curve: **short the front month and hold the next month against it (a calendar
spread).** In contango the front falls toward spot faster than the next, so the spread still earns that
difference. And when volatility spikes, both legs jump together and mostly cancel, so most of the crash
drops out.

## The result (futures, 2018 to 2026)
`scripts/vx_term_structure.py`

| trade | Sharpe | max drawdown | ES-beta (crash exposure) |
|-------|--------|--------------|--------------------------|
| outright short front | 0.48 | −89% | +3.23 |
| **calendar spread (short front, long next)** | **0.73** | **−43%** | **+0.88** |
| spread, contango only | 0.47 | −29% | +0.64 |

The calendar spread earns *more* carry than the outright short at **about a quarter of the crash beta**
and **half the drawdown**. That is the real win: the same premium, with most of the crash gone.

> Superseded in part. On 2013 to 2026 the Sharpe gap here (0.73 against 0.48) does not survive: the
> two are 0.51 and 0.50 and are not statistically distinguishable. The crash reduction does survive
> and is larger than a quarter. See the update at the top of this file.

![Calendar spread against a naked short front, 2013 to 2026](spread_equity.svg)

Left panel is growth of a unit of capital on a log scale, so equal slopes mean equal compound
rates. The naked short goes non-positive on 5 February 2018, having lost more than its capital in
a day, and the curve stops there because ruin is the finding rather than a drawdown to plot. The
spread lost 15.0% that day and finishes at 2.10x. Right panel is each book against the S&P on its
worst 5% of days, where the slope is the crash exposure.

The two panels are the argument the table cannot make, because the whole point is the shape of the
path rather than its endpoint. Reproduce with `scripts/plot_spread_equity.py`.

## Net of costs
The futures spread trades two legs and rolls every month. Vol-targeted to 12% it is about 0.59 gross
but about **0.43 net**, and the drag is rebalancing two legs every day. The same idea runs in **liquid
ETFs**: short VXX (front) against long VIXM or VXZ (mid). It is cheaper because it is a low-turnover
hold, the fund fees are already in the prices, and only the cost to borrow VXX (about 1 to 2% a year)
really bites. That leaves a **net Sharpe of about 0.73** (`scripts/etp_term_structure.py`). The ETF
version keeps most of the edge that the futures' two-leg costs eat away.

*Honest caveat:* the ETF data only covers 2023 to 2026, an unusually calm, steep-contango stretch. The
+33% to +48% gross yearly returns are the giveaway, so 0.73 net is flattered, and the −53% to −75%
drawdowns even in this calm window show the tail is still there.

## Execution robustness
The backtest trades at the daily close, which you cannot know until the close. Re-running the spread to
execute at the next day's open instead (fully tradeable: the signal is known at the prior close, the
order fills at the open) barely changes it: Sharpe 0.72 vs 0.73, drawdown 44% vs 43%, beta 0.85 vs 0.88.
So the close price is not doing the work. The real execution sensitivity is the monthly roll: charging
1 VIX tick per leg on each roll cuts the Sharpe to about 0.54, and 2 ticks to 0.35. So the net result
hinges on how cheaply the roll trades, not on the close-versus-open timing (`scripts/exec_robustness.py`).

But the roll is cheaper than a two-leg cost implies. The exchange lists native VX calendar-spread
instruments, and every adjacent-month spread traded (48M contracts, 13% of the outright volume) at a
tick five times finer than the outright (about 0.01 vs 0.05). So you roll the spread in one ticket at a
tight price, not two legs each crossing a wide bid-ask. Under a realistic one-tick spread cost the
full-sample net Sharpe is about 0.64, between the 0.55 two-leg figure and the 0.73 gross. The exact
spread bid-ask still needs a small quote pull on roll days, but the tick size already says it is cheap
(`scripts/vx_spread_liquidity.py`).

## Stability across years
The edge is not spread evenly. By year, net of a 1-tick roll cost, the spread was strongly positive
2019 through 2023 (yearly Sharpe roughly +0.8 to +2.0) but negative in 2024, 2025, and 2026 so far. The
full-sample net Sharpe (about 0.55 here) is carried by the earlier years, and the recent stretch has
been flat to negative. It is not a cost artifact: even gross (zero roll cost), 2024 is −0.38, 2025 is
+0.04, and 2026 is −0.48, so the edge genuinely weakened. Likely the Aug-2024 spike plus a lower-carry,
possibly crowded regime. Before pursuing this as a traded sleeve, that decay needs explaining
(`scripts/route_compare.py`, `scripts/vx_spread_liquidity.py`).

> Superseded. This reading came from a window that began in 2018. On 2013 to 2026 the losing years
> are 2013, 2014, 2015, 2018 and 2024, so three of them are the earliest in the sample. A time trend
> and a post-2024 break each die on their own, and open interest shows no crowding. Multi-year flat
> stretches, not decay. Tests in `scripts/carry_decay.py`.

## Does it diversify a long-equity book?
Gross, yes. A 50/50 blend of buy-and-hold ES and the calendar spread beats ES alone (0.63 vs 0.55). Net
of costs the blend is about level with ES (0.54 vs 0.55). So the part that survives costs is the
**crash-hedge** (ES-beta 0.88 vs the outright short's 3.23), not a free Sharpe. (`scripts/vrp_portfolio.py`,
`vx_term_structure.py`.)

## What did not work (tested and dropped)
- **Timing the trade by the slope** does not beat just holding it (0.73 always-on vs 0.56 contango-gated
  vs 0.39 slope-scaled). The gate only trades return for a smaller drawdown.
- **Backwardation is a lagging signal, not a leading one.** It follows a spike, and the front then
  drifts back *down* (−1.6% vs +0.9% the next week). That is good for staying short, not a reason to
  step aside.
- **Cross-asset VIX** adds nothing to the intraday ES vol forecast (level, change, and flow all null).

## The link to the intraday forecaster
Does the intraday vol forecaster help the curve trade? (`scripts/micro_macro_bridge.py`)
- *For direction, no.* Intraday realized vol **lags** the front future (the implied moves first;
  correlation peaks one day back at +0.22 and barely predicts forward at +0.05). There is no leading
  signal for which way the curve moves.
- *As a risk filter, yes.* Stepping aside from an outright short when intraday vol is high lifts Sharpe
  from 0.48 to 0.65 and cuts drawdown from −89% to −62%. On the calendar spread it cuts drawdown from
  −43% to −28%. So the forecaster's calm/busy call tells you **when to be out of short vol**. It times
  risk, it does not predict direction. (The structure still wins: the spread at 0.73 beats the filtered
  outright short at 0.65.)

## Next steps
Two things come out of this:
- **A crash-hedged short-vol trade.** The calendar spread could stand on its own. It earns the
  volatility risk premium (net about 0.43 in futures, about 0.73 in liquid ETFs) at about a quarter of
  the crash beta of an outright short. It is a risk premium, not a high-Sharpe alpha, and the ETF
  numbers sit on a calm 2023 to 2026 window. So the honest pitch is a safer way to be short volatility,
  sized small and tested through a real spike before any capital.
- **A new kind of feature.** The curve's slope and the size of the premium are a read on *how wide the
  range of outcomes is*. That is forward-looking information the firm's price-direction features do not
  carry today. The longer-term value is not just a trade, but a volatility signal to feed the engine.

> Tested since. It is the **level** that is the feature, not the shape. Walk-forward against a HAR
> baseline on forward SPY realized vol, the front VIX price adds 0.05 to 0.08 out-of-sample R2,
> largest and only significant at 21 days. Slope and curvature on top of it add +0.02, +0.01 and
> -0.01, none significant, and the slope's strong in-sample t-stat comes from being correlated -0.54
> with the level. Ship the level. `scripts/curve_feature_wf.py`.

Next steps: get longer ETF history to test outside the calm window, and put the curve level in front
of the production model to see whether it adds over the existing feature set, not just over HAR.

## The options surface (the tail hedge the futures trade lacked)
Pulling VIX options (2024-2025, `scripts/vix_surface.py`) gives what the futures curve does not: the
implied-vol surface. It is economically sensible: vol-of-vol (ATM implied vol of VIX) averages about
72%, the IV term structure slopes down (about 100% under a month to 64% past three), and there is a
steep upside call skew (1.2-1.5x-forward calls at ~149% IV, deep OTM at ~197%, vs ~98% ATM). Crash
protection is richly priced.

Selling that skew does not pay, though. A defined-risk short call spread (~1.2x / ~1.5x forward, monthly,
`scripts/skew_harvest.py`) wins 83% of months collecting the credit, but one spike (April 2025,
settlement 31.7) took the full capped loss and the 12-cycle total is net negative even gross. The cap
bounds the loss but the premium is fair pay for the tail, not free. The useful flip: the skew is fairly
priced, so long VIX calls are a legitimate, capped-cost tail hedge, the floor the calendar spread never
had (they paid off in April 2025). Caveat: one year, one spike drove it, close prices only.

Every script behind these results is mapped to its question in [scripts/README.md](../scripts/README.md).
