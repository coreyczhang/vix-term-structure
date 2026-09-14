# What each script answers

One script per question. This is the map; the root `README.md` has the story and `FINDINGS.md`
has the numbers.

If any of the vocabulary below is unfamiliar, [docs/GLOSSARY.md](../docs/GLOSSARY.md) defines it
in plain language.

Read the **Start here** block first. Everything below it is either supporting detail or a
recorded null, and the nulls are marked, because knowing what was ruled out is most of the value
in a research repo.

Anything needing a Databento key is marked **(key)**. Everything else runs from free sources or
the shared feature store on `F:`.

## Start here

Six scripts produce the headline results.

| script | question | answer |
|---|---|---|
| `run_vol_es.py` | Does order flow forecast forward realized vol over HAR? | Yes. AUC 0.83 to 0.90 out of sample, flow adds +0.025 R2 at 1s |
| `execution_value.py` | What is that forecast worth? | Trading only in calm windows cuts volatility traded through by 29% |
| `impact_bps.py` | In basis points? | About 0.8 bps a window, and only for small parent orders |
| `spread_long_window.py` | Does the VIX calendar spread beat a naked short, 2013 to 2026? | Not on Sharpe (0.51 vs 0.50). It carries 13% of the crash exposure |
| `vol_shape_shared.py` | Does extending HAR's ladder past 10s help? | Yes, +0.037 R2 over the full adopted block, 27 of 27 sessions. Stable across two densities and two opening filters |
| `ratio_roll_optimum.py` | What hedge ratio, refreshed how often, net of costs? | Direct regression at k about 1.9, refreshed on the roll date |

## Intraday: volatility forecasting

| script | question |
|---|---|
| `run_vol_es.py` | The core test: flow features against a HAR benchmark, walk-forward by day |
| `flow_families_es.py` | Which families of flow features carry the information (queue dynamics is the standout) |
| `curated_block_es.py` | Does a curated block beat the first 15-feature one (yes, and it is the adopted block) |
| `curated_cross_month.py` | Does the curated block still win out of month |
| `cross_month.py` | Does the April-trained forecaster hold on May days |
| `robustness.py` | The full battery: is the contribution real, robust and useful |
| `robustness_stability.py` | How much do the results move day to day |
| `regime_test.py` | Does an explicit market-regime label help (**null**) |

## Intraday: order book feature research

The newer lane, and the one with the data-quality findings. See `docs/HFT_REPORT.md`.

| script | question |
|---|---|
| `vol_shape_shared.py` | Extending the RV ladder, the curve's shape, and an MSP noise split, on the clean shared store |
| `vol_ladder_next.py` | What else the ladder cannot express, scored over the two wide rungs rather than the bare baseline. Jump split, semivariance, HAR-Q, event intensity, four extra rungs (**all null**, and the extra rungs being null is what fixes two minutes as the answer) |
| `vol_deployable.py` | How much of the forecast survives a model simple enough to run in the hot path, and does the 2-minute rung survive a linear model (**16 columns match 69, and the rung survives**) |
| `exec_value_wide.py` | What the two rungs are worth in execution terms rather than R2 (**a further 1.75% off the volatility traded through, 19 of 19 folds**) |
| `vol_shape_1s.py` | The same question on 430 usable sessions of 1-second data, as an independent check |
| `vol_term_structure_es.py` | The first version, on 14 sessions of a contaminated local extract. Kept because the density and filter checks in it are what found the contamination |
| `fast_band_es.py` | Do the store's untested sub-10ms columns add anything (**not measurable**, and `--ladder` shows why) |

## Intraday: directional predictability

| script | question |
|---|---|
| `directional_es.py` | Does flow predict the direction of the next move (yes, about 88%) |
| `directional_alpha.py` | Is that tradable net of the spread (**no**, it is sub-spread) |

## Intraday: execution

| script | question |
|---|---|
| `execution_value.py` | What the calm/busy call is worth for execution timing |
| `impact_bps.py` | The same result in basis points, under an impact model |
| `exec_sim.py` | A fill simulator on the real ten-level book |
| `vol_target_conditions.py` | When volatility targeting beats fixed sizing (risk control, **not alpha**) |
| `fit_surrogate.py` | A transparent logistic surrogate of the busy-window call, for the web tool |

