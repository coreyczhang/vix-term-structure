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

## The VIX term structure

The same question at the macro scale. A front/next VIX **calendar spread** (short the front future,
hold the next against it) harvests the volatility risk premium (VIX futures run ~6 points above later
realized vol, 91% of days) while the legs' shared vol-level exposure mostly cancels:

| trade | Sharpe | max drawdown | ES-beta (crash exposure) |
|-------|--------|--------------|--------------------------|
| naked short front | 0.48 | −89% | +3.23 |
| calendar spread | 0.73 | −43% | +0.88 |

More carry than a naked short at about a quarter of the crash beta. Net of two-leg futures costs it's
~0.43; in liquid ETFs (short VXX / long VIXM or VXZ) it's ~0.73 net, being a low-turnover hold. The
win is structural: trade the shape, shed the crash, not a free Sharpe. Full detail and caveats:
[docs/TERM_STRUCTURE.md](docs/TERM_STRUCTURE.md).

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

## Honestly ruled out

- **Direction** is predictable (~88%) but smaller than the spread, about zero net of costs.
- **Timing the curve trade by its slope** does not beat holding it always-on.
- **Position sizing** controls risk and drawdown; it does not add return.
- **Cross-asset VIX** adds nothing to the intraday forecast (level, change, and flow all null).
- **Selling the VIX skew** and the **curve-curvature (butterfly) trade** look good gross but die on
  cost, net negative.

## Poker

Carried over from my poker engine, [TiltStack](https://github.com/THETILTED1/TiltStack): judge risk by
how wide the range of outcomes is: bet more when the hand is calm, less when it's wild; trade more
when the next seconds look calm; and read the curve that prices exactly that width.

## Repo layout

`src/ofv/` holds the reusable pieces: `forward_rv.py` the volatility target, `features.py` the feature
lists and day loader, `arms.py` the models and scoring, `families.py` the feature groups, `align.py`
and `peer.py` the cross-asset helpers.

`scripts/` is one script per question:

- **Forecaster / order flow:** `run_vol_es.py` (does flow beat HAR), `robustness.py` /
  `robustness_stability.py`, `flow_families_es.py`, `curated_block_es.py`, `cross_month.py`,
  `regime_test.py`, `directional_es.py` / `directional_alpha.py`, `peer_vol_es.py` /
  `peer_flow_vol_es.py`, `vol_target_conditions.py`
- **Term structure:** `vrp_measure.py` (the premium), `vrp_net.py`, `vrp_portfolio.py` (does it
  diversify), `vx_term_structure.py` (the calendar spread), `etp_term_structure.py` (the ETF version),
  `vx_slope_signal.py` (slope as a signal), `micro_macro_bridge.py` (the risk-filter bridge)
- **Execution:** `execution_value.py` (the timing result), `impact_bps.py` (in basis points),
  `exec_sim.py` (fill simulator on the ten-level book)
- **Data pulls (need a Databento key):** `pull_vix_term.py`, `pull_etp.py`, `pull_vix_databento.py`,
  `pull_es_mbp10.py`
- **Build the tools:** `fit_surrogate.py`, `export_replay.py`, `export_sizing.py`, `export_term.py`
  (term-structure data), `plot_term_curve.py` (the curve figure), `publish_site.py`

`web/` holds four self-contained interactives: `summary.html` (overview/landing), `term_structure.html`
(the calendar-spread tool), `sizing.html`, and `forecaster.html`, published to the live site by
`publish_site.py`.

**Docs:** `METHOD.md` (how the forecaster test works), `FINDINGS.md` (intraday results),
`docs/TERM_STRUCTURE.md` (the curve trade), `docs/VOL_STRATEGIES.md` (the wider strategy landscape),
`ROADMAP.md`, `DATABENTO.md`, `docs/SUMMARY.md`, `docs/PROGRESS.md`.
