# Vol ladder

The store's HAR ladder stops at `realized_vol_10s`. My proposal is to add the 2-minute rung. It is
worth +0.0334 out-of-sample R2 over the 67-feature block I made, and a 10-minute rung takes it to
+0.0370.

## Setup and testing

The baseline is HAR plus the adopted 63-feature flow block, so 67 features rather than HAR on its
own. Anything that beats HAR but loses to HAR plus flow is already covered by something in
production.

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

The gain grows the further ahead you forecast, which is what a longer window should do. The bottom
row is a control of four columns, and it does nothing.

For scale, the whole 63-feature flow block is worth +0.060 at 1s over HAR alone.

## Checks

- Column count does not drive it. The time-of-day control adds four columns and gets t of -0.16 on
  20 of 27 sessions.
- No leakage. Windows look only backward and are index-bounded. The target is rebuilt from the raw
  mid path rather than read from the store. The implementation agrees with a brute-force sum to
  3e-16.
- Not sensitive to measurement choices. Two subsample densities by two opening filters agree
  within 0.001. Stretching the opening filter from 5s to 5min moves +0.0370 to +0.0381.
- Holds on a second dataset. 430 sessions of 1-second data give the same conclusion. That baseline
  ladder already runs to 30 minutes, and against it the shape reduction is worth +0.0007.
- Not a tree artefact. In a plain ridge on HAR the two columns take 30s R2 from 0.3463 to 0.6625,
  so +0.3162 on 27 of 27. The tree gains +0.0907 on the same sessions. A tree can partly rebuild a
  long window out of short ones. A linear model cannot, so it needs the column more.
- No better rung in this family. I tested six further extensions over HAR plus flow plus the two
  columns. Best is +0.0036 and none survives Holm. They are the jump and continuous split, the
  downside and upside split, realized quarticity, event intensity, and windows at 30s, 60s, 300s
  and 1800s.
- An independent ranking agrees. Permutation importance over all 69 columns ranks `rv_120s` second
  and `rv_600s` third, behind only `realized_vol_10s`.

## In production

I put the columns through the execution framework. The rule is to schedule trading into the third
of the session the forecast calls calm. 20 sessions, 19 folds, 10s horizon.

| scheduler | vol traded through | vs uniform |
|---|---|---|
| uniform | 2.769e-04 | |
| HAR | 1.767e-04 | -35.5% |
| HAR + flow | 1.742e-04 | -36.6% |
| HAR + flow + 2 columns | 1.711e-04 | -37.8% |

The two columns add a further 1.75% cut, range 1.33 to 2.17%, on 19 of 19 folds.

Timing risk scales with the volatility you trade through. The whole scheduling decision is worth
roughly 0.8 basis points a window, which puts one column at a few hundredths of a basis point.

## Across forecast horizons

The feature-store test stopped at 30 seconds and the gain was still growing, which leaves open
whether it keeps growing or turns over. `har_horizons_multi.py` runs it to 300 seconds on 1-second
BBO, 205 ES sessions, 185 scored.

| horizon | har | har + rungs | gain | sessions up |
|---|---|---|---|---|
| 1s | 0.5054 | 0.4911 | -0.0142 | 38/185 |
| 5s | 0.2542 | 0.3108 | +0.0567 | 185/185 |
| 10s | 0.2528 | 0.3665 | +0.1137 | 184/185 |
| 30s | 0.4211 | 0.6650 | +0.2439 | 183/185 |
| 60s | 0.4991 | 0.7697 | +0.2706 | 185/185 |
| 120s | 0.4953 | 0.7928 | +0.2974 | 185/185 |
| 300s | 0.4764 | 0.7930 | +0.3166 | 185/185 |

It does not turn over on forward volatility. It keeps climbing to 300 seconds.

The 1-second row is negative and it is new. The rungs hurt there, on 38 of 185 sessions. That does
not contradict the +0.0142 measured on the feature store, because the store's ladder starts at 10
milliseconds while this one starts at 1 second. On 1-second data the shortest rung is the
1-second target, so a long window can only dilute it. The column is not useful below about 5
seconds.

On a midpoint-move target rather than a volatility target the gain peaks near 120 seconds and
falls at 300, so the two targets behave differently at the long end.

VX was run alongside. Everything is harder there, with R2 an order of magnitude lower, and the
short ladder goes outright negative past 30 seconds while a single 2-minute column stays positive.

## All four contracts, in the hft-features format

