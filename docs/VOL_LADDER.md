# Vol ladder

**Adding one column improved the forecast on all 27 sessions I scored.** Not most of them. All of
them.

The store's HAR ladder runs `realized_vol_10ms`, `100ms`, `1s`, `10s` and stops. My proposal is to
add a trailing 2-minute window. It is worth **+0.0334 out-of-sample R2** over the full adopted
block. Adding a 10-minute rung as well takes it to +0.0370. In practice this is one column.

## What I tested it against

The baseline is HAR plus the adopted 63-feature flow block, so 67 features. Not HAR on its own.
Something that beats HAR but loses to HAR plus flow is already covered by something in production,
and testing against the weaker baseline would have given me a bigger number that meant less.

Same model on both sides. HistGradientBoostingRegressor, 200 iterations, learning rate 0.05, 31
leaves. That way the gain is the features and not the model.

41 sessions from the maintained store, `ES-2026-04` and `ES-2026-05`, ESM6. I train on a rolling
14 sessions and score the next 2, which gives 27 scored sessions at 50,000 rows each.

Three things I had to get right.

Trailing windows are bounded by event index, not timestamp. 18.8% of timestamps are tied, so a
timestamp window pulls in same-nanosecond events from later in the stream. I checked the index
version against a brute-force sum and they agree to 3e-16.

The ladder and the target are built on the full event path before subsampling, so the row cap
never cuts a window short.

The forward target is rebuilt from the raw mid path rather than read from the store's `fwd_*`
columns. Given how much of the store turned out to be forward-looking, I did not want to depend on
them.

For filters I drop rows within 5 seconds of the open, cap spread at 4 ticks, and cap receive
minus event latency at 1 second. Each one is for a problem I measured, written up in `HFT_REPORT.md`.

## Results

| block | 1s | 5s | 10s | 30s | joint | t | sessions up |
|---|---|---|---|---|---|---|---|
| baseline R2 | 0.2391 | 0.3785 | 0.6006 | 0.7308 | | | |
| **2min and 10min** | +0.0142 | +0.0302 | +0.0386 | +0.0652 | **+0.0370** | 10.84 | **27/27** |
| 2min alone | | | | | +0.0334 | 10.78 | **27/27** |
| 10min alone | | | | | +0.0270 | 8.81 | |
| time of day, my control | -0.0017 | -0.0022 | -0.0006 | +0.0002 | -0.0011 | -0.16 | 20/27 |

The gain gets bigger the further ahead you forecast, from +0.0142 at 1 second to +0.0652 at 30
seconds. That is what a longer trailing window should do.

For scale, the whole 63-feature flow block is worth +0.060 at 1 second over HAR. Two rungs on top
of it add +0.0142.

## Why it works

Ten seconds of trading is a small sample and it only tells you what just happened. It does not
tell you what kind of session you are in. Two minutes tells you that. The store had the first and
not the second.

You can see the mechanism in the linear test below. A tree can partly fake a long window by
combining short ones, so its gain is small. A linear model cannot, so its gain is four times
bigger.

## Checks I ran

**Is it just adding columns?** My time-of-day control adds four columns and gets t of -0.16 on 20
of 27 sessions. So no.

**Is it leakage?** The windows only look backward and are index-bounded, and the target comes from
the raw mid path. This one mattered, because 143 of 311 columns in a comparable extract look
forward and three families are named as though they do not.

**Does it depend on how I measured it?** Two subsample densities and two opening filters agree to
within 0.001. Stretching the opening filter from 5 seconds to 5 minutes moves it from +0.0370 to
+0.0381.

**Does it hold on other data?** I ran the same question on 430 sessions of 1-second data, where the
baseline ladder already goes out to 30 minutes. Against that baseline the shape reduction is worth
+0.0007. Two datasets with opposite baselines, one answer.

**Is it a tree artefact?** Adding the two rungs to a plain ridge on HAR takes 30-second R2 from
0.3463 to 0.6625, so +0.3162 on 27 of 27. The tree gains +0.0907 on the same sessions.

**Is there a better rung I missed?** I tested six more extensions of the same ladder against HAR
plus flow plus the two rungs. Jump and continuous split, downside and upside split, realized
quarticity, event intensity, and extra rungs at 30s, 60s, 300s and 1800s. Best is +0.0036 and none
survives Holm.

