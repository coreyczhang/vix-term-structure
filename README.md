# Forecasting and trading volatility, from the order book to the term structure

This project studies one thing at two scales: how wide the range of outcomes is in the S&P 500 — its
volatility — and what that is worth. At the seconds scale, a forecaster reads the order book to call
the next window calm or busy. At the months scale, the VIX futures term structure is the market's own
forecast of volatility across horizons, and its shape is tradable. The through-line, carried over from
a poker engine: judge how wide the range of outcomes is, then size and time around it.

## Headline results

- Intraday: the order-flow forecaster ranks the next seconds calm vs busy at AUC 0.83–0.90; timing
  execution into the calm windows cuts the volatility traded through about 29 percent, confirmed on
  the real order book.
- Term structure (the current direction): a front/next VIX calendar spread carries about a quarter of
  the crash beta of a naked short-volatility trade (Sharpe 0.73 gross, ~0.43 net of two-leg costs).
  The durable win is structural — trade the curve's shape, shed the crash — not a free Sharpe. See
  `docs/VOL_STRATEGIES.md`.
- Honestly ruled out: direction is not tradable net of costs (sub-spread), position sizing is risk
  control not alpha, and cross-asset VIX adds nothing to the intraday forecast.

## Live tools

Two interactive pages, hosted publicly (each links back here for code and methodology):

- Position sizing with a volatility forecast — https://coreyzhang76.github.io/es-position-sizing/
- Short-term volatility forecaster — https://coreyzhang76.github.io/es-position-sizing/forecaster.html

Source is `web/sizing.html` and `web/forecaster.html`. After editing either, run
`uv run python scripts/publish_site.py` to rebuild the standalone pages and push them to the public
site (repo `es-position-sizing`), so the live site never drifts from the code.

## Recommendation

Keep this as a firm-owned side project. It works today on real ES data. To go further I want to
add three more instruments: NQ, VIX, and ZN. I can add NQ and ZN myself, because they are on the
same CME feed as ES. VIX trades on Cboe, so it needs a feed we may not have yet.

## What it does

I predict volatility over the next 1, 5, 10, and 30 seconds from the order book. I compare two
models. The first is HAR, the standard way to predict volatility from recent volatility. It is
the benchmark. The second adds order-flow features on top of HAR. The question is whether order
flow helps.

## Result 1: the forecast works

I tested it on 14 days of real ES, always on days it was not trained on. It sorts the next window
into calm or busy with a score (AUC) of 0.83 to 0.90. Most of that score comes from HAR.

It is useful in practice. If you trade only in the windows the model calls calm, you trade
through about 29% less volatility than trading at random times. Across test days the range is 23%
to 34%.

## Result 2: order flow helps

Order flow adds a real gain over HAR at the short horizons. The features that help are order-event
and quote activity (adds, cancels, and book updates) and how the top of the book is sloped, which
together say how hard the book is being worked. These come from a curated feature block; an earlier
15-feature block gave smaller gains (see FINDINGS.md).

| horizon | HAR score | HAR + flow score | gain from flow | range across days |
|---------|-----------|------------------|----------------|-------------------|
| 1s  | 0.827 | 0.852 | +0.025 | +0.018 to +0.031 |
| 5s  | 0.878 | 0.894 | +0.016 | +0.011 to +0.022 |
| 10s | 0.885 | 0.901 | +0.016 | +0.011 to +0.022 |
| 30s | 0.873 | 0.882 | +0.008 | -0.002 to +0.018 |

The gain stays above zero across test days at 1s, 5s, and 10s, so it is real there. Only at 30s
does the range touch zero, so that horizon we cannot be sure of.

## Caveats

The baseline and the test use the same model, so the gain is the features and not the model. The
model trains on earlier days and is tested on later days, so it's OOS and there's no lookahead. Every
score has error bars across days. I also tried labeling the market as calm, normal, or busy and
feeding that in. It did not help, which shows the model already uses that information.

## Poker

I proposed this project as a carry-over from my poker engine,
[TiltStack](https://github.com/THETILTED1/TiltStack). The idea that carries over is judging risk
by how wide the range of outcomes is. In poker you bet more when the hand is calm and less when
it is wild. Here you trade more when the next few seconds look calm and less when they look wild.

| TiltStack (poker) | This project |
| --- | --- |
| Judge how wild the hand is before betting | Judge how wild the next few seconds are before trading |
| Read the table to gauge risk | Read the order book to gauge risk |
| Bet size follows the risk | Trade size and timing follow the risk |

Reading one opponent does not carry over, because the order book is many traders at once. The
part that carries over is judging risk from how wide the outcomes are.

## Next

Cross-asset VIX has now been tested three ways (level, change, and front-month flow) and adds
nothing to HAR on this window, so it is not the lever. See [FINDINGS.md](FINDINGS.md). The open
cross-asset question is NQ and ZN flow, a different mechanism, and whether VIX behaves differently
in a vol spike or at longer horizons. Separately, turn the 29% timing result into a dollar cost
with an impact model. The full multi-month plan, with what each phase tests and when to drop it,
is in [ROADMAP.md](ROADMAP.md).

## Repo layout

`src/ofv/` holds the reusable pieces:
- `forward_rv.py` builds the volatility target, `features.py` the feature lists and day loader,
  `arms.py` the models and scoring, `families.py` the named feature groups, `align.py` and
  `peer.py` the cross-asset helpers.

`scripts/` is one script per question, grouped by topic.

Forecaster and order flow:
- `run_vol_es.py` does order flow beat HAR (the three-model table)
- `robustness.py` full battery: gain, folds, AUC, drivers; `robustness_stability.py` day to day
- `flow_families_es.py` which feature families help; `curated_block_es.py` does the curated block win
- `cross_month.py` / `curated_cross_month.py` does the April model hold in May
- `regime_test.py` does a calm/normal/busy label help (it does not)
- `directional_es.py` / `directional_alpha.py` does flow predict direction, and is it tradable (no, sub-spread)

Execution:
- `execution_value.py` the timing result (less volatility traded through)
- `impact_bps.py` the timing result in basis points (timing risk vs impact)
- `exec_sim.py` fill simulator on the real ten-level book

Cross-asset, sizing, and the volatility premium:
- `peer_vol_es.py` / `peer_flow_vol_es.py` cross-asset VIX level and VX flow (null)
- `vol_target_conditions.py` when does vol targeting beat fixed
- `vrp_measure.py` the variance risk premium on our data; `vrp_net.py` net roll-aware carry; `vrp_portfolio.py` does it diversify

Data pulls (need a Databento key):
- `pull_vix_databento.py` VIX futures for the cross-asset test; `pull_vix_term.py` the VX term structure; `pull_es_mbp10.py` the ES ten-level book

Build the interactive tools:
- `fit_surrogate.py` / `export_replay.py` the forecaster's model and replay; `export_sizing.py` the sizing data; `publish_site.py` rebuild and publish the live pages

`web/` holds three self-contained interactives — `sizing.html`, `forecaster.html`, `summary.html`
— published to the live site by `publish_site.py`. See `web/README.md`.

Docs: `METHOD.md` how the test works, `FINDINGS.md` the results, `ROADMAP.md` the plan,
`DATABENTO.md` the data. In `docs/`: `VOL_STRATEGIES.md` the volatility-strategy note,
`SUMMARY.md` the one-page overview, `PROGRESS.md` the latest progress report.
