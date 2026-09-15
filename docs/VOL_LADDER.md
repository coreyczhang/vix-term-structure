# Vol ladder

The desk keeps a shared store of order-book measurements that feed a short-horizon forecasting
model. Among them is a set of trailing realized-volatility windows called the HAR ladder. It has
four rungs and the longest covers 10 seconds.

My proposal is to add a fifth rung at 2 minutes. It is worth +0.0334 out-of-sample R2 over the
67-feature block I built, and a 10-minute rung takes that to +0.0370.

## Setup and testing

The baseline is the HAR ladder plus the 63-feature order-flow block I adopted in August, so 67
features in total. A feature that beats the ladder alone but loses to the ladder plus flow is
already covered by something in production.

The model stays the same on both arms. Any gain therefore comes from the features alone.

- Store: `ES-2026-04` and `ES-2026-05`, ESM6, 41 sessions.
- Split: rolling 14-session train, step 2, giving 27 scored sessions.
- Rows: 50,000 a session, out of 5.8 to 9.0 million.
- Model: HistGradientBoostingRegressor, 200 iterations, lr 0.05, 31 leaves.
- Target: forward log realized volatility at 1s, 5s, 10s and 30s, rebuilt from the raw mid path.
- Windows: bounded by event index rather than timestamp. 18.8% of timestamps are tied.
- Filters: first 5s after the open dropped. Spread at most 4 ticks. Latency at most 1s.

## Results

| block | 1s | 5s | 10s | 30s | joint | t | sessions positive |
|---|---|---|---|---|---|---|---|
| baseline R2 | 0.2391 | 0.3785 | 0.6006 | 0.7308 | | | |
| 2min + 10min | +0.0142 | +0.0302 | +0.0386 | +0.0652 | **+0.0370** | 10.84 | **27/27** |
| 2min alone | | | | | +0.0334 | 10.78 | **27/27** |
| 10min alone | | | | | +0.0270 | 8.81 | |
| time of day (control) | -0.0017 | -0.0022 | -0.0006 | +0.0002 | -0.0011 | -0.16 | 20/27 |

The `joint` column averages the four horizons.

The gain grows the further ahead you forecast, which is what a longer window should do. The bottom
row is a control of four columns and it lands at zero.

For scale, the whole 63-feature flow block is worth +0.060 at 1s over the ladder alone.

## Checks

- Column count alone earns nothing. The time-of-day control adds four columns and returns t of
  -0.16 on 20 of 27 sessions.
- The windows look strictly backward and are bounded by event index. The target comes from the raw
  mid path rather than the store. The implementation agrees with a brute-force sum to 3e-16.
- Measurement choices leave it alone. Two subsample densities by two opening filters agree within
  0.001. Stretching the opening filter from 5s to 5min moves +0.0370 to +0.0381.
- A second dataset agrees. 430 sessions of 1-second data reach the same conclusion. That ladder
  already runs to 30 minutes, and against it the shape reduction is worth +0.0007.
- It survives a linear model. In a plain ridge on the ladder the two columns take 30s R2 from
  0.3463 to 0.6625, so +0.3162 on 27 of 27. The tree gains +0.0907 on the same sessions. A tree
  can partly rebuild a long window out of short ones. A linear model has no such route and needs
  the column more.
- The search is finished. I tested six further extensions over the ladder plus flow plus the two
  columns. Best is +0.0036 and none survives the correction for testing six things at once. They
  are the jump and continuous split, the downside and upside split, realized quarticity, event
  intensity, and windows at 30s, 60s, 300s and 1800s.
- An independent ranking agrees. Permutation importance over all 69 columns places `rv_120s`
  second and `rv_600s` third, behind only `realized_vol_10s`.

## In production

I put the columns through the execution framework. The rule is to schedule trading into the third
of the session the forecast calls calm. 20 sessions, 19 folds, 10s horizon.

| scheduler | vol traded through | vs uniform |
|---|---|---|
| uniform | 2.769e-04 | |
| ladder | 1.767e-04 | -35.5% |
| ladder + flow | 1.742e-04 | -36.6% |
| ladder + flow + 2 columns | 1.711e-04 | -37.8% |

The two columns add a further 1.75% cut, range 1.33 to 2.17%, on 19 of 19 folds.

Timing risk scales with the volatility you trade through. The whole scheduling decision is worth
roughly 0.8 basis points a window, which puts one column at a few hundredths of a basis point.

## Across forecast horizons

