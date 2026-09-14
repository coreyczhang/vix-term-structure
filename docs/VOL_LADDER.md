# Vol ladder

The store gives the forecaster a set of trailing realized-volatility windows. It has four, and the
longest is 10 seconds.

My proposal is to add one more at 2 minutes. It is worth +0.0334 out-of-sample R2 over the
adopted 67-feature block, and it helped on 27 of 27 scored sessions. A 10-minute window as well
takes it to +0.0370.

## Why a longer window helps

Ten seconds of trading is a small sample. It tells you what just happened. It does not tell you
what kind of session you are in.

Two minutes tells you that. The store had the first and not the second.

## How I tested it

The baseline is HAR plus the adopted 63-feature flow block, so 67 features. Not HAR on its own.
Anything that beats HAR but loses to HAR plus flow is already covered by something in production.

The model is the same on both arms, so the gain is the features and not the model.

- Store: `ES-2026-04` and `ES-2026-05`, ESM6, 41 sessions.
- Split: rolling 14-session train, step 2, giving 27 scored sessions.
- Rows: 50,000 a session, out of 5.8 to 9.0 million.
- Model: HistGradientBoostingRegressor, 200 iterations, lr 0.05, 31 leaves.
- Target: forward log RV at 1s, 5s, 10s and 30s, rebuilt from the raw mid path.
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

The `joint` column is the average of the four horizons.

Two things to read off it. The gain grows the further ahead you forecast, which is what a longer
window should do. And the bottom row is a control of four columns that should do nothing, and does
nothing.

For scale, the whole 63-feature flow block is worth +0.060 at 1s over HAR alone.

## The two versions that failed first

Before the plain column I built two more elaborate things. One compressed the whole ladder into
level, slope and curvature. The other split observed movement into real price change and bid-ask
flicker using MSP.

Both beat the baseline. Then I scored them against the two plain long-horizon columns instead, and
both collapsed.

| block | vs baseline | vs the two plain columns |
|---|---|---|
| shape (level, slope, curvature) | +0.0249, t 8.59 | t -0.50 |
| noise (RV mid minus RV MSP) | +0.0321, t 11.54 | t +0.14 |

Both had been roundabout ways of getting the same information, which is trailing volatility past
10 seconds. This is why my baseline includes the whole flow block. Clearing the easier bar proved
nothing.

## Checks

- Column count does not drive it. The time-of-day control adds four columns and gets t of
  -0.16 on 20 of 27 sessions.
- No leakage. Windows look only backward and are index-bounded. The target is rebuilt from the
  raw mid path rather than read from the store. The implementation agrees with a brute-force sum
  to 3e-16.
- Not sensitive to measurement choices. Two subsample densities by two opening filters agree
  within 0.001. Stretching the opening filter from 5s to 5min moves +0.0370 to +0.0381.
- Holds on a second dataset. 430 sessions of 1-second data give the same conclusion. That
  baseline ladder already runs to 30 minutes, and against it the shape reduction is worth +0.0007.
- Not a tree artefact. In a plain ridge on HAR the two columns take 30s R2 from 0.3463 to
  0.6625, so +0.3162 on 27 of 27. The tree gains +0.0907 on the same sessions. A tree can partly
  rebuild a long window out of short ones. A linear model cannot, so it needs the column more.
- No better rung in this family. I tested six further extensions over HAR plus flow plus the
  two columns. Best is +0.0036 and none survives Holm. They are the jump and continuous split, the
  downside and upside split, realized quarticity, event intensity, and windows at 30s, 60s, 300s
  and 1800s.
- An independent ranking agrees. Permutation importance over all 69 columns ranks `rv_120s`
  second and `rv_600s` third, behind only `realized_vol_10s`.

## What it is worth

R2 is not money, so I put the columns through the execution framework. The rule is to schedule
trading into the third of the session the forecast calls calm. 20 sessions, 19 folds, 10s horizon.

| scheduler | vol traded through | vs uniform |
|---|---|---|
| uniform | 2.769e-04 | |
| HAR | 1.767e-04 | -35.5% |
| HAR + flow | 1.742e-04 | -36.6% |
| HAR + flow + 2 columns | 1.711e-04 | -37.8% |

The two columns add a further 1.75% cut, range 1.33 to 2.17%, on 19 of 19 folds.

Timing risk scales with the volatility you trade through. The whole scheduling decision is worth
about 0.8 basis points a window, so one column is about 0.04 basis points a window.

## What to add

- `realized_vol_120s`, built the same way and on the same event grid as the existing windows.
- `realized_vol_600s` is optional and adds +0.0036.
- Nothing beyond that.
- It should ship alongside the price-definition fix in `HFT_REPORT.md`, for the reason below.

## Caveats

A longer window holds a bad print for longer. A dislocated print at the open sits in the
10-second column for 10 seconds of rows. It sits in the 2-minute column for 120. The first 120
seconds are 1.28% of session rows against about 0.1% for the first 10 seconds. So the new column
would spread that contamination over roughly twelve times as many rows. Everything above is
computed on a path with the first 5 seconds dropped.

The window is not full at the start of a session. Between 08:30 and 08:32 it is a growing
window rather than a 2-minute one. That covers 1.2 to 1.3% of rows and 1.3 to 2.2% of session
variance. For the 10-minute window it is about 4.6% of rows.

Nothing carries over from the previous session. The window resets at 08:30.

It needs more state to run live. A 2-minute window at packet rate holds 40,000 to 100,000
events against a few thousand for 10 seconds. That is a few hundred kilobytes.

My t-statistics are generous. Sessions I score back to back share 12 of their 14 training
sessions. The test assumes they are independent and they are not, so t is overstated. The same
goes for 27 of 27.

The linear number flatters the column. Ridge on HAR alone only reaches 0.3463 at 30 seconds,
and that baseline is weak because every HAR window is 10 seconds or shorter. Part of the +0.3162
measures the baseline rather than the column.

## Limits

- 27 scored sessions, two months of one year, ESM6 only, never across a contract roll.
- Never tested outside the period that produced it. The store holds April and May, so this
  unblocks when June lands.
- Results hold at 20,000 rows a session as well as 50,000.
- Holm is applied within each script rather than across every block I tested.
