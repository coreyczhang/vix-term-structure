# Vol ladder

The store's HAR ladder runs `realized_vol_10ms`, `100ms`, `1s`, `10s` and stops. My proposal is to
add a trailing 2-minute window.

Over the full adopted block that is worth **+0.0334 out-of-sample R2**, confirmed on **27 of 27**
scored sessions at t of 10.78. Adding a 10-minute rung as well takes it to +0.0370. In practice
this is one column.

## Method

The maintained store, `ES-2026-04` and `ES-2026-05`, ESM6, 41 sessions. Walk-forward by session
on a 14-session rolling training window stepped 2 sessions, giving 27 scored sessions at 50,000
rows each.

**Baseline is HAR plus the adopted 63-feature flow block, 67 features.** A feature that beats HAR
alone but not HAR plus flow is already proxied by production. Scoring against HAR alone would
return a larger number and a weaker claim.

**Model class held fixed on both arms.** HistGradientBoostingRegressor, 200 iterations, learning
rate 0.05, 31 leaves. The gain is therefore attributable to the features rather than to
nonlinearity the baseline could have captured.

**Trailing windows bounded by event index rather than timestamp.** 18.8% of timestamps are tied,
and a timestamp-bounded window admits same-nanosecond events from later in the stream. The
index-bounded implementation agrees with a brute-force sum to 3e-16.

**Ladder and target built on the full event path before subsampling**, so the row cap never
truncates a window.

**Forward target rebuilt from the raw mid path** rather than read from the store's `fwd_*`
columns, keeping the target independent of their contents.

**Filters.** Rows within 5 seconds of the open dropped, spread capped at 4 ticks, receive minus
event latency capped at 1 second. Each addresses a measured defect documented in `HFT_REPORT.md`.

## Results

| block | 1s | 5s | 10s | 30s | joint | t | Holm p | sessions up |
|---|---|---|---|---|---|---|---|---|
| baseline R2 | 0.2391 | 0.3785 | 0.6006 | 0.7308 | | | | |
| **2min and 10min** | +0.0142 | +0.0302 | +0.0386 | +0.0652 | **+0.0370** | 10.84 | 1.2e-10 | 27/27 |
| 2min alone | | | | | +0.0334 | 10.78 | | 27/27 |
| 10min alone | | | | | +0.0270 | 8.81 | | |
| time of day, control | -0.0017 | -0.0022 | -0.0006 | +0.0002 | -0.0011 | -0.16 | 0.87 | 20/27 |

The gain rises with horizon, from +0.0142 at 1 second to +0.0652 at 30 seconds on a base of
0.7308, a 9% relative improvement. The 63-feature flow block is worth +0.060 at 1 second over HAR,
against +0.0142 for two rungs on top of it.

## Mechanism

A 10-second window measures what has just occurred. A 2-minute window measures which regime the
session is in. Both are informative and the store carries only the first.

The linear test below isolates the mechanism. A tree partially reconstructs a long window by
interacting short ones, which bounds its gain. A linear model cannot, and its gain is four times
larger.

## Validation

**Column count.** The time-of-day control adds four columns for t of -0.16 on 20 of 27 sessions.
The framework does not reward column count.

**Leakage.** Windows are strictly backward and index-bounded. The target is rebuilt from the raw
mid path. 143 of 311 columns in a comparable extract are forward-looking and three families are
named as though they are not, so this check is load-bearing.

**Measurement choices.** Two subsample densities and two opening filters agree to within 0.001.
Extending the opening filter from 5 seconds to 5 minutes moves the result from +0.0370 to +0.0381.

**Second dataset.** 430 sessions of 1-second data replicate the conclusion from the opposite
baseline, whose ladder already runs to 30 minutes. Against that baseline the shape reduction is
worth +0.0007.

**Model class.** Adding the two rungs to a ridge on HAR moves 30-second R2 from 0.3463 to 0.6625,
a gain of +0.3162 on 27 of 27. The tree gains +0.0907 on the same sessions.

**Search completeness.** Six further extensions of the same ladder, scored over HAR plus flow plus
the two rungs, return a best gain of +0.0036 and none survives Holm. The six are the jump and
continuous split, the downside and upside split, realized quarticity in the HAR-Q form, event
intensity, and extra rungs at 30s, 60s, 300s and 1800s.