The results above use a gradient-boosted tree on a forward realized-volatility target at
wall-clock horizons. `hft-features` uses OLS on a signed forward log return at event horizons,
scored as R2 against zero. I reran the ladder in that convention so the numbers sit beside the
existing feature findings, on kb2 capture under `tdesauty\kb2_clean`, which carries ES, NQ, RTY
and YM on matching dates. 24 sessions each, RTH only, 40,000 rows a session.

Two things come out, and the first one has to be said before any table is read.

### A volatility column predicts size, not direction

On the signed return, the house target, the ladder does nothing. Every univariate correlation is
inside plus or minus 0.01 and every R2 is zero or slightly negative, on all four contracts. That
is by construction rather than a failure. A trailing volatility measure is symmetric in sign, so
it cannot carry directional information.

The book features in `hft-features` predict direction. This one predicts magnitude. They are
complements, not competitors, and they should not be compared on the same target.

### On magnitude, one column is close to the whole ladder

Absolute forward log return, in basis points. OOS R2 against zero.

| contract | arm | h=5 | h=20 | h=100 | h=1000 |
|---|---|---|---|---|---|
| ES | har | +0.1177 | +0.2302 | +0.4484 | +0.5775 |
| ES | rv120 alone | +0.1034 | +0.2243 | +0.4465 | +0.5758 |
| NQ | har | +0.5559 | +0.6324 | +0.6100 | +0.5923 |
| NQ | rv120 alone | +0.5545 | +0.6301 | +0.6061 | +0.5885 |
| RTY | har | +0.3528 | +0.5717 | +0.6148 | +0.6151 |
| RTY | rv120 alone | +0.3509 | +0.5695 | +0.6118 | +0.6127 |
| YM | har | +0.3979 | +0.5981 | +0.6151 | +0.6134 |
| YM | rv120 alone | +0.3944 | +0.5950 | +0.6107 | +0.6095 |

A single column reaches 97 to 99% of the four-rung ladder on every contract at every horizon past
h=5, and 88% on ES at h=5.

### The marginal contribution is small in this convention

| contract | h=5 | h=20 | h=100 | h=1000 |
|---|---|---|---|---|
| ES | +0.0004 | +0.0006 | +0.0005 | +0.0006 |
| NQ | +0.0016 | +0.0019 | +0.0015 | +0.0013 |
| RTY | +0.0014 | +0.0019 | +0.0015 | +0.0016 |
| YM | +0.0002 | +0.0007 | +0.0006 | +0.0005 |

That is an order of magnitude below the +0.0334 measured on the feature store, and the difference
needs explaining rather than glossing.

The column is not orthogonal to the ladder it joins. Correlation with `rv_10s` runs +0.709 on RTY
to +0.789 on ES. In a linear model that overlap is close to substitution, so the marginal is
small. The feature-store gain came from a tree on a different target, where the relationship is
not constrained to be linear.

Both readings are true and they answer different questions. If you already run the four-rung
ladder inside a linear model, the 2-minute column adds little. If you run one column instead of
four, or a nonlinear model, it carries nearly everything.

## Caveats

A longer window holds a bad print for longer. A dislocated print at the open sits in the 10-second
column for 10 seconds of rows. It sits in the 2-minute column for 120. The first 120 seconds are
1.28% of session rows against about 0.1% for the first 10 seconds. So the new column would spread
that contamination over roughly twelve times as many rows. Everything above is computed on a path
with the first 5 seconds dropped.

The window is not full at the start of a session. Between 08:30 and 08:32 it is a growing window
rather than a 2-minute one. That covers 1.2 to 1.3% of rows and 1.3 to 2.2% of session variance.
For the 10-minute window it is about 4.6% of rows.

Nothing carries over from the previous session. The window resets at 08:30.

It needs more state to run live. A 2-minute window at packet rate holds 40,000 to 100,000 events
against a few thousand for 10 seconds, which is a few hundred kilobytes.

The t-statistics are generous. Sessions I score back to back share 12 of their 14 training
sessions. The test assumes they are independent and they are not, so both t and the 27 of 27 count
are overstated.

The linear number flatters the column. Ridge on HAR alone only reaches 0.3463 at 30 seconds, and
that baseline is weak because every HAR window is 10 seconds or shorter. Part of the +0.3162
measures the baseline rather than the column.

## Limits

- 27 scored sessions, two months of one year, ESM6 only, never across a contract roll.
- Never tested outside the period that produced it. The store holds April and May, so this
  unblocks when June lands.
- Results hold at 20,000 rows a session as well as 50,000.
- Holm is applied within each script rather than across every block I tested.
