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

**Tradable carry, roll-aware (`scripts/vrp_carry.py`).** With the full VX curve pulled
(`scripts/pull_vix_term.py`), we short the *actual* front contract and roll it 3 days before
expiry, so the roll-down is captured — unlike the continuous-front proxy. Fully-collateralized short
of one front contract, 2018–2026:

| book | Sharpe | ann vol | max drawdown | growth of $1 | in market |
|------|--------|---------|--------------|--------------|-----------|
| always short | +0.47 | 76% | −89% | 1.7× | 98% |
| **forecast-calm filter** | **+0.58** | 61% | −83% | **4.6×** | 75% |

The raw carry Sharpe (~0.47) matches the literature's ~0.5. The result that matters: **the project's
forecast-calm regime filter — harvest only when the vol forecast says calm — lifts Sharpe to 0.58
and nearly triples compounded wealth (1.7× → 4.6× at identical sizing)** by stepping aside in
high-vol regimes. That is the forecaster earning its keep on a real strategy.

**Honesty notes.** (a) The −80s% drawdowns are at the absurd sizing of a fully-collateralized
*single* front contract (~76% annualized vol). A real book runs this vol-targeted to ~10–15% vol,
which scales the drawdown down proportionally — exactly the dynamic-vol-targeting overlay — but the
tail is still deep and needs tail hedges on top. (b) Transaction costs and roll slippage are not
modelled, and a clean term-structure (contango) filter is still open — a naive front<next filter
did *not* help here (Sharpe 0.47 → 0.35) and needs a proper constant-maturity signal. (c) 2018–2026
only (~7.7 years), dominated by a handful of vol events.

## Recommendation

1. Pursue **VRP harvesting** as the deployable strategy; it is the natural home for the forecaster
   (regime filter) and vol targeting (sizing overlay). The roll-aware backtest above already shows
   the forecast-calm filter lifting Sharpe 0.47 → 0.58 and nearly tripling compounded wealth.
2. **Harden the backtest:** add transaction costs and roll slippage, size it with the
   dynamic-vol-targeting overlay to a ~10–15% vol book (and add explicit tail hedges), and build a
   proper constant-maturity term-structure/contango filter (the naive one did not help). This turns
   the ~0.58 gross Sharpe into a net, investable figure.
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
