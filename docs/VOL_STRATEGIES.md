# Core volatility strategies: what they are, and which one we can actually run

**Bottom line.** Most "volatility alpha" is really *risk-premium harvesting* — you get paid to hold
risk other people are shedding (crash insurance, correlation, beta), not handed free alpha. Of the
four strategies below, only one is both a real edge and runnable with our data and setup:
**variance-risk-premium (VRP) harvesting**. And its whole problem — surviving the tail — is exactly
what this project's two assets fix: the **vol forecaster** (regime filter to step aside before
spikes) and **dynamic vol targeting** (sizing overlay). Dispersion needs a single-stock options
desk we don't have. VIX-triggered sector rotation is an allocation-side, ETF strategy off our lane.
Dynamic vol targeting is a risk overlay, not a standalone alpha.

## The four strategies

### 1. VRP harvesting (short volatility) — the one to pursue
- **Mechanism.** Implied vol trades above subsequently-realized vol on average; option/vol sellers
  collect the gap. Instruments: short VIX futures, short straddles/strangles, variance swaps,
  put-writing.
- **Source of return.** A *risk premium*, not alpha — you are the insurer. Steady positive carry,
  negative skew, rare large losses.
- **Evidence.** Gross Sharpe ~0.6 in equities, ~1.0 for a global composite, but catastrophic tails
  (Feb-2018 "Volmageddon" wiped out short-vol ETPs; Mar-2020). Sizing dominates outcomes, and a
  regime filter has been shown to lift Sharpe ~0.52 → 0.81 and cut max drawdown ~28% → 16%.
- **Fit for us.** Best fit. We already have VIX futures (CFE / XCBF.PITCH) and ES, so a systematic
  short-vol book runs on futures — no single-stock options desk needed. Our forecaster is the
  regime filter; vol targeting is the sizing overlay. See our own measurement below.

### 2. Dispersion trading — skip (wrong infrastructure)
- **Mechanism.** Index implied vol is rich vs the basket of single-stock implied vols (institutions
  buy index protection), so implied correlation > realized correlation. Sell index vol, buy
  single-stock vol; profit when stocks decorrelate.
- **Source.** The *correlation risk premium* — short correlation, lose when correlation spikes to 1
  in a crash.
- **Evidence.** Persistent gap — S&P implied correlation ~39.5% vs realized ~32.5%, usually 10-20
  points rich in calm markets; loses hard in stress. Increasingly crowded / capacity-constrained.
- **Fit for us.** No. Requires a single-stock options book (dozens of legs), heavy options
  execution and vega/gamma management. Out of scope for a tactical S&P-futures shop.

### 3. VIX-triggered sector rotation — off our lane, modest
- **Mechanism.** Use VIX level/regime to rotate between defensive (utilities, staples, low-vol) and
  cyclical/high-beta (tech) sectors: high VIX → defensive, mean-reverting VIX → risk-on.
- **Source.** Mostly beta-timing plus the low-vol anomaly — part genuine (vol regimes are
  persistent), part just risk-off beta. Prone to overfit backtests.
- **Evidence.** Regime-aware sector studies report higher Sharpe (e.g., 1.17 vs 0.66), but these are
  hindsight-heavy, and VIX is a *coincident/lagging* trigger (it spikes after the move).
- **Fit for us.** Adjacent. It is an ETF / allocation-side strategy, not futures feature research.
  Our forecaster could improve the *timing* (forecast the regime instead of reacting to VIX), but
  the payoff is small and off our remit.

### 4. Dynamic volatility targeting — done; it's the overlay, not an alpha
- **Mechanism.** Scale exposure inverse to forecast vol. Fully covered in
  [FINDINGS section 11](../FINDINGS.md) and the [sizing tool](../web/sizing.html).
- **Source.** *Risk control*, not alpha. It lifts Sharpe only when high vol predicts low returns
  (leverage effect); on post-2010 equity futures the relationship is positive, so it is
  drawdown/tail control, not extra return. Conditional targeting sustains it Sharpe-neutrally.
