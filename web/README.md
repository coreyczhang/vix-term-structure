# Interactive tools

Three self-contained pages. Open any in a browser, no server needed. `summary.html` is the
overview / landing page (published as `index.html` on the live site by `scripts/publish_site.py`).

## `summary.html` — overview

The one-page overview of the whole project: what works (the forecaster, execution timing, the VIX
term-structure trade), what did not, and what is deployable. Links to the two interactive tools and
to the code. This is the live site's landing page.

## `sizing.html` — position sizing with a volatility forecast

Takes one directional S&P signal (buy & hold, a 200-day trend rule, or a 50-day momentum
long/short) and sizes it two ways on the same real ES data (2010–2026): a fixed position, and a
position scaled by a vol forecast so it targets a chosen level of risk. Move the target-vol and
leverage-cap sliders and watch the two equity curves, plus annual return, realized vol, Sharpe,
and max drawdown for each.

The point it makes is honest: vol-targeting is risk *control*, not free alpha. It holds realized
vol near the target you pick and cuts max drawdown a lot; for a steady signal Sharpe is about the
same, and for an unstable signal Sharpe improves because sizing pulls exposure down exactly when
that signal bleeds in high-vol stretches. The forecast vol here is a longer-horizon version of the
volatility this project forecasts at the seconds scale.

Rebuild: `uv run python scripts/export_sizing.py` re-reads ES daily closes and re-bakes the
embedded `var DATA=...;` line in place. The committed page already has the data embedded.

## `forecaster.html` — the volatility forecaster

`forecaster.html` is a self-contained page. Open it in any browser, no server needed. Two modes:

- Manual: move the order-flow drivers and watch the model's live probability that the next 10s
  window is busy, with the per-driver contributions.
- Replay: pick one of a few recorded ES sessions and stream it through the model tick by tick,
  watching the busy probability track the windows that were actually busy.

It runs a transparent logistic surrogate of the full forecaster (out-of-sample AUC 0.892 vs the
gradient-boosted model's 0.901), so the whole thing runs in the browser. It is a faithful,
inspectable stand-in, not the production model.

## What it embeds

Both generated from the real ES store:

- the surrogate coefficients, from `scripts/fit_surrogate.py`
- a downsampled snapshot of a few sessions for the replay, from `scripts/export_replay.py`
  (600 rows per day of aggregated backward features, not raw ticks)

## Rebuild

```
uv run python scripts/fit_surrogate.py      # writes web/surrogate.json (coefficients)
uv run python scripts/export_replay.py       # writes web/replay.json (replay sessions)
```

Then embed the two into `forecaster.html`: the surrogate coefficients go in the `MODEL` object,
and `replay.json` replaces the `__REPLAY_JSON__` marker. The committed `forecaster.html` already
has both embedded, so it works as-is.