**Does anything else point the same way?** Ranking all 69 columns by permutation importance on
training data puts `rv_120s` and `rv_600s` second and third, behind only `realized_vol_10s`.

## Two things that did not work

I built both of these before the plain column and both beat the baseline.

A reduction of the ladder to level, slope and curvature gained +0.0249. A split of observed
variance into real movement and bid-ask flicker using MSP gained +0.0321 at t of 11.54.

Then I scored them against the two raw rungs instead of against the baseline. The shape block got
t of -0.50 and the noise block t of +0.14. Both were roundabout ways of getting the same thing,
which is trailing volatility past 10 seconds.

That is why my baseline includes the whole flow block. Clearing the easier bar proved nothing.

## What it is worth

In execution terms rather than R2. Scheduling into the forecast-calm third of the session cuts the
volatility traded through by 36.6% with the existing block and 37.8% with the two rungs. So the
rungs add a further **1.75% cut, range 1.33 to 2.17%, on 19 of 19 folds**.

Timing risk scales with the volatility you trade through, so that is 1.75% off the timing-risk
part of implementation shortfall. The whole scheduling decision is worth roughly 0.8 basis points
a window, so one column is on the order of 0.04 basis points a window.

## What to add

`realized_vol_120s`, trailing realized volatility over 120 seconds, on the same event grid and
built the same way as the existing rungs.

`realized_vol_600s` is optional and adds +0.0036 on top. Nothing beyond that.

## Things to watch out for

**A longer window holds a bad print for longer.** This is the one I would worry about. A
dislocated print at 08:30:00.001 stays inside `realized_vol_10s` for 10 seconds of rows and inside
`realized_vol_120s` for 120 seconds. On 2026-04-01 the first 120 seconds are 1.28% of session rows
against about 0.1% for the first 10, so the new column would spread that contamination over
roughly twelve times as many rows. Everything above is computed on a path with the first 5 seconds
already dropped. Built on the raw mid path, the new column would be dirtier than the ones it
joins. It should ship alongside the price fix in `HFT_REPORT.md`.

**The window is not full at the start of a session.** `trailing_rv` returns a partial window once
there are two events, so between 08:30 and 08:32 `rv_120s` is a growing window rather than a
2-minute one. That is 1.2 to 1.3% of rows and 1.3 to 2.2% of session variance on the sessions I
checked. For 600 seconds it is about 4.6% of rows.

**Nothing carries over from the previous session.** The window resets at the boundary. A real
2-minute window at 08:30 would reach back into the pre-open. Someone should decide that on
purpose rather than inherit it from my code.

**It needs more state live.** A 2-minute window at packet rate holds roughly 40,000 to 100,000
events against a few thousand for 10 seconds. That is a few hundred kilobytes, so not a problem,
but it is twelve times the buffer.

**My t-statistics are too generous.** Sessions I score back to back share 12 of their 14 training
sessions, so the 27 gains are not independent. The test treats them as if they are, which makes t
look bigger than it should, and 27 of 27 is not 27 independent coin flips either. At t of 10.84
the result survives any sensible correction, but read the p values as generous.

**The linear number flatters the column.** Ridge on HAR alone only gets to 0.3463 at 30 seconds,
and that baseline is bad on purpose, since every HAR window is 10 seconds or shorter and the
target is 30 seconds out. Some of the +0.3162 is measuring how weak that baseline is. It still
rules out a tree artefact. I would not quote the size on its own.

## What I cannot say yet

27 scored sessions across two months of one year, ESM6 only, and never across a contract roll. It
holds up under every way I measured it and it has never been tested outside the period it came
from. The store only has April and May, so this unblocks as soon as June lands.

I score 50,000 rows a session out of 5.8 to 9.0 million. It holds at 20,000 too, so density is not
driving it. Holm correction is applied inside each script, not across every block I tested all
summer.

## Rerunning it

```
uv run python scripts/vol_shape_shared.py            # the headline test
uv run python scripts/vol_ladder_next.py             # the six further extensions
uv run python scripts/vol_deployable.py              # the linear check and top-k arms
uv run python scripts/exec_value_wide.py             # the execution translation
uv run python scripts/vol_shape_1s.py --replicate    # the 430-session replication
```
