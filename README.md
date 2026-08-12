# Trading the VIX term structure

**I trade the *shape* of the VIX curve to harvest the volatility risk premium while shedding most of
the equity-crash risk.** That is the headline. It sits on top of a deeper thread: judging *how wide
the range of outcomes is* — carried from a poker engine, into an intraday volatility forecaster that
reads the order book, up to the VIX futures term structure, which is the market's own forecast of
volatility across horizons. Same question, three scales. All results are out-of-sample on real data
(Databento).

## Start here

- **The headline research note: [`docs/TERM_STRUCTURE.md`](docs/TERM_STRUCTURE.md)** — the curve trade,
  the ETF version, the honest negatives.
- **Live one-pager:** https://coreyzhang76.github.io/es-position-sizing/ — the whole story in 30 seconds.

## Headline result — the curve trade

A front/next **VIX calendar spread** (short the front future, hold the next against it) harvests the
roll in contango while the legs' shared vol-level exposure cancels:

| trade | Sharpe | max drawdown | ES-beta (crash exposure) |
|-------|--------|--------------|--------------------------|
| naked short front (short-vol) | 0.48 | −89% | +3.23 |
| **calendar spread** | **0.73** | **−43%** | **+0.88** |

More carry than a naked short at **about a quarter of the crash beta**. Net of two-leg futures costs
it is ~0.43; in the liquid ETF wrapper (short VXX / long VIXM or VXZ) it is **~0.73 net**, because it
is a low-turnover static hold. The durable win is structural — trade the shape, shed the crash — not
a free Sharpe. Full detail, caveats, and the window it was measured on: [`docs/TERM_STRUCTURE.md`](docs/TERM_STRUCTURE.md).

## The foundation — an intraday volatility forecaster

Before the curve, the same question at the seconds scale. I predict volatility over the next 1, 5,
10, and 30 seconds from the order book, comparing two models: **HAR** (the standard way to predict
volatility from recent volatility — the benchmark) and HAR plus order-flow features. The question is
whether order flow helps.

**It works.** Tested on 14 days of real ES, always on days it was not trained on, it sorts the next
window into calm or busy at AUC 0.83–0.90. Trading only in the windows it calls calm cuts the
volatility traded through by about 29% (range 23–34% across days).

**Order flow helps** at the short horizons:

| horizon | HAR score | HAR + flow score | gain from flow | range across days |
|---------|-----------|------------------|----------------|-------------------|
| 1s  | 0.827 | 0.852 | +0.025 | +0.018 to +0.031 |
| 5s  | 0.878 | 0.894 | +0.016 | +0.011 to +0.022 |
| 10s | 0.885 | 0.901 | +0.016 | +0.011 to +0.022 |
| 30s | 0.873 | 0.882 | +0.008 | -0.002 to +0.018 |

The gain stays above zero across days at 1s/5s/10s, so it is real there; only 30s touches zero. The
helping features are order-event and quote activity (adds, cancels, book updates) and top-of-book
slope — how hard the book is being worked. The baseline and test use the *same* model, so the gain is
the features, not the model; training is on earlier days, testing on later, so it is OOS with no
lookahead. Details in [FINDINGS.md](FINDINGS.md).

## The micro → macro bridge

The two scales connect. The intraday forecaster does **not** predict the curve's direction (intraday
realized vol *lags* the front future), but its calm/busy call works as a **risk filter** for the
term-structure trade — it flags when to step out of short vol, cutting a naked short's drawdown from
−89% to −62%. Risk timing, not prediction. See [`docs/TERM_STRUCTURE.md`](docs/TERM_STRUCTURE.md).

## Honestly ruled out

- **Direction** is predictable (~88%) but smaller than the spread — about zero net of costs.
- **Timing the curve trade by its slope** does not beat holding it always-on.
- **Position sizing** controls risk and drawdown; it does not add return.
- **Cross-asset VIX** adds nothing to the intraday ES forecast (level, change, and flow all null).

## Where it came from — poker