The test above stops at 30 seconds with the gain still growing. This one runs to 300 seconds on
1-second data, 205 ES sessions, 185 scored.

| horizon | ladder | ladder + rungs | gain | sessions up |
|---|---|---|---|---|
| 1s | 0.5054 | 0.4911 | -0.0142 | 38/185 |
| 5s | 0.2542 | 0.3108 | +0.0567 | 185/185 |
| 10s | 0.2528 | 0.3665 | +0.1137 | 184/185 |
| 30s | 0.4211 | 0.6650 | +0.2439 | 183/185 |
| 60s | 0.4991 | 0.7697 | +0.2706 | 185/185 |
| 120s | 0.4953 | 0.7928 | +0.2974 | 185/185 |
| 300s | 0.4764 | 0.7930 | +0.3166 | 185/185 |

The gain keeps climbing all the way to 300 seconds.

The 1-second row is negative and it is new. The rungs cost something there, helping on only 38 of
185 sessions. The earlier test reported +0.0142 at the same horizon because its ladder starts at
10 milliseconds while this one starts at 1 second. On 1-second data the shortest rung is itself
the 1-second target, so a long window dilutes it. **The column earns its place from about 5
seconds upward.**

Against a midpoint-move target the gain peaks near 120 seconds and falls at 300. The two targets
part company at the long end.

VX was run alongside. Everything is harder there, with R2 an order of magnitude lower, and the
short ladder turns negative past 30 seconds while a single 2-minute column stays positive.

## Small midpoint moves, on the contracts we trade

The sections above forecast realized volatility over a wall-clock window. The question this
section answers is narrower and closer to what the desk acts on. Can a single column predict how
far the midpoint moves over the next few events, on each of the four contracts.

The data is the order-book capture, read in its raw form. Horizons are counted in events, at 1, 3,
5, 10, 20, 50, 100 and 200, matching the existing feature runs. The model is ordinary least
squares. Two targets appear, and the distinction decides how to read everything below.

    signed    log(mid at i+h) - log(mid at i).   Which way the price goes.
    absolute  the same quantity without its sign. How far the price goes.

### Against a signed move the ladder returns zero

Every rung reports R2 of 0.0000 on every contract and every horizon.

This follows from the construction. A trailing volatility column squares its price changes, so it
returns the same value whether the last two minutes were a steady climb or a steady fall. A
sign-blind number set against a signed target gives zero on any data with any model.

The book features in the existing runs predict direction. This one predicts size. They belong on
different targets. For scale, `bid_depth_concession_bps_3` reaches R2 0.027 at h=1 on the target
this one scores zero on.

### Against an absolute move, one column on its own

R2 for `rv_120s` alone, with no other feature present.

| contract | h=1 | h=5 | h=10 | h=20 | h=50 | h=100 | h=200 |
|---|---|---|---|---|---|---|---|
| ES | 0.0012 | 0.0038 | 0.0041 | 0.0045 | 0.0049 | 0.0057 | 0.0064 |
| NQ | 0.0025 | 0.0061 | 0.0078 | 0.0079 | 0.0104 | 0.0115 | 0.0109 |
| RTY | 0.0008 | 0.0023 | 0.0026 | 0.0029 | 0.0025 | 0.0024 | 0.0019 |

One column carries roughly 16% of the four-rung ladder on RTY, 20% on ES and 48% on NQ, taken at
h=100. It rises with horizon on ES and NQ and peaks near h=20 on RTY.

### What it adds on top of the ladder

| contract | h=1 | h=5 | h=10 | h=20 | h=50 | h=100 | h=200 |
|---|---|---|---|---|---|---|---|
| ES | +0.0000 | +0.0000 | +0.0000 | +0.0000 | +0.0003 | +0.0009 | +0.0017 |
| NQ | +0.0002 | +0.0003 | +0.0003 | +0.0003 | +0.0004 | +0.0003 | +0.0002 |
| RTY | +0.0000 | +0.0000 | +0.0001 | +0.0003 | +0.0010 | +0.0014 | +0.0019 |

The pattern holds across all three. The column adds almost nothing at short horizons and reaches
+0.0017 to +0.0019 by h=200 on ES and RTY.

### How long an event horizon actually is

The horizons above are counted in events rather than seconds, which is the convention the existing
feature runs use. Measured on one ESM6 session of 9.8 million book rows, that convention spans very
little clock time.

