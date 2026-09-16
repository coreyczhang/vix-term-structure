# Vol ladder

The desk keeps a shared store of order-book measurements that feed a short-horizon forecasting
model. Among them is a set of trailing realized-volatility windows called the HAR ladder. It has
four rungs and the longest covers 10 seconds.

My proposal is to add a fifth rung at 2 minutes. It is worth +0.0334 out-of-sample R2 over the
67-feature block I built, and it helped on 27 of 27 scored sessions.

## What is being predicted

Three targets appear in this note. They answer different questions and the numbers are not
comparable across them.

| target | question | measures |
|---|---|---|
| forward realized volatility | how much movement is coming | total distance travelled in the window |
| absolute mid change | how far from here the price ends up | net displacement, sign removed |
| signed mid change | where the price ends up | net displacement, sign kept |

Horizons come in two units. Wall-clock seconds, which suit a measurement built from a time window.
And events, which the desk's other feature work uses because book imbalance updates per message.

## Setup and testing

The baseline is the HAR ladder plus the 63-feature order-flow block I adopted in August, so 67
features. A feature that beats the ladder alone but loses to the ladder plus flow is already
covered by something in production.

The model stays the same on both arms, so any gain comes from the features alone.

- Store: `ES-2026-04` and `ES-2026-05`, ESM6, 41 sessions.
- Split: rolling 14-session train, step 2, giving 27 scored sessions.
- Rows: 50,000 a session, out of 5.8 to 9.0 million.
- Model: HistGradientBoostingRegressor, 200 iterations, lr 0.05, 31 leaves.
- Target: forward log realized volatility at 1s, 5s, 10s and 30s, rebuilt from the raw mid path.
- Windows: bounded by event index rather than timestamp. 18.8% of timestamps are tied.
- Filters: first 5s after the open dropped. Spread at most 4 ticks. Latency at most 1s.

## Results

Target is forward realized volatility. Horizons in seconds.

| block | 1s | 5s | 10s | 30s | joint | t | sessions up |
|---|---|---|---|---|---|---|---|
| baseline R2 | 0.2391 | 0.3785 | 0.6006 | 0.7308 | | | |
| 2min + 10min | +0.0142 | +0.0302 | +0.0386 | +0.0652 | **+0.0370** | 10.84 | **27/27** |
| 2min alone | | | | | +0.0334 | 10.78 | **27/27** |
| 10min alone | | | | | +0.0270 | 8.81 | |
| time of day, control | -0.0017 | -0.0022 | -0.0006 | +0.0002 | -0.0011 | -0.16 | 20/27 |

The `joint` column averages the four horizons.

The gain grows the further ahead you forecast, which is what a longer window should do. The bottom
row is four columns that should do nothing, and it lands at zero.

For scale, the whole 63-feature flow block is worth +0.060 at 1s over the ladder alone.

## Checks

- **Column count earns nothing on its own.** The control adds four columns for t of -0.16.
- **No forward information.** Windows look strictly backward and are bounded by event index. The
  target comes from the raw mid path rather than the store. Agrees with a brute-force sum to
  3e-16.
- **Measurement choices leave it alone.** Two subsample densities by two opening filters agree
  within 0.001. Stretching the opening filter from 5s to 5min moves +0.0370 to +0.0381.
- **A second dataset agrees.** 430 sessions of 1-second data reach the same conclusion from a
  ladder that already runs to 30 minutes.
- **It survives a linear model.** Ridge on the ladder takes 30s R2 from 0.3463 to 0.6625, so
  +0.3162 on 27 of 27, against +0.0907 for the tree. A tree can partly rebuild a long window from
  short ones. A linear model has no such route and needs the column more.
- **The search is finished.** Six further extensions of the same ladder return a best of +0.0036
  and none survives the correction for testing six things at once.
- **An independent ranking agrees.** Permutation importance over all 69 columns places `rv_120s`
  second and `rv_600s` third.

## In production

Schedule trading into the third of the session the forecast calls calm. 20 sessions, 19 folds.

| scheduler | volatility traded through | against uniform |
|---|---|---|
| uniform | 2.769e-04 | |
| ladder | 1.767e-04 | -35.5% |
| ladder + flow | 1.742e-04 | -36.6% |
| ladder + flow + 2 columns | 1.711e-04 | -37.8% |

The columns add a further 1.75%, range 1.33 to 2.17%, on 19 of 19 folds. The whole scheduling
decision is worth roughly 0.8 basis points a window, which puts one column at a few hundredths of
a basis point.

## Across forecast horizons

Same target as the Results section, extended to 300 seconds. 205 ES sessions, 185 scored.

| horizon | ladder | ladder + rungs | gain | sessions up |
|---|---|---|---|---|
| 1s | 0.5054 | 0.4911 | **-0.0142** | 38/185 |
| 5s | 0.2542 | 0.3108 | +0.0567 | 185/185 |
| 10s | 0.2528 | 0.3665 | +0.1137 | 184/185 |
| 30s | 0.4211 | 0.6650 | +0.2439 | 183/185 |
| 60s | 0.4991 | 0.7697 | +0.2706 | 185/185 |
| 120s | 0.4953 | 0.7928 | +0.2974 | 185/185 |
| 300s | 0.4764 | 0.7930 | +0.3166 | 185/185 |

The gain keeps climbing to 300 seconds.