Proposed as a carry-over from my poker engine,
[TiltStack](https://github.com/THETILTED1/TiltStack). The idea that carries over is judging risk by
how wide the range of outcomes is — bet more when the hand is calm, less when it is wild; trade more
when the next seconds look calm, less when they look wild; and, at the macro scale, read the curve
that prices exactly that width.

| TiltStack (poker) | This project |
| --- | --- |
| Judge how wild the hand is before betting | Judge how wide the outcomes are before trading |
| Read the table to gauge risk | Read the order book / the VIX curve to gauge risk |
| Bet size follows the risk | Trade size, timing, and structure follow the risk |

## Live tools

Two interactive pages, hosted publicly (each links back here for code and methodology):

- Position sizing with a volatility forecast — https://coreyzhang76.github.io/es-position-sizing/
- Short-term volatility forecaster — https://coreyzhang76.github.io/es-position-sizing/forecaster.html

Source is `web/sizing.html`, `web/forecaster.html`, and `web/summary.html` (the overview / landing
page). After editing any, run `uv run python scripts/publish_site.py` to rebuild the standalones and
push them to the public site (repo `es-position-sizing`), so the live site never drifts from the code.

## Repo layout

`src/ofv/` holds the reusable pieces: `forward_rv.py` builds the volatility target, `features.py` the
feature lists and day loader, `arms.py` the models and scoring, `families.py` the named feature
groups, `align.py` and `peer.py` the cross-asset helpers.

`scripts/` is one script per question, grouped by workstream:

**VIX term structure (the headline):**
- `vrp_measure.py` the variance risk premium on our data; `vrp_net.py` net roll-aware carry;
  `vrp_portfolio.py` does it diversify a long-equity book
- `vx_term_structure.py` the futures calendar spread + diversification + net of costs
- `etp_term_structure.py` the same trade in liquid ETFs (VXX / VIXM / VXZ), net of costs
- `vx_slope_signal.py` the slope as a timing signal (negative)
- `micro_macro_bridge.py` the intraday forecaster as a regime filter for the curve trade

**Foundation: the intraday forecaster and order flow:**
- `run_vol_es.py` does order flow beat HAR (the three-model table)
- `robustness.py` full battery: gain, folds, AUC, drivers; `robustness_stability.py` day to day
- `flow_families_es.py` which feature families help; `curated_block_es.py` does the curated block win
- `cross_month.py` / `curated_cross_month.py` does the April model hold in May
- `regime_test.py` does a calm/normal/busy label help (it does not)
- `directional_es.py` / `directional_alpha.py` does flow predict direction, and is it tradable (no)
- `peer_vol_es.py` / `peer_flow_vol_es.py` cross-asset VIX level and VX flow (null)
- `vol_target_conditions.py` when does vol targeting beat fixed

**Execution:**
- `execution_value.py` the timing result (less volatility traded through)
- `impact_bps.py` the timing result in basis points (timing risk vs impact)
- `exec_sim.py` fill simulator on the real ten-level book

**Data pulls (need a Databento key):**
- `pull_vix_term.py` the VX term structure; `pull_etp.py` the VXX/VIXM/VXZ ETFs;
  `pull_vix_databento.py` VIX futures for the cross-asset test; `pull_es_mbp10.py` the ES ten-level book

**Build the interactive tools:**
- `fit_surrogate.py` / `export_replay.py` the forecaster's model and replay; `export_sizing.py` the
  sizing data; `publish_site.py` rebuild and publish the live pages

`web/` holds three self-contained interactives — `summary.html` (overview/landing), `sizing.html`,
`forecaster.html` — published to the live site by `publish_site.py`. See `web/README.md`.

**Docs.** [`docs/TERM_STRUCTURE.md`](docs/TERM_STRUCTURE.md) is the headline research note.
`docs/VOL_STRATEGIES.md` is the broader volatility-strategy landscape behind it. `METHOD.md` how the
forecaster test works, `FINDINGS.md` the intraday results, `ROADMAP.md` the plan, `DATABENTO.md` the
data. `docs/SUMMARY.md` the one-page overview, `docs/PROGRESS.md` the latest progress report.
