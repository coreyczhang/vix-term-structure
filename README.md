# Forecasting and trading volatility, from the order book to the term structure

One question at three scales: how wide is the range of outcomes in the S&P 500, and what is it worth.
It carries over from a poker engine (judge the range, then size to it), becomes an intraday forecaster
that reads the order book, and reaches up to the VIX term structure, the market's own volatility
forecast across horizons, whose shape is tradable. All results are out-of-sample on real data: the
intraday work on a Databento GLBX.MDP3 order-book pull, the term-structure work on free Cboe
settlements and Yahoo closes, so that half reproduces from a clean clone with no vendor key.

**New to the vocabulary?** [docs/GLOSSARY.md](docs/GLOSSARY.md) defines every term used here in
plain language, from order book and mid through to Holm correction and crash beta.

**Live tools:** [overview](https://coreyzhang76.github.io/es-position-sizing/) ·
[position sizing](https://coreyzhang76.github.io/es-position-sizing/) ·
[forecaster](https://coreyzhang76.github.io/es-position-sizing/forecaster.html)

## The intraday forecaster

The model predicts volatility over the next 1, 5, 10 and 30 seconds from the order book, against two
benchmarks:
**HAR** (the standard way to predict volatility from recent volatility, the benchmark) and HAR plus
order-flow features. The question is whether order flow helps.

Tested on 14 days of real ES, always on days it was not trained on, it sorts the next window into calm
or busy at AUC 0.83–0.90. Trading only in the calm windows cuts the volatility traded through by about
29% (23–34% across days). Order flow adds a real gain at the short horizons:

| horizon | HAR | HAR + flow | gain | range across days |
|---------|-----|-----------|------|-------------------|
| 1s  | 0.827 | 0.852 | +0.025 | +0.018 to +0.031 |
| 5s  | 0.878 | 0.894 | +0.016 | +0.011 to +0.022 |
| 10s | 0.885 | 0.901 | +0.016 | +0.011 to +0.022 |
| 30s | 0.873 | 0.882 | +0.008 | -0.002 to +0.018 |

The helping features are order/quote activity and top-of-book slope: how hard the book is being
worked. Same model on both arms, so the gain is the features. Trained on earlier days, tested on
later, so no lookahead. Details in [FINDINGS.md](FINDINGS.md).

## The same curve, intraday

The term-structure idea taken down to packet frequency, which produced a feature and then killed
the idea that found it.

The premise was that HAR is already a ladder of trailing realized-vol windows fed to the model as
levels, so the missing information must be the curve's **shape**: a steep curve means calm now
but building, an inverted one a burst decaying, and those imply opposite execution decisions at
the same level of volatility. Alongside it, differencing realized vol of the mid against a
denoised in-house fair value to estimate how much of the observed variance at each scale is
**bid-ask bounce rather than information**.

**What actually works is duller and bigger.** HAR's ladder here stops at `realized_vol_10s`, and
that is the binding limitation. Adding trailing realized vol at 120s and 600s is worth **+0.0370
out-of-sample R2** over the full 67-feature adopted block, **+0.0652 at the 30-second horizon**,
positive on 27 of 27 scored sessions, t = 10.8. For scale, the whole curated 63-feature flow block
is worth +0.060 at 1s over HAR; two extra rungs add +0.0142 at 1s on top of it.

**The shape reduction and the noise split add nothing over those two rungs**, t = -0.50 and
t = 0.14. Both were indirect ways of smuggling in trailing volatility past 10 seconds, and the
direct way is better. Replicated on 430 sessions of 1-second data whose ladder already ran to 30
minutes: there the shape was worth +0.0007, statistically real and economically nil. Two datasets,
opposite baselines, one answer.
Full report: [docs/HFT_REPORT.md](docs/HFT_REPORT.md).

**Getting there needed three data problems fixed**, and one of them is in the store the team uses.
A handful of rows in the first millisecond after the open carry a dislocated book (spread ~400
ticks, size 1), and because variance is a sum of squares those few rows reach 62% of a session's
measured variance and inflate it by up to 38%, on roughly 12% of sessions. Since `realized_vol_*`
is HAR and the forward target comes off the same mid, that sits in the baseline and the target.
Separately, 143 of 311 columns are forward-looking with three families named to look trailing,
and the local extract this work began on is contaminated on 10 of 14 sessions.
See [docs/FEATURE_STORE.md](docs/FEATURE_STORE.md).

**And time of day alone forecasts nothing** at these horizons, with negative out-of-sample R2 at
all four, replicated across densities and filter settings. That closes off the first objection
anyone raises about an intraday volatility forecast.

## The VIX term structure

The same question at the macro scale. A front/next VIX **calendar spread** (short the front future,
hold the next against it) harvests the volatility risk premium (VIX futures run ~6 points above later
realized vol, 91% of days) while the legs' shared vol-level exposure mostly cancels.

Rebuilt on Cboe's free per-contract settlements, 2013 to 2026, with error bars:

| trade | Sharpe | worst day | beta to S&P | beta on S&P's worst 5% |
|-------|--------|-----------|-------------|------------------------|
| naked short front | +0.50 ±0.57 | **−113%** | +3.82 | +3.68 |
| calendar spread | +0.51 ±0.58 | −15% | +0.56 | +0.48 |

No Sharpe edge over the naked short. Paired bootstrap on the difference is +0.01, p = 0.94. What it
buys is **13% of the crash exposure**. On 5 Feb 2018 the front rose 113% in a day, so an unlevered
short lost more than its notional. The spread lost 20%, and 17% against 84% in March 2020. A safer
way to hold short vol at a Sharpe near a half, not an alpha.
Detail: [docs/TERM_STRUCTURE.md](docs/TERM_STRUCTURE.md).

No vendor key needed. `scripts/pull_free_data.py` pulls the lot from Cboe and Yahoo, so every
number above checks out from a clean clone.

## The options surface

Pulling VIX options adds what the futures curve does not: the implied-vol surface. Vol-of-vol (the ATM
implied vol of VIX) runs ~72%, the IV term structure slopes down, and upside VIX calls carry a steep
skew (~149% IV at 1.2–1.5x forward vs ~98% at the money). Selling that skew does not pay: a monthly
short call spread wins most months but one spike takes the full capped loss, net negative even gross,
so the skew is fairly priced. The useful flip: long VIX calls are a fairly-priced, capped-cost tail
hedge, the crash floor the calendar spread never had. [docs/TERM_STRUCTURE.md](docs/TERM_STRUCTURE.md).

## The bridge

The two scales connect: the intraday forecaster does not predict the curve's direction (intraday
realized vol lags the front future), but its calm/busy call works as a risk filter for the curve
trade, flagging when to step out of short vol, cutting a naked short's drawdown from −89% to −62%.
Risk timing, not prediction.

Tested the other way round too, and it is a null: ES order flow does **not** lead the VIX front
future intraday. Direction sign-hits straddle 50%, and once the VIX's own recent volatility is in the
model, ES activity adds nothing to the size of the next move either (`scripts/es_vix_activity.py`).

## Honestly ruled out

- **Direction** is predictable (~88%) but smaller than the spread, about zero net of costs.
- **Timing the curve trade by its slope** does not beat holding it always-on.
- **Position sizing** controls risk and drawdown; it does not add return.
- **Cross-asset VIX** adds nothing to the intraday forecast (level, change, and flow all null).
- **Selling the VIX skew** and the **curve-curvature (butterfly) trade** look good gross but die on
  cost, net negative.
- **A better version of the spread.** The whole design space (which legs, hedge ratio, when to run)
  contained no Sharpe improvement that survived a paired test, across the configurations tested.
  It only lets you choose your crash.
- **ES order flow leading the VIX** intraday, in both direction and magnitude.
- **The carry decay itself**, as a finding: it was an artefact of a window starting in 2018.
- **The store's untested sub-10ms columns.** 21 order-event, trade and VPIN features at 1ms and
  10ms. Not established: on the contaminated extract the gain moved between +0.0034 and +0.0067
  depending on subsample density and which grid was thinned, with t swinging from 1.30 to 4.02.
  Run `fast_band_es.py --ladder` before believing any single density's p-value.
- **The intraday curve's shape, and the MSP noise split.** Both add nothing over two raw
  long-horizon RV rungs (t = -0.50 and +0.14). They were the differentiated idea and the framing
  of the whole exercise; the simple version won.

## Poker

Carried over from my poker engine, [TiltStack](https://github.com/THETILTED1/TiltStack): judge risk by
how wide the range of outcomes is: bet more when the hand is calm, less when it's wild; trade more
when the next seconds look calm; and read the curve that prices exactly that width.

## Repo layout

New to this? Read this file, then [FINDINGS.md](FINDINGS.md) for the intraday numbers and
[docs/TERM_STRUCTURE.md](docs/TERM_STRUCTURE.md) for the curve trade. When you want to run
something, [scripts/README.md](scripts/README.md) maps all 58 scripts to the question each one
answers, with the nulls marked.

**Two engines, in `src/`.**

| module | what it does |
|---|---|
| `ofv/forward_rv.py` | the forward realized-vol target, built from the tick path |
| `ofv/features.py` | feature lists and the day loader |
| `ofv/arms.py` | the models and the scoring convention |
| `ofv/families.py` | named groups of order-flow features |
| `ofv/vol_curve.py` | the intraday RV ladder, its level/slope/curvature reduction, and the RV(mid) minus RV(MSP) noise split. Windows are bounded by event index, not timestamp, because 18.8% of rows share a timestamp |
| `ofv/align.py`, `ofv/peer.py` | cross-asset helpers |
| `vts/cboe.py`, `vts/yahoo.py` | free public data pulls, no key |
| `vts/curve.py` | point-in-time VIX curve from per-contract settlements: variance-space constant maturity, roll buffer, synthetic ETP replicas |
| `vts/strat.py` | roll-aware backtester that holds named expiries rather than differencing a slot |
| `vts/stats.py` | Newey-West errors, block-bootstrap intervals, paired tests |

**`scripts/`** is one script per question, grouped and explained in
[scripts/README.md](scripts/README.md). Six of them produce the headline results and that file
names them.

**`web/`** holds four self-contained interactives: `summary.html` (the landing page),
`term_structure.html` (the calendar-spread tool), `sizing.html` and `forecaster.html`.
`publish_site.py` rebuilds them as `*_standalone.html` (generated, not tracked) and deploys.

**Docs, in reading order.**

| doc | what it covers |
|---|---|
| [docs/GLOSSARY.md](docs/GLOSSARY.md) | every term used here, in plain language. Start here if any of the vocabulary is unfamiliar |
| [docs/SUMMARY.md](docs/SUMMARY.md) | one page: what works, what does not, what is deployable |
| [FINDINGS.md](FINDINGS.md) | the intraday results, numbered by question |
| [docs/TERM_STRUCTURE.md](docs/TERM_STRUCTURE.md) | the curve trade, the flagship note |
| [docs/HFT_REPORT.md](docs/HFT_REPORT.md) | the order-book feature research: design choices, results, and the data problems found underneath them |
| [docs/FEATURE_STORE.md](docs/FEATURE_STORE.md) | which of the feature store's columns are safe as predictors, and why 143 are not |
| [docs/HEDGE_RATIO.md](docs/HEDGE_RATIO.md) | how much of the long leg to hold, and what determines it |
| [docs/VOL_STRATEGIES.md](docs/VOL_STRATEGIES.md) | the wider volatility strategy landscape |
| [METHOD.md](METHOD.md) | how the forecaster test is constructed |
| [DATABENTO.md](DATABENTO.md) | the vendor pulls, for the parts that need a key |
| [ROADMAP.md](ROADMAP.md) | what is next |
| `docs/PROGRESS-*.md` | weekly reports, kept as a record |

**Reproducing the term-structure results** needs no key and no vendor account:

```
uv run python scripts/pull_free_data.py       # ~5MB from Cboe and Yahoo, cached
uv run python scripts/curve_build.py          # rebuild the curve, four validation checks
uv run python scripts/spread_long_window.py   # the headline, with error bars
uv run python scripts/carry_decay.py          # did the edge decay (no)
uv run python scripts/sleeve_design.py        # the design space
```