| h events | median | 10th pct | 90th pct |
|---|---|---|---|
| 1 | 0.000s | 0.000s | 0.010s |
| 10 | 0.011s | 0.000s | 0.164s |
| 100 | 0.275s | 0.041s | 2.078s |
| 200 | 0.581s | 0.141s | 4.475s |
| 1000 | 3.129s | 1.146s | 24.549s |

The longest horizon in the grid sits at a median of 0.58 seconds, and the whole grid from h=1 to
h=200 falls under one second.

The horizon sweep earlier in this note already located where the column works. The gain is -0.0142
at one second and turns positive from about five seconds up. **So the event grid sits entirely
inside the range where the column was already shown to be useless**, two orders of magnitude below
where it starts to help. The small numbers above measure a 2-minute window asked about the next
half second.

Event horizons also vary in length with activity. At h=100 the span runs from 0.04 seconds to 2.1
seconds, a 51-fold range. I checked whether that conflates market pace with volatility and it
mostly does not. Correlation between seconds elapsed and the move over those events is +0.07 at
h=100 and +0.13 at h=200.

**Which unit is right depends on the feature.** A trailing volatility window is a clock-time
object, and execution decisions happen in clock time, so seconds suit it. Book imbalance and depth
update per message and decay per message, so events suit them. Both conventions are correct for
what they were built for.

### On whether the column is simply a substitute

Inside a linear model at sub-second horizons the column correlates +0.71 to +0.79 with `rv_10s`,
and that overlap amounts to substitution. The numbers above reflect it.

**The +0.0334 is measured over a baseline that already contains `realized_vol_10s`.** The 67
features are the four HAR rungs plus 63 flow columns, and the 10-second rung is among them. A
substitute would have been absorbed by that baseline rather than adding +0.0652 at the 30-second
horizon on 27 of 27 sessions. A correlation of 0.79 leaves 38% of the variance unshared, and the
incremental test measures whether that share carries anything. Past five seconds it does.

So the answer depends on the horizon being forecast.

| forecast target | does the column help |
|---|---|
| movement over 5 to 300 seconds | yes, +0.0334 over the full adopted block |
| sub-second magnitude | barely, close to a substitute for `rv_10s` |
| sub-second direction | no, and by construction |

A desk forecasting sub-second direction should leave this column alone. That is worth saying
plainly rather than arguing around.

### Why the numbers here sit below the +0.0334

Horizon mismatch is the main reason and it is covered above. Two smaller ones compound it.

About 97% of raw capture rows carry an unchanged midpoint, so one event forward is almost always a
zero move and there is little to predict at short horizons.

And least squares cannot use the part of the column that does not overlap `rv_10s`, while a tree
is free to bend and can.

### Coverage

ES, NQ and RTY, 5 to 6 sessions each from the staged copies. YM sits on the capture and is not
staged locally, so it remains to run. The script reads the capture directly and takes the path as
an argument, so the fourth contract is one command.

## Caveats

A longer window holds a bad print for longer. A dislocated price at the open sits in the 10-second
column for 10 seconds of rows. It sits in the 2-minute column for 120. The first 120 seconds are
1.28% of session rows against about 0.1% for the first 10 seconds. So the new column would spread
that contamination over roughly twelve times as many rows. Everything above runs on a path with
the first 5 seconds dropped.

The window is still filling at the start of a session. Between 08:30 and 08:32 it covers a growing
stretch rather than a full 2 minutes. That affects 1.2 to 1.3% of rows and 1.3 to 2.2% of session
variance. For the 10-minute window it reaches about 4.6% of rows.

Each session starts fresh. The window resets at 08:30 with no carry from the day before.

Live computation needs more state. A 2-minute window at packet rate holds 40,000 to 100,000 events
against a few thousand for 10 seconds, which comes to a few hundred kilobytes.

The t-statistics are generous. Sessions I score back to back share 12 of their 14 training
sessions. The test treats them as independent, so both t and the 27 of 27 count run high.

The linear number flatters the column. Ridge on the ladder alone reaches only 0.3463 at 30
seconds, because every rung there covers 10 seconds or less. Part of the +0.3162 measures that
weak starting point rather than the column.

## Limits

- 27 scored sessions, two months of one year, ESM6 only, and a single contract with no roll.
- Tested only inside the period that produced it. The store holds April and May, so this unblocks
  when June lands.
- Results hold at 20,000 rows a session as well as 50,000.
- The multiple-testing correction applies within each script rather than across every block I
  tested.
