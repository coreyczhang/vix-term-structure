# Forecasting and trading volatility, from the order book to the term structure

One question at three scales: how wide is the range of outcomes in the S&P 500, and what is it worth.
It carries over from a poker engine (judge the range, then size to it), becomes an intraday forecaster
that reads the order book, and reaches up to the VIX term structure, the market's own volatility
forecast across horizons, whose shape is tradable. All results are out-of-sample on real data
(Databento).

**Live tools:** [overview](https://coreyzhang76.github.io/es-position-sizing/) ·
[position sizing](https://coreyzhang76.github.io/es-position-sizing/) ·
[forecaster](https://coreyzhang76.github.io/es-position-sizing/forecaster.html)

## The intraday forecaster

I predict volatility over the next 1, 5, 10, and 30 seconds from the order book, comparing two models:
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

The term-structure idea taken down to packet frequency. HAR is already a ladder of trailing
realized-vol windows, so more horizons is not new. Two things are: reducing the ladder to
**level, slope and curvature** so the model sees the curve's shape rather than only its height,
and differencing realized vol of the mid against realized vol of a denoised fair value to
estimate how much of the volatility at each scale is **bid-ask bounce rather than information**.

Descriptively both hold up. Realized vol grows steadily slower than the square root of the
horizon (a ratio of 1.06 at 0.1s falling to 0.84 at 10 minutes), and PCA on the ladder gives PC1
78% / PC2 17%, against 96% / 3% on the VIX futures curve, so the intraday curve carries about
five times as much shape variation as the monthly one. The noise split puts 47 to 50% of observed
short-horizon mid volatility down to bounce, and an independent estimate from widening the
sampling interval implies 42%, so two methods agree on roughly 40 to 50%.

As features, the honest answer is that this data cannot say. Run the same test at two subsample
densities and with or without a spread filter, and the noise block at 1s clears a correction over
all sixteen tests at one setting (Holm 0.036) and fails at another (0.284), while the shape block
at 30s moves by a factor of 68. Across the session four separate cells crossed significance under
different arbitrary settings and none replicated. **Effects around +0.005 R2 are not resolvable
on 13 test days with this setup**, which is a more useful thing to know than a marginal feature
would have been. Full report: [docs/HFT_REPORT.md](docs/HFT_REPORT.md).

Three solid things fell out of it. **Realized variance on the store is dominated by degenerate
books**: just after the open the BBO can be size 1 against size 2 with a spread of thousands of
ticks, and its midpoint is not a price. On 2026-04-16 one such re-centering is a 583bp one-event
"move" carrying 98.8% of the day's quadratic variation. Dropping 0.04% of rows on spread takes
the top-10-tick share of daily RV from a median of 55.8% to 0.9%. Since `realized_vol_*` is HAR,
this sits underneath every forecasting result here.
See [docs/FEATURE_STORE.md](docs/FEATURE_STORE.md).

Handing the model two **extra level rungs** from the same ladder does nothing at any setting, so
what is in the shape is not in another level. And **time of day alone forecasts nothing** at
these horizons, with negative out-of-sample R2 at all four, replicated across densities and with
and without the filter, which closes off the first objection anyone raises about an intraday vol
forecast.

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
  10ms. Not established, and the way it fails is the useful part: the measured gain moves between
  +0.0034 and +0.0067 depending on the subsample density and on which grid is thinned, with t
  swinging from 1.30 to 4.02. The spread across arbitrary sampling choices is about the size of
  the effect, so no single density's p-value means much. Run `--ladder` before believing one.

## Poker

Carried over from my poker engine, [TiltStack](https://github.com/THETILTED1/TiltStack): judge risk by
how wide the range of outcomes is: bet more when the hand is calm, less when it's wild; trade more
when the next seconds look calm; and read the curve that prices exactly that width.

## Repo layout

`src/ofv/` holds the reusable pieces: `forward_rv.py` the volatility target, `features.py` the feature
lists and day loader, `arms.py` the models and scoring, `families.py` the feature groups, `align.py`
and `peer.py` the cross-asset helpers.

`src/ofv/vol_curve.py` builds the intraday RV term structure: a trailing realized-vol ladder from
the tick path, its reduction to level/slope/curvature, and the RV(mid) minus RV(MSP) noise split.
Windows are bounded by event index rather than timestamp, which matters because 18.8% of rows
share a timestamp with another row.

`src/vts/` is the vol term-structure engine, all keyless: `cboe.py` and `yahoo.py` pull the free
public data, `curve.py` rebuilds the point-in-time curve from per-contract settlements (variance-space
constant maturity, roll buffer, synthetic ETP replicas), `strat.py` is a roll-aware backtester that
holds named expiries rather than differencing a slot, and `stats.py` scores a return stream with
Newey-West errors, block-bootstrap intervals and paired tests.

`scripts/` is one script per question:

- **Forecaster / order flow:** `run_vol_es.py` (does flow beat HAR), `robustness.py` /
  `robustness_stability.py`, `flow_families_es.py`, `curated_block_es.py`, `cross_month.py`,
  `regime_test.py`, `directional_es.py` / `directional_alpha.py`, `peer_vol_es.py` /
  `peer_flow_vol_es.py`, `vol_target_conditions.py`
- **Term structure, free-data rebuild (2013-2026, no key needed):** `pull_free_data.py` (the whole
  dataset), `curve_build.py` (rebuild the curve and prove it is sound), `spread_long_window.py` (does
  the headline survive 13 years and an error bar), `carry_decay.py` (did the edge decay, or was that
  a window artefact), `sleeve_design.py` (search the legs / hedge-ratio / timing design space)
- **Term structure, original vendor pull:** `vrp_measure.py` (the premium), `vrp_net.py`,
  `vrp_portfolio.py` (does it diversify), `vx_term_structure.py` (the calendar spread),
  `etp_term_structure.py` (the ETF version), `vx_slope_signal.py` (slope as a signal),
  `micro_macro_bridge.py` (the risk-filter bridge)
- **Intraday vol term structure and the store audit:** `vol_term_structure_es.py` (does the
  curve's shape add over the adopted block, plus the time-of-day defence), `fast_band_es.py`
  (the store's untested columns, with a density ladder)
- **Micro to macro:** `es_vix_leadlag.py` (first pass, direction), `es_vix_activity.py` (the same
  question benchmarked against the VIX's own volatility, at minute resolution)
- **Execution:** `execution_value.py` (the timing result), `impact_bps.py` (in basis points),
  `exec_sim.py` (fill simulator on the ten-level book)
- **Data pulls (need a Databento key):** `pull_vix_term.py`, `pull_etp.py`, `pull_vix_databento.py`,
  `pull_es_mbp10.py`
- **Build the tools:** `fit_surrogate.py`, `export_replay.py`, `export_sizing.py`, `export_term.py`
  (term-structure data), `plot_term_curve.py` (the curve figure), `publish_site.py`

`web/` holds four self-contained interactives: `summary.html` (overview/landing), `term_structure.html`
(the calendar-spread tool), `sizing.html`, and `forecaster.html`, published to the live site by
`publish_site.py`.

**Docs:** `docs/SUMMARY.md` (one page: what works, what doesn't, what's deployable),
`docs/HFT_REPORT.md` (the order-book feature research: design choices, results, and the three data
problems found underneath them), `docs/FEATURE_STORE.md` (which of the store's 311 columns are
safe as predictors, and why 143 are not), `docs/VOL_TERM_STRUCTURE.md` (working note on the
intraday RV curve and its noise split),
`docs/HEDGE_RATIO.md` (working note: how much of the long leg to hold, and what determines it),
`METHOD.md` (how the forecaster test works), `FINDINGS.md` (intraday results),
`docs/TERM_STRUCTURE.md` (the curve trade), `docs/VOL_STRATEGIES.md` (the wider strategy landscape),
`ROADMAP.md`, `DATABENTO.md`, `docs/SUMMARY.md`, `docs/PROGRESS.md`.

**Reproducing the term-structure results** needs no key and no vendor account:

```
uv run python scripts/pull_free_data.py       # ~5MB from Cboe and Yahoo, cached
uv run python scripts/curve_build.py          # rebuild the curve, four validation checks
uv run python scripts/spread_long_window.py   # the headline, with error bars
uv run python scripts/carry_decay.py          # did the edge decay (no)
uv run python scripts/sleeve_design.py        # the design space
```