**Independent ranking.** Permutation importance over all 69 columns, computed on training data
only, places `rv_120s` and `rv_600s` second and third behind `realized_vol_10s`.

## Substitution tests

Two constructions preceded the plain column and both cleared the baseline. A reduction of the
ladder to level, slope and curvature gained +0.0249. A split of observed variance into real
movement and bid-ask flicker using MSP gained +0.0321 at t of 11.54.

Scored against the two raw rungs rather than the baseline, the shape block returns t of -0.50 and
the noise block t of +0.14. Both were indirect routes to trailing volatility beyond 10 seconds.

This is why the baseline in this note includes the full flow block. Clearing the weaker bar
established nothing.

## Economic value

Scheduling into the forecast-calm third of the session cuts the volatility traded through by 36.6%
using the existing block and 37.8% with the two rungs. The marginal contribution is a further
**1.75% cut, range 1.33 to 2.17%, on 19 of 19 folds**.

Timing risk scales with volatility traded through, so this is 1.75% off the timing-risk component
of implementation shortfall. Against roughly 0.8 basis points a window for the whole scheduling
decision, one column is on the order of 0.04 basis points a window.

## Implementation

Add `realized_vol_120s`, trailing realized volatility over 120 seconds, on the same event grid and
by the same construction as the existing rungs. `realized_vol_600s` is optional and adds +0.0036
over the 2-minute rung alone. No further rungs are indicated.

## Caveats

**A longer window retains a bad print for longer.** A dislocated print at 08:30:00.001 sits inside
`realized_vol_10s` for 10 seconds of subsequent rows and inside `realized_vol_120s` for 120
seconds. On 2026-04-01 the first 120 seconds hold 1.28% of session rows against roughly 0.1% for
the first 10 seconds, so the new column propagates the contamination across about twelve times as
many rows. Every result above comes from a path with the first 5 seconds already dropped. Computed
on the raw mid path, the new column would be more contaminated than the ones it joins. The column
and the price-definition fix in `HFT_REPORT.md` should ship together.

**The window is partial at the start of each session.** `trailing_rv` returns a partial-window
value once two events are present, so between 08:30 and 08:32 `rv_120s` is a growing window rather
than a 2-minute one. The first 120 seconds are 1.2 to 1.3% of rows and 1.3 to 2.2% of session
variance across sessions checked. The first 600 seconds are about 4.6% of rows.

**There is no overnight carry.** The window resets at the session boundary. A literal 2-minute
window at 08:30 would reach into the pre-open. This is a definitional choice and should be made
deliberately.

**Live computation requires more state.** A 2-minute window at packet rate holds roughly 40,000 to
100,000 events against a few thousand for the 10-second window, or a few hundred kilobytes.

**Stated significance is optimistic.** Consecutive scored sessions share 12 of their 14 training
sessions, so the 27 per-session gains are not independent. The Diebold-Mariano test treats them as
independent, which inflates t, and 27 of 27 is not 27 independent trials. At t of 10.84 the effect
survives any reasonable correction. The p values should be read as optimistic rather than exact.

**The linear gain overstates the column.** Ridge on HAR alone reaches 0.3463 at 30 seconds, and
that baseline is weak by construction, since every HAR window is 10 seconds or shorter against a
30-second target. Part of the +0.3162 measures the baseline rather than the column. The conclusion
that the result is not a tree artefact is unaffected. The magnitude should not be quoted alone.

## Limitations

27 scored sessions across two months of one year, ESM6 only, and never across a contract roll. The
result survives every variation in how it was measured and has not been tested outside the period
that produced it. The store holds April and May, so this unblocks when June is added.

Scoring runs on 50,000 rows a session against 5.8 to 9.0 million available. Results hold at 20,000
rows, so density is not driving them. Holm correction is applied within each script rather than
across every block tested in the project.

## Reproduction

```
uv run python scripts/vol_shape_shared.py            # headline test
uv run python scripts/vol_ladder_next.py             # six further extensions
uv run python scripts/vol_deployable.py              # linear check and top-k arms
uv run python scripts/exec_value_wide.py             # execution translation
uv run python scripts/vol_shape_1s.py --replicate    # 430-session replication
```