## VIX term structure: the trade

| script | question |
|---|---|
| `spread_long_window.py` | The headline, 2013 to 2026, with error bars |
| `curve_build.py` | Rebuild the curve from settlements and validate it before trusting anything |
| `vrp_measure.py` | How big is the variance risk premium |
| `vrp_net.py` | What survives costs and a vol-target overlay |
| `vrp_portfolio.py` | Does the carry diversify a directional book |
| `vx_term_structure.py` | The calendar spread on the original vendor pull |
| `etp_term_structure.py` | The ETF version, short VXX against VIXM or VXZ |
| `market_correlation.py` | Is the spread actually a hedge, or just long the market |
| `exec_robustness.py` | Does the result survive a different execution price |
| `vx_spread_liquidity.py` | Do VX calendar spreads actually trade, and does a native-spread roll rescue the net |

## VIX term structure: the hedge ratio

| script | question |
|---|---|
| `shock_hedge.py` | Size the long leg by its sensitivity to VIX shocks rather than by contract count |
| `ratio_roll_optimum.py` | Ratio and refresh frequency chosen together, net of costs, as a frontier |
| `sleeve_design.py` | The whole design space: which legs, what ratio, when to run (**no Sharpe improvement survived**) |

## VIX term structure: ruled out

Each looked viable at some stage and did not survive.

| script | what died, and how |
|---|---|
| `carry_decay.py` | The apparent post-2023 decay was an artefact of starting the sample in 2018 |
| `carry_regime.py` | Regime-conditioning the carry |
| `butterfly_validate.py` | Curvature mean-reversion: about 1.4 Sharpe gross, net negative on 31 turns a year |
| `skew_harvest.py` | Selling the VIX call skew: wins most months, one spike takes the capped loss, net negative |
| `vx_slope_signal.py` | Timing the carry by the curve slope does not beat always-on |
| `term_structure_rv.py` | A first-pass relative-value scan across the curve, daily data |

## VIX options surface

| script | question |
|---|---|
| `vix_surface.py` | Build the implied-vol surface and read it (vol-of-vol about 72%, steep upside call skew) |
| `curve_features.py` | Point-in-time curve features for the production engine, and how to validate them |
| `curve_feature_wf.py` | Does the curve improve a forward realized-vol forecast, walk-forward |

## Micro to macro

| script | question |
|---|---|
| `micro_macro_bridge.py` | Does intraday realized vol lead the VIX term structure (works as a risk filter, not a predictor) |
| `es_vix_leadlag.py` | Does ES order flow lead the VIX intraday, first pass on direction (**null**) |
| `es_vix_activity.py` | The same question benchmarked against the VIX's own recent vol (**null**) |
| `peer_vol_es.py` | Does a constant-maturity VIX level help forecast ES vol (**null**) |
| `peer_flow_vol_es.py` | Does VX front-month order flow help (**null**) |
| `route_compare.py` | Compare the next-step directions with the data in hand |

## Data pulls

| script | source |
|---|---|
| `pull_free_data.py` | Everything for the term-structure work, from Cboe and Yahoo. **No key needed** |
| `pull_vix_term.py` | VX daily bars **(key)** |
| `pull_vix_databento.py` | VIX futures for the cross-asset step, dataset `XCBF.PITCH`, root `VX`, continuous symbology **(key)** |
| `pull_vix_options.py` | VIX options, for the surface **(key)** |
| `pull_etp.py` | VXX and VIXM daily bars **(key)** |
| `pull_es_mbp10.py` | ES ten-level book, for the fill simulator **(key)** |

## Building the site and figures

| script | output |
|---|---|
| `publish_site.py` | Rebuilds the standalone pages and publishes to the GitHub Pages repo |
| `export_term.py` | Bakes the term-structure series into `web/term_structure.html` |
| `export_sizing.py` | Bakes the sizing series into `web/sizing.html` |
| `export_replay.py` | Exports one real ES session for the replay demo |
| `plot_term_curve.py` | The average VIX futures curve, as an SVG |

## Running anything

```
uv sync
uv run python scripts/<name>.py
```

Most scripts take `--days` or `--cap` to trade runtime against sample size. The term-structure
scripts need `scripts/pull_free_data.py` run once first; the intraday ones read the shared
feature store on `F:` directly.