The 1-second row costs something. On this dataset the shortest rung is itself 1 second, which is
also the target, so a longer window dilutes it. The store's ladder starts at 10 milliseconds and
avoids that. **The column earns its place from about 5 seconds upward**, and that fact decides how
to read the next section.

## Midpoint moves on the four contracts

Target changes here. Mid change rather than realized volatility, and horizons in events rather
than seconds, matching the convention the desk's other feature work uses. Data is the order-book
capture read in raw form, scored with least squares.

### Against a signed move the ladder returns zero

Every rung reports R2 of 0.0000 on every contract at every horizon.

A trailing volatility column squares its price changes, and squaring erases direction. The column
returns the same value whether the last two minutes were a steady climb or a steady fall. A
sign-blind number set against a signed target gives zero on any data with any model.

The desk's book features predict direction. This one predicts size. They belong on different
targets. For scale, `bid_depth_concession_bps_3` reaches R2 0.027 at h=1 on the target this one
scores zero on.

### Against an absolute move, one column alone

![R2 of rv_120s alone, by horizon and contract](ladder_alone.svg)

| contract | h=1 | h=10 | h=50 | h=100 | h=200 |
|---|---|---|---|---|---|
| ES | 0.0012 | 0.0041 | 0.0049 | 0.0057 | 0.0064 |
| NQ | 0.0025 | 0.0078 | 0.0104 | 0.0115 | 0.0109 |
| RTY | 0.0008 | 0.0026 | 0.0025 | 0.0024 | 0.0019 |

NQ is the strongest throughout and keeps rising to h=100. ES rises more slowly and is still
rising at h=200. RTY peaks around h=20 and falls away.

One column carries roughly 16% of the four-rung ladder on RTY, 20% on ES and 48% on NQ at h=100.
Added on top of the ladder it contributes +0.0000 at short horizons, reaching +0.0017 on ES and
+0.0019 on RTY by h=200.

The second row of labels on the chart is the point of the next section. Every horizon in this grid
spans less than a second.

### Why those numbers are small

Event horizons span very little clock time. Measured on one ESM6 session of 9.8 million rows:

| h events | median | 10th pct | 90th pct |
|---|---|---|---|
| 10 | 0.011s | 0.000s | 0.164s |
| 100 | 0.275s | 0.041s | 2.078s |
| 200 | 0.581s | 0.141s | 4.475s |

**The longest horizon in this grid is a median of 0.58 seconds, and the whole grid falls under one
second.** The horizon sweep above shows the column is negative at 1 second and turns positive from
about 5. So the grid sits entirely inside the range where the column was already shown to be
useless. These numbers measure a 2-minute window asked about the next half second.

Two smaller reasons compound it. About 97% of raw capture rows carry an unchanged midpoint, so one
event forward is almost always a zero move. And least squares cannot use the part of the column
that fails to overlap `rv_10s`, while a tree can.

### On whether the column is a substitute

At sub-second horizons it correlates +0.71 to +0.79 with `rv_10s`, and least squares treats that
overlap as substitution.

The +0.0334 is measured over a baseline that already contains `realized_vol_10s`. A substitute
would have been absorbed there rather than adding +0.0652 at 30 seconds on 27 of 27 sessions. A
correlation of 0.79 leaves 38% of the variance unshared, and the incremental test measures whether
that share carries anything. Past five seconds it does.

| forecast target | does the column help |
|---|---|
| movement over 5 to 300 seconds | yes, +0.0334 over the full adopted block |
| sub-second size | barely, close to a substitute |
| sub-second direction | no, by construction |

A desk forecasting sub-second direction should leave this column alone.

### Coverage

ES, NQ and RTY are in, 5 to 6 sessions each from the staged copies. YM sits on the capture and is
not staged locally, so it remains to run.

## Caveats

**A longer window holds a bad print for longer.** A dislocated price at the open sits in the
10-second column for 10 seconds of rows and in the 2-minute column for 120. The first 120 seconds
are 1.28% of session rows against about 0.1% for the first 10, so the new column spreads that
contamination over roughly twelve times as many rows. Everything above runs on a path with the
first 5 seconds dropped. **The column should ship alongside the price-definition fix.**

**The window is still filling at the start of a session.** Between 08:30 and 08:32 it covers a
growing stretch rather than a full 2 minutes, affecting 1.2 to 1.3% of rows and 1.3 to 2.2% of
session variance.

**Each session starts fresh.** The window resets at 08:30 with no carry from the day before.

**Live computation needs more state.** A 2-minute window at packet rate holds 40,000 to 100,000
events against a few thousand for 10 seconds, which comes to a few hundred kilobytes.

**The t-statistics are generous.** Sessions scored back to back share 12 of their 14 training
sessions. The test treats them as independent, so both t and the 27 of 27 count run high.

**The linear number flatters the column.** Ridge on the ladder alone reaches only 0.3463 at 30
seconds, because every rung there covers 10 seconds or less. Part of the +0.3162 measures that
weak starting point rather than the column.

## Limits

- 27 scored sessions, two months of one year, ESM6 only, and a single contract with no roll.
- Tested only inside the period that produced it. The store holds April and May, so this unblocks
  when June lands.
- Results hold at 20,000 rows a session as well as 50,000.
- The multiple-testing correction applies within each script rather than across every block I
  tested.
- I grouped and tested 85 of the store's 524 columns, so a finished search means finished within
  the volatility ladder rather than across the store.
