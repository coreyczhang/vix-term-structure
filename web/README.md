# Interactive tool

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
