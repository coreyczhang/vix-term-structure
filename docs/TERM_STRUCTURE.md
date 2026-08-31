# The VIX term structure trade

Trade the shape of the VIX curve, not its level. The goal is to earn the volatility risk premium while
dropping most of the equity-crash risk that comes with an outright short. All results are out-of-sample
on real data, and every weak version of the idea is reported, not hidden.

## Update, 31 August 2026: rebuilt on thirteen years, three corrections

The results below this section were measured on Databento, 2018 to 2026. I have since rebuilt the
whole curve from Cboe's free public archive of per-contract settlements, which reaches back to 2013
and carries open interest the vendor pull did not. That is five extra years, the Aug-2015 spike, and
a dataset anyone can reproduce without a key (`scripts/pull_free_data.py`, validated in
`scripts/curve_build.py`). Three claims below do not survive it. The short version is in
[ONE_PAGER.md](ONE_PAGER.md); the corrections are:

**The spread does not beat a naked short on Sharpe.** On 2013 to 2026 the calendar spread is
0.51 +/-0.58 and the naked short is 0.50 +/-0.57. A paired block bootstrap on the difference gives
+0.01, 95% interval -0.26 to +0.28, p = 0.94. The 0.73 against 0.48 reported below was a point
estimate on an eight-year window with no error bar, and the gap sat well inside it. Every Sharpe in
this project now ships with a standard error for that reason (`scripts/spread_long_window.py`).

**The crash result is real, and bigger than reported.** Downside beta, measured on the S&P's worst
5% of days, is +0.48 for the spread against +3.68 for the naked short, so the spread holds 13% of the
crash exposure. And the naked short's true worst case is worse than the -89% below: on 5 February
2018 the front VIX future rose 113% in one day, so an unlevered one-lot short lost more than its
entire notional. Not a drawdown, insolvency. The spread lost 20% across the same window, and 17%
against 84% in March 2020. This is the finding that survives.

**The carry decay was a window artefact.** The section on stability below reports the trade as
strong 2019-2023 and negative from 2024, and calls that a genuine weakening that needed explaining.
On the longer sample the losing years are 2013, 2014, 2015, 2018 and 2024, so the bad years include
the three earliest in the data, before the trade could have been crowded. A time trend and a
post-2024 break are each indistinguishable from zero on their own, and per-contract open interest
shows no crowding at all. The trade has multi-year flat stretches and 2024 to 2026 is one of them
(`scripts/carry_decay.py`).

Two further results from the rebuild. The design space (legs, hedge ratio, timing) turns out not to
contain a better Sharpe anywhere: every variant is within noise of every other, but crash exposure
is dialable from +1.70 downside beta to roughly zero, so the design question is how much crash to
hold rather than how much to earn (`scripts/sleeve_design.py`). And the curve's *slope* does not
predict the trade that harvests it, while the vol *level* does, modestly and out of sample, though
gating on it improves the drawdown rather than the return.

## Why selling volatility pays
The volatility risk premium is real and large. Front VIX futures average 20.9, while the volatility
that actually shows up over the next 21 days (ES realized vol) averages 14.7. That is a **6.2 point
premium, positive on 91% of days**, and it is widest when volatility is already high
(`scripts/vrp_measure.py`). Put simply, the market overpays for volatility insurance, so selling it
earns a steady premium. The whole question is how to collect it without the crash.

## The idea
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

> Superseded. The decay reading was an artefact of a window that began in 2018. On 2013 to 2026 the
> losing years are 2013, 2014, 2015, 2018 and 2024, so three of them are the earliest in the sample.
> A time trend and a post-2024 break are each indistinguishable from zero, and open interest shows no
> crowding. This is a trade with multi-year flat stretches, not a decaying one. `scripts/carry_decay.py`
> runs the tests, and this is the question the update at the top of this file was written to close.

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

## How this came together
It started as a poker engine, where the edge is judging *how wide the range of outcomes is* and then
sizing to it. That carried into markets as an **intraday volatility forecaster** built from order flow
(calm vs busy, AUC 0.83 to 0.90; see the main README and `FINDINGS.md`). The VIX term structure is the
same question at the big-picture scale: the market's own forecast of volatility across different
horizons, and its shape is tradable. The forecaster is the foundation and the link; the term structure
is where it becomes a trade.

## Where this leads
Two things come out of this:
- **A crash-hedged short-vol trade.** The calendar spread could stand on its own. It earns the
  volatility risk premium (net about 0.43 in futures, about 0.73 in liquid ETFs) at about a quarter of
  the crash beta of an outright short. It is a risk premium, not a high-Sharpe alpha, and the ETF
  numbers sit on a calm 2023 to 2026 window. So the honest pitch is a safer way to be short volatility,
  sized small and tested through a real spike before any capital.
- **A new kind of feature.** The curve's slope and the size of the premium are a read on *how wide the
  range of outcomes is*. That is forward-looking information the firm's price-direction features do not
  carry today. The longer-term value is not just a trade, but a volatility signal to feed the engine.

Next steps: get longer ETF history to test outside the calm window, and wire the slope and premium in
as a feature next to the intraday forecaster.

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

## Reproduce
```
uv run python scripts/vrp_measure.py          # the premium
uv run python scripts/vx_term_structure.py    # the calendar spread and diversification
uv run python scripts/etp_term_structure.py   # the liquid ETF version, net of costs
uv run python scripts/vx_slope_signal.py      # the slope as a signal (it does not help)
uv run python scripts/micro_macro_bridge.py   # the forecaster as a risk filter
uv run python scripts/vix_surface.py          # the options implied-vol surface
uv run python scripts/skew_harvest.py         # selling the skew (net negative; a fair tail hedge)
```
Data pull for the surface (needs a Databento key): `pull_vix_options.py` (VIX options).
Data pulls (need a Databento key): `pull_vix_term.py` (VX curve), `pull_etp.py` (VXX/VIXM/VXZ).
