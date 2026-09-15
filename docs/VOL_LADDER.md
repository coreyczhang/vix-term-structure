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

## All four contracts, with a linear model

Everything above uses a gradient-boosted tree on a volatility target. The desk's other feature work
uses ordinary least squares on a signed forward price change, measured in events rather than
seconds. I reran the ladder that way so the numbers sit beside those findings. The data is the
order-book capture, which carries ES, NQ, RTY and YM on matching dates. 24 sessions each, regular
hours only, 40,000 rows a session.

Two results come out. The first governs how to read the second.

### The column predicts size rather than direction

Against a signed price change the ladder is flat on all four contracts. Every univariate
correlation sits inside plus or minus 0.01 and every R2 lands at zero.

This follows from the construction. A trailing volatility measure treats an up move and a down
move alike, so it carries size alone.

The desk's book features predict direction. This one predicts size. They belong on different
targets and they complement each other.

### Against size, one column nearly matches the whole ladder

Absolute forward price change in basis points, out-of-sample R2.

| contract | arm | h=5 | h=20 | h=100 | h=1000 |
|---|---|---|---|---|---|
| ES | ladder | +0.1177 | +0.2302 | +0.4484 | +0.5775 |
| ES | rv120 alone | +0.1034 | +0.2243 | +0.4465 | +0.5758 |
| NQ | ladder | +0.5559 | +0.6324 | +0.6100 | +0.5923 |
| NQ | rv120 alone | +0.5545 | +0.6301 | +0.6061 | +0.5885 |
| RTY | ladder | +0.3528 | +0.5717 | +0.6148 | +0.6151 |
| RTY | rv120 alone | +0.3509 | +0.5695 | +0.6118 | +0.6127 |
| YM | ladder | +0.3979 | +0.5981 | +0.6151 | +0.6134 |
| YM | rv120 alone | +0.3944 | +0.5950 | +0.6107 | +0.6095 |

A single column reaches 97 to 99% of the four-rung ladder on every contract at every horizon past
h=5. ES at h=5 sits at 88%.

### The marginal contribution shrinks in a linear model

| contract | h=5 | h=20 | h=100 | h=1000 |
|---|---|---|---|---|
| ES | +0.0004 | +0.0006 | +0.0005 | +0.0006 |
| NQ | +0.0016 | +0.0019 | +0.0015 | +0.0013 |
| RTY | +0.0014 | +0.0019 | +0.0015 | +0.0016 |
| YM | +0.0002 | +0.0007 | +0.0006 | +0.0005 |

That sits an order of magnitude below the +0.0334 measured on the store. The difference deserves
an explanation.

The column overlaps the ladder it joins. Correlation with `rv_10s` runs +0.709 on RTY to +0.789 on
ES. Inside a linear model that overlap amounts to substitution, which holds the marginal down. The
earlier gain came from a tree on a different target, where the relationship is free to bend.

Both readings hold and they answer different questions. A desk already running four rungs inside
a linear model gains little from a fifth. A desk running one column instead of four, or running a
nonlinear model, gets nearly everything from it.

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
