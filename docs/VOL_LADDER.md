# The volatility ladder stops too early

A standalone note on one finding. The full order-book research is in `HFT_REPORT.md`.

## The ask

The store's HAR ladder runs `realized_vol_10ms`, `100ms`, `1s`, `10s` and stops. Add a trailing
2-minute window.

Over the full adopted block that is worth **+0.0334 out-of-sample R2**, positive on **27 of 27**
scored sessions. Adding a 10-minute rung as well takes it to +0.0370, so the 2-minute rung carries
90% of it. In practice this is one column.

## What it was tested against

The bar matters more than the result, so it is worth stating first.

**Baseline is HAR plus the adopted 63-feature flow block, 67 features in total.** Not HAR alone.
Anything that beats HAR but not HAR plus flow is already proxied by something in production, and
testing against the weaker bar would have produced a much larger and much less useful number.

**Same model class on both arms.** HistGradientBoostingRegressor, 200 iterations, learning rate
0.05, 31 leaves. Holding it fixed means the gain is the features and not a nonlinearity the
baseline could have captured anyway.

**Walk-forward by session** on the maintained store, `ES-2026-04` and `ES-2026-05`. 41 sessions,
14-session rolling train, 27 scored. 50,000 rows a session.

**Trailing windows bounded by event index, not timestamp.** 18.8% of timestamps are tied, so a
timestamp-bounded window admits same-nanosecond events from later in the stream. The index-bounded
version agrees with a brute-force sum to 3e-16.

**Ladder and target built on the full event path before subsampling**, so no window is ever
truncated by the row cap.

**Forward target rebuilt from the raw mid path** rather than read from the store's `fwd_*`
columns, which keeps the target independent of their contents. That matters given what those
columns turned out to contain.

**Filters**, each for a measured reason rather than a guess. Rows within 5 seconds of the open
dropped, spread capped at 4 ticks, receive-minus-event latency capped at 1 second.

## Results

| block | 1s | 5s | 10s | 30s | joint | t | Holm p | sessions up |
|---|---|---|---|---|---|---|---|---|
| baseline R2 | 0.2391 | 0.3785 | 0.6006 | 0.7308 | | | | |
| **2min and 10min** | +0.0142 | +0.0302 | +0.0386 | +0.0652 | **+0.0370** | 10.84 | 1.2e-10 | 27/27 |
| 2min alone | | | | | +0.0334 | 10.78 | | 27/27 |
| 10min alone | | | | | +0.0270 | 8.81 | | |
| time of day, control | -0.0017 | -0.0022 | -0.0006 | +0.0002 | -0.0011 | -0.16 | 0.87 | 20/27 |

The gain grows with horizon, which is what a longer trailing window should do. At 30 seconds it is
+0.0652 on a base of 0.7308, a 9% relative improvement.

For scale, the whole 63-feature flow block is worth +0.060 at 1 second over HAR. Two extra rungs
add +0.0142 at 1 second on top of it.

## Why it works

Ten seconds of trading is a small sample and it answers a narrow question. It says what just
happened. It does not say what kind of session this is.

Two minutes says which regime the market sits in. Those are different pieces of information and a
forecaster wants both. The store carried the first without the second.

The mechanism shows up directly in the linear test below. A tree can partly rebuild a long window
by combining short ones, which is why the tree gain looks modest. A linear model cannot, and its
gain is four times larger.

## Six ways this could be wrong

Each of these was a real worry and each has a check.

**It could be the framework rewarding extra columns.** The time-of-day block adds four columns and
returns t of -0.16 on 20 of 27 sessions. Adding columns does not help by itself.

**It could be leakage.** The windows are strictly backward and index-bounded, and the target is
rebuilt from the raw mid path rather than taken from the store. Worth stressing because a large
part of the store is forward-looking and three families are named as though they are not.

**It could depend on how it was measured.** Three settings, being two subsample densities and two
opening filters, agree to within 0.001. Extending the opening filter from 5 seconds to 5 minutes
moves the result from +0.0370 to +0.0381.

**It could be one dataset.** It replicates on 430 sessions of 1-second data by the opposite route.
There the baseline ladder already runs to 30 minutes, and against that baseline the shape
reduction is worth +0.0007. Two datasets with opposite baselines, one answer.

**It could be an artefact of the model.** Putting the same two rungs into a plain ridge on HAR
moves 30-second R2 from 0.3463 to 0.6625, a gain of +0.3162 on 27 of 27. The tree gains +0.0907 on
the same sessions. The finding holds in both, and holds harder in the simpler model.

**It could be one of many rungs, with the real answer somewhere else.** Six further extensions of
the same ladder were scored over HAR plus flow plus the two rungs. Jump and continuous split,
downside and upside split, realized quarticity in the HAR-Q form, event intensity, and extra rungs
at 30s, 60s, 300s and 1800s. Best of the six is +0.0036 and none survives Holm. This is a stopping
point rather than the first of a list.

One more check that was not planned. Ranking all 69 columns by permutation importance on training
data puts `rv_120s` and `rv_600s` **second and third**, behind only `realized_vol_10s`. That
reaches the same conclusion without using the incremental tests at all.

## Two things that did not work, for contrast

Both were built before the plain column and both looked strong.

A reduction of the ladder to level, slope and curvature gained +0.0249 against the baseline. A
split of observed variance into real movement and bid-ask flicker using MSP gained +0.0321.

Scored against the two raw rungs instead of against the baseline, the shape block returns t of
-0.50 and the noise block t of +0.14. Both were indirect routes to the same information, and the
information is trailing volatility beyond 10 seconds.

That is the reason the bar in this note is what it is. Beating the baseline established nothing.

## What it is worth

In execution terms rather than R2. Scheduling into the forecast-calm third of the session cuts the
volatility traded through by 36.6% using the existing block, and 37.8% with the two rungs added.
The marginal contribution is a further **1.75% cut, range 1.33 to 2.17%, on 19 of 19 folds**.

Timing risk scales with volatility traded through, so that is 1.75% off the timing-risk component
of implementation shortfall. Against the roughly 0.8 basis points a window the whole scheduling
decision is worth, one column is on the order of 0.04 basis points a window.

Small, and it arrives from a column that costs nothing to carry.

## What to add

One column. `realized_vol_120s`, trailing realized volatility over 120 seconds, computed the same
way as the existing rungs and on the same event grid.

`realized_vol_600s` is optional and adds +0.0036 over the 2-minute rung alone.

Nothing else. The six extensions above are the search, and they came back empty.

## Limits

27 scored sessions across two months of one year, ESM6 only. It survives every variation in how it
was measured and it has never been tested on a period outside the one that produced it. The store
holds April and May, so this unblocks as soon as June is added. That is the honest gap and it is
the only one that matters.

## Reproducing

```
uv run python scripts/vol_shape_shared.py      # the headline test
uv run python scripts/vol_ladder_next.py       # the six further extensions
uv run python scripts/vol_deployable.py        # the linear check and the top-k arms
uv run python scripts/exec_value_wide.py       # the execution translation
uv run python scripts/vol_shape_1s.py --replicate   # the 430-session replication
```