- **Fit for us.** Built. Its real role is the risk layer that makes a VRP book survivable.

## What we measured on our own data (`scripts/vrp_measure.py`)

Front-month VIX future (VX.n.0) daily 2018-11 to 2026-08, vs subsequent 21-day realized vol of ES.

**The lens (Natenburg's framework).** A vol trader's edge is a better estimate of future *realized*
vol than the market's *implied*; the premium we measure is exactly that gap. In greeks terms,
harvesting it is being **short gamma, long theta** — you collect a little almost every day (positive
91% of days, below) and pay when gamma bites in a spike (the −16 vol-point day). That is why short
vol looks easy and rarely is; the honest question is never the win rate, it is the tail. The
theoretical identity is that a delta-hedged short option earns ≈ Σ(implied² − realized²) — the same
quantity we proxy with VX vs subsequent ES realized vol. One boundary the framework makes explicit:
the VRP is a ~30-day-horizon object while our forecaster is a seconds model, so monetizing the
forecaster *through options* would need a horizon-matched forecast, not this one.

**The premium is real and large.**

| | value |
|---|---|
| mean VX front | 20.9 vol pts |
| mean subsequent 21-day ES realized vol | 14.7 vol pts |
| **mean premium (VX minus realized)** | **+6.2 vol pts** |
| premium positive | **91% of days** |

And it is bigger exactly when fear is high: mean premium +4.4 in the low-VX third, +6.5 mid, **+7.7
in the high-VX third**. That is the insurance premium — people overpay most for protection when
volatility is already elevated.

**The tail is the whole risk.** A short-vol position loses violently on spike days:

| day | VX move | one-day loss (short, per contract) |
|-----|---------|-------------------------------------|
| 2020-03-18 | 62.7 → 79.0 | -16.3 vol pts |
| 2020-03-12 | 50.7 → 60.0 | -9.3 vol pts |
| 2024-08-04 | 22.5 → 30.8 | -8.3 vol pts |

**Tradable carry, roll-aware and net of costs (`scripts/vrp_net.py`).** With the full VX curve
pulled (`scripts/pull_vix_term.py`), we short the *actual* front contract and roll it 3 days before
expiry (roll-down captured, unlike the continuous-front proxy), key on the liquid contract per
expiry, then add costs and the dynamic-vol-targeting overlay. 2018–2026:

| book | Sharpe | ann vol | max drawdown | growth of $1 |
|------|--------|---------|--------------|--------------|
| gross always-short | +0.44 | 76% | −89% | 1.3× |
| gross + forecast-calm filter | +0.54 | 61% | −84% | 3.7× |
| **vol-targeted to 12% (investable)** | **+0.31** | **13%** | **−27%** | 1.4× |
| vol-target + forecast-calm | +0.30 | 12% | −28% | 1.3× |

Read this honestly, because the sizing changes the story:
- Gross carry Sharpe ~0.44 matches the literature's ~0.5.
- At *full, non-investable* notional (~76% vol), the forecast-calm regime filter lifts Sharpe to
  0.54 and nearly triples compounded wealth — the forecaster adding value.
- But at *investable* sizing — vol-targeted to a ~12% book, −27% drawdown — the **net Sharpe is
  ~0.31**, and the regime filter no longer adds (0.30): vol-targeting already does the de-risking, so
  the forecaster and the overlay are *substitutes, not additive*. Costs are negligible; the Sharpe
  give-up is the vol-timing drag plus daily-rebalance cost.
- A naive contango filter *hurt* (0.18) and a post-spike stop *hurt* (0.23) — reported as-is.

**So the deployable figure is a real but modest ~0.31 net Sharpe with ~−27% drawdowns** — a
harvestable risk premium, not a high-Sharpe alpha. The tail is still deep even at 12% vol; a genuine
tail hedge is long VIX calls, which need options prices we do not have and would cost some carry.
2018–2026 (~7.7 years) is dominated by a handful of vol events, so treat the level as indicative.

**Portfolio test (`scripts/vrp_portfolio.py`) — it does not diversify the directional books.** We
hoped blending the carry with the equity books would raise the portfolio Sharpe. It does the
opposite. Vol-targeted to a common 12% (2018–2026), the carry is both lower-Sharpe (0.36 vs buy&hold
0.56, trend 0.61) and **highly correlated with long equity — +0.74 buy&hold, +0.63 trend, and still
+0.6 / +0.46 in the worst-decile equity days.** Short-vol and long-equity share the same crash, so
equal-risk blends *reduce* Sharpe below the best single book (carry+trend 0.53 < 0.61; carry+buy&hold
0.49 < 0.56). The genuine diversifier for short-vol is long-convexity — a real trend/managed-futures
book or long options — which we do not have here. Honest conclusion: harvest the VRP as a standalone
modest sleeve with its own tail hedge, not as a smoother for a long-equity book.

**The term-structure trade fixes this (`scripts/vx_term_structure.py`) — and is the direction we are
building toward.** Instead of shorting the illiquid front outright, trade the front/next **calendar
spread** (short front, long next). It harvests the roll-down while carrying far less outright
vol-level exposure. Roll-aware, 2018–2026 (curve in contango 83% of days):

| trade | Sharpe | max drawdown | ES-beta (crash exposure) |
|-------|--------|--------------|--------------------------|
| outright short front (naked short-vol) | 0.48 | −89% | +3.23 |
| calendar spread (short front, long next) | **0.73** | **−43%** | **+0.88** |
| spread, contango-only | 0.47 | −29% | +0.64 |

The calendar spread keeps *more* carry (Sharpe 0.73 vs 0.48) at roughly a quarter of the crash beta
(0.88 vs 3.23) and half the drawdown — exactly the two failures of the naked short (the −89% tail and
sharing the equity crash).

**Net of costs it's more modest — and the durable win is structural, not the Sharpe.** Vol-targeted
to 12%, the spread is 0.59 Sharpe gross but **~0.43 net** of two-leg trading costs (a 30% rebalance
band only recovers it to 0.43; the binding constraint is trading cost). Gross, adding it to a
long-equity book diversifies (50/50 blend 0.63 vs 0.55 for ES alone); **net, the blend (0.54) is
level with ES alone (0.55)** — the diversification benefit is eaten by costs. So the result that
survives costs is the *structure*: the calendar spread carries about a quarter of the naked short's
crash beta (0.88 vs 3.23) and half its drawdown. That is the real, durable edge — trade the shape,
shed the crash — not a free Sharpe boost.

**ETF version (`scripts/etp_term_structure.py`, VXX vs VIXM/VXZ, 2023–2026).** Same idea in liquid
ETFs: short VXX (front ~1–2 month) / long a mid-term ETF (VIXM or VXZ, ~4–7 month). It keeps the carry
(Sharpe ~0.74) while cutting crash beta from 2.9 (naked short VXX) toward ~1.3 and drawdown from −75%
to −42% — the same shape as the futures spread, in one-instrument legs (tighter spreads, no roll to
manage). But the hedge is *coarser*: front vs 4–7-month legs leave more residual crash beta than the
futures front/next spread's 0.88, and the 3.3-year window (post-2023) was an unusually calm,
contango-heavy stretch that flatters short-vol. Also note VXX/VIXM/VXZ reverse-split, so raw prices
must be split-adjusted (split-day returns zeroed).

Net of costs, though, the ETF wrapper is *much* more efficient than the futures spread. Expense
ratios (~0.85%/yr) are already in the ETF prices; the only extra friction is the short-VXX borrow
(~1–2%/yr, occasionally more) plus light rebalancing, and because it's a low-turnover static hold
that friction barely dents it: net Sharpe ~0.73 (from 0.74 gross) even at a 4%/yr drag. That recovers
the edge the futures calendar spread lost to two-leg daily rebalancing (~0.43 net) — the liquid
wrapper is the cost-efficient way to run it. **But** the +33–48%/yr gross returns are the tell: 2023–
2026 was an exceptionally calm, steep-contango stretch that flatters short vol, so the ~0.73 net is
inflated, and the −53% to −75% drawdowns *even in this benign window* flag the tail. A 2020- or
2022-type period would cut it hard.

**The slope as a signal — tested, it does not improve the trade (`scripts/vx_slope_signal.py`).**
Timing the calendar spread by the slope does not beat holding it always-on (Sharpe 0.73 always-on vs
0.56 contango-gated vs 0.39 slope-scaled); the contango gate only trades return for a smaller drawdown
(−28% vs −43%). And backwardation turns out to be a *lagging* indicator, not a leading one: it follows
a vol spike, and the front then mean-reverts *down* over the next week (−1.6% vs +0.9% in contango) —
good for a short, not a reason to step aside. So the durable version is the always-on calendar spread;
the slope is not a useful overlay.

**Micro → macro bridge (`scripts/micro_macro_bridge.py`).** Does intraday realized vol — what the
forecaster predicts — lead the VIX curve? Directionally, no: intraday RV *lags* the front future (the
implied moves first; correlation peaks at k=−1, +0.22, and barely predicts forward, +0.05). But it is
a useful *risk filter*. Stepping aside from a naked short when intraday RV is elevated lifts Sharpe
0.48 → 0.65 and cuts drawdown −89% → −62%; on the calendar spread it cuts drawdown −43% → −28% at a
small Sharpe cost. So the intraday forecaster's calm/busy call connects to the term-structure trade as
a regime filter for when to be *out* of short vol — the micro→macro link is risk timing, not
directional prediction. (Structure still beats filtering: the always-on calendar spread at 0.73 tops
the filtered naked short at 0.65.)

Remaining next steps: net the ETF costs, and get longer ETF history to test outside the calm 2023–2026
window.

## Recommendation

1. **VRP harvesting is real but modest at investable sizing (~0.31 net Sharpe, −27% DD).** Pitch it
   honestly as a harvestable risk premium, not a high-Sharpe alpha. The forecaster helps the raw
   (un-sized) book but not once you vol-target — so its value here is as *one* way to de-risk, not a
   stacking edge.
2. **Make it robust before sizing capital to it.** The realistic lever is an options tail hedge
   (long VIX calls) for the crash — which needs options prices we do not have. Rebalance bands were
   tested (20% / 40% no-trade band) and did *not* help: the vol-target Sharpe give-up is the
   vol-timing drag, not transaction cost, so cheaper trading does not recover it. And per the
   portfolio test above, the carry does *not* diversify the equity books (it shares their crash), so
   pairing it with a genuine long-convexity book (managed futures / long options) — which we do not
   currently have — is what a diversified vol sleeve would need.
3. Drop dispersion (infra) and deprioritize VIX sector rotation (off-lane, modest, coincident
   signal).

## References
- Moreira & Muir (2017), *Volatility-Managed Portfolios*, Journal of Finance 72(4).
- Harvey, Hoyle, Korgaonkar, Rattray, Sargaison, van Hemert (2018), *The Impact of Volatility
  Targeting*, Journal of Portfolio Management 45(1).
- Cederburg, O'Doherty, Wang, Yan (2020), *On the Performance of Volatility-Managed Portfolios*,
  Journal of Financial Economics.
- Variance risk premium / short-vol tail risk: alphaarchitect.com, thehedgefundjournal.com.
- Dispersion / correlation risk premium: quantpedia.com; capacity: bayes-group.com.

*Research note, not investment advice. Numbers are our own measurements on ES / VX futures; costs,
options prices, and roll are not fully modelled (see the honest limit above).*
