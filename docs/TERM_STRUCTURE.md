# The VIX term structure trade

Trade the shape of the VIX curve, not its level: harvest the volatility risk premium while shedding
most of the equity-crash risk that sinks a naked short-vol trade. All results are out-of-sample on
real data (Databento), and every weak version of the idea is reported, not hidden.

## Why selling volatility pays
The variance risk premium is real and large: front VIX futures average 20.9 versus subsequent 21-day
ES realized volatility of 14.7 — a **+6.2 volatility-point premium, positive on 91% of days**, and
widest when volatility is already high (`scripts/vrp_measure.py`). In plain terms, the market overpays
for volatility insurance, so selling it earns a steady premium. The whole question is how to collect it
without the crash.

## The idea
Selling volatility outright — a naked short of the front VIX future — collects that premium but carries
the full equity crash: it blows up in a spike (2018, 2020) and piles onto a long-equity book. So
instead of shorting the front alone, trade the curve: **short the front month and hold the next month
against it (a calendar spread).** In contango the front rolls down toward spot faster than the next, so
the spread still earns that roll-down carry; and when volatility spikes, both legs jump together and
largely cancel, so most of the crash nets out.

## The result (futures, roll-aware, 2018–2026)
`scripts/vx_term_structure.py`

| trade | Sharpe | max drawdown | ES-beta (crash exposure) |
|-------|--------|--------------|--------------------------|
| outright short front (naked short-vol) | 0.48 | −89% | +3.23 |
| **calendar spread (short front / long next)** | **0.73** | **−43%** | **+0.88** |
| spread, contango-only | 0.47 | −29% | +0.64 |

The calendar spread earns *more* carry than the naked short at **about a quarter of the crash beta**
and **half the drawdown**. That is the durable, structural win: the same premium, with most of the
crash gone.

## Net of costs
The futures spread trades two legs and rolls monthly; vol-targeted to 12% it is ~0.59 gross but
**~0.43 net**, with the two-leg daily rebalancing as the drag. Run the same idea in **liquid ETFs** —
short VXX (front) against long VIXM or VXZ (mid) — and it is cheaper: it is a low-turnover hold, the
expense ratios are already in the prices, and only the short-VXX borrow (~1–2%/yr) really bites,
leaving a **net Sharpe ~0.73** (`scripts/etp_term_structure.py`). The liquid wrapper keeps most of the
edge that two-leg futures costs eat away.

*Honest caveat:* the ETF window is 2023–2026, an unusually calm, steep-contango stretch — the +33–48%
gross annual returns are the tell — so ~0.73 net is flattered, and the −53% to −75% drawdowns *even in
this benign window* show the tail is still there.

## Does it diversify a long-equity book?
Gross, yes — a 50/50 blend of buy-and-hold ES and the calendar spread beats ES alone (0.63 vs 0.55).
Net of costs the blend is about level with ES (0.54 vs 0.55). So the benefit that survives costs is the
**structural crash-hedge** (ES-beta 0.88 versus the naked short's 3.23), not a free Sharpe.
(`scripts/vrp_portfolio.py`, `vx_term_structure.py`.)

## What did not work (tested and dropped)
- **Timing the trade by the slope** does not beat holding it always-on (0.73 always-on vs 0.56
  contango-gated vs 0.39 slope-scaled). The gate only trades return for a smaller drawdown.
- **Backwardation is a lagging signal, not a leading one:** it follows a spike, and the front then
  mean-reverts *down* (−1.6% vs +0.9% the next week) — good for staying short, not a reason to step
  aside.
- **Cross-asset VIX** adds nothing to the intraday ES vol forecast (level, change, and flow all null).

## The micro → macro bridge
Does the intraday vol forecaster help the curve trade? `scripts/micro_macro_bridge.py`:
- *For direction, no* — intraday realized vol **lags** the front future (the implied moves first;
  correlation peaks one day back at +0.22 and barely predicts forward at +0.05). There is no leading
  directional signal.
- *As a risk filter, yes* — stepping aside from a naked short when intraday vol is elevated lifts
  Sharpe 0.48 → 0.65 and cuts drawdown −89% → −62%; on the calendar spread it cuts drawdown −43% →
  −28%. So the forecaster's calm/busy call is a **regime filter for when to be out of short vol** —
  risk timing, not prediction. (The structure still wins: the spread at 0.73 beats the filtered naked
  short at 0.65.)

## How this came together
It started as a poker engine, where the edge is judging *how wide the range of outcomes is* and then
sizing to it. That carried into markets as an **intraday volatility forecaster** built from order flow
(calm vs busy, AUC 0.83–0.90; see the main README and `FINDINGS.md`). The VIX term structure is the
same question at the macro scale — the market's own forecast of volatility across horizons — and its
shape is tradable. The forecaster is the foundation and the bridge; the term structure is where it
becomes a trade.

## Where this leads
Two concrete things come out of this:
- **A crash-hedged volatility sleeve.** The calendar spread is a candidate standalone strategy: it
  harvests the variance risk premium (net ~0.43 in futures, ~0.73 in liquid ETFs) at about a quarter of
  the crash beta of a naked short. It is a risk premium, not a high-Sharpe alpha, and the ETF numbers
  sit on a calm 2023–2026 window — so the honest pitch is a structurally safer way to be short
  volatility, sized modestly and tested through a real spike before any capital.
- **A new kind of feature.** The curve's slope and the size of the premium are a read on *how wide the
  range of outcomes is* — forward-looking information the firm's price-direction feature set does not
  currently carry. That is the longer-term value: not just a trade, but a volatility signal to feed the
  engine.

Next steps: longer ETF history to test outside the calm window, and wiring the slope and premium in as
a feature alongside the intraday forecaster.

## Reproduce
```
uv run python scripts/vrp_measure.py          # the premium
uv run python scripts/vx_term_structure.py    # the calendar spread + diversification
uv run python scripts/etp_term_structure.py   # the liquid ETF version, net of costs
uv run python scripts/vx_slope_signal.py       # the slope as a signal (negative)
uv run python scripts/micro_macro_bridge.py    # the micro->macro risk-filter bridge
```
Data pulls (need a Databento key): `pull_vix_term.py` (VX curve), `pull_etp.py` (VXX/VIXM/VXZ).
