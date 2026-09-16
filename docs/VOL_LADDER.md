# Vol ladder

The desk keeps a shared store of order-book measurements that feed a short-horizon forecasting
model. Among them is a set of trailing realized-volatility windows called the HAR ladder. It has
four rungs and the longest covers 10 seconds.

My proposal is to add a fifth rung at 2 minutes. It is worth +0.0334 out-of-sample R2 over the
67-feature block I built, and it helped on 27 of 27 scored sessions.

Every result below is out of sample: the model is scored on sessions it never trained on.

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

Baseline is the 67 features above. The `joint` column averages the four horizons.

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
Reproduce with `scripts/har_horizons_multi.py --inst ES`.

| horizon | ladder | ladder + rungs | gain | sessions up |
|---|---|---|---|---|
| 1s | 0.5054 | 0.4911 | **-0.0142** | 38/185 |
| 5s | 0.2542 | 0.3108 | +0.0567 | 185/185 |
| 10s | 0.2528 | 0.3665 | +0.1137 | 184/185 |
| 30s | 0.4211 | 0.6650 | +0.2439 | 183/185 |
| 60s | 0.4991 | 0.7697 | +0.2706 | 185/185 |
| 120s | 0.4953 | 0.7928 | +0.2974 | 185/185 |
| 300s | 0.4764 | 0.7930 | +0.3166 | 185/185 |

Baseline here is three volatility rungs rather than the 67-feature block, because the 1-second
archive carries no flow columns. These gains are therefore not on the same scale as the ones
above, and the finding is the shape rather than the level. The gain keeps climbing to 300 seconds.

The 1-second row costs something, and the cause is the sampling rate rather than the feature. One
row per second allows at most one price change per second, and 56.5% of seconds carry none, so the
1-second target reduces to whether the price ticks at all. Knowing whether the last second moved
answers that about as well as anything can. On the store one
second holds thousands of updates, so the same target is a real volatility measurement and a
longer window does contribute. **The column earns its place from about 5 seconds upward**, and
that fact decides how to read the next section.

## Midpoint moves on the contracts we trade

Target changes here. Mid change rather than realized volatility, and horizons in events rather
than seconds, matching the convention the desk's other feature work uses. Data is the order-book
capture read in raw form, scored with least squares.
Reproduce with `scripts/ladder_in_sample_stats.py --contract ESM6`.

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

Reproduce with `scripts/plot_ladder_alone.py`.

| contract | h=1 | h=10 | h=50 | h=100 | h=200 |
|---|---|---|---|---|---|
| ES | 0.0012 | 0.0041 | 0.0049 | 0.0057 | 0.0064 |
| NQ | 0.0025 | 0.0078 | 0.0104 | 0.0115 | 0.0109 |
| RTY | 0.0008 | 0.0026 | 0.0025 | 0.0024 | 0.0019 |

Solid lines are the one column alone. Dashed lines are all four existing rungs together.

Read the level before the ratio. **Nothing on this chart exceeds 3.5% of variation explained**, and
the one column alone sits between 0.2% and 1.1% at h=200. NQ is the strongest throughout. ES rises
slowly and is still rising at h=200. RTY peaks around h=20 and falls away.

One column carries roughly 16% of the four-rung ladder on RTY, 20% on ES and 48% on NQ at h=100.
Added on top of the ladder it contributes +0.0000 at short horizons, reaching +0.0017 on ES and
+0.0019 on RTY by h=200.

# Three changes to the test

Everything above tests one column, against one target, with one model. Three changes to that
setup were worth making, and each one moved the answer.

| change | answer |
|---|---|
| Predict the **range** of the window rather than its realized volatility | Works, and it is the cleaner of the two measurements. The long rungs add 0.10 to 0.15 R2. |
| Predict the **tails** rather than the number | Works on both, and about twice as well on the quiet tail. |
| Report **where in the tree** each column is used | The levels organise by feature. The 2-minute rung sets the regime at the root. |

250 ES sessions, 185 scored, regular hours, one-second clock. All three come from
`scripts/ladder_range_classifier.py`.

## Range instead of realized volatility

The target is the range of the window: highest midpoint minus lowest. Realized volatility
accumulates every price change inside the window. Range measures only the distance between the
extremes. A price that runs ten ticks up and ten ticks back scores high on the first and near
zero on the second.

Range is also the quantity a desk is exposed to. An order working in the market fills somewhere
between the extremes, and a bracket is set against them.

| horizon | ladder | ladder + rungs | gain | sessions up |
|---|---|---|---|---|
| 10s | 0.3274 | 0.4299 | +0.1025 | 184/185 |
| 30s | 0.3526 | 0.4817 | +0.1291 | 185/185 |
| 60s | 0.3603 | 0.4974 | +0.1371 | 184/185 |
| 120s | 0.3524 | 0.4979 | +0.1455 | 184/185 |
| 300s | 0.3333 | 0.4863 | **+0.1529** | 183/185 |

Baseline is the three short rungs, as in the horizons table above. The sample and the row cap
differ, so the levels are not comparable across the two tables, though the shape is.

**The two long rungs explain a further 0.10 to 0.15 of the variation in range, and they improve
on the short ladder in all but one or two sessions.** The gain continues to grow with the horizon
and has not turned over at five minutes.

Realized volatility on the same run reaches +0.51, and that figure should not be quoted. Seconds
carrying no quote are forward filled and contribute a zero return, so forward realized volatility
partly measures how many seconds carried a quote at all, which a ten-minute trailing window
predicts almost mechanically. Range is unaffected, because repeating a price moves neither
extreme. **Range is the cleaner measurement of the two.**

## Predicting the tails instead of the number

A forecast of ordinary activity does not change a decision. An unusually busy or unusually quiet
window does. A regression spends most of its capacity fitting the dense middle of the
distribution, which is the part no decision rests on.

Both tails are therefore forecast, as two separate binary classifications fitted side by side.

    spike   forward target above the training distribution's 84.13th percentile
    calm    forward target below the training distribution's 15.87th percentile

Those percentiles are where one standard deviation falls under a normal distribution, so this is
the one-sigma cut, defined so that a skewed target cannot distort it. Taking mean plus or minus
one SD directly does not work here. Both targets are bounded below and can be exactly zero, and
over 120 seconds about 1.5% of seconds see no change in the midpoint at all. On a log scale a zero
becomes a large negative outlier, which inflates the standard deviation enough to push the upper
cut past the maximum of the data.

The cut is estimated on the training sessions and carried forward unchanged, so no window is
labelled using its own distribution. That is what makes this a forecast rather than a description.
The realized base rates therefore sit near but not exactly at 15.87%, and the drift measures how
far the volatility regime moved between fitting and scoring.

| target | tail | horizon | base rate | ladder | ladder + rungs | gain |
|---|---|---|---|---|---|---|
| range | spike | 60s | 15.7% | 0.769 | 0.816 | +0.047 |
| range | spike | 120s | 16.8% | 0.757 | 0.802 | +0.045 |
| range | calm | 60s | 17.4% | 0.710 | 0.797 | +0.088 |
| range | calm | 120s | 17.9% | 0.710 | 0.796 | +0.086 |
| realized vol | spike | 60s | 17.5% | 0.826 | 0.871 | +0.045 |
| realized vol | spike | 120s | 18.1% | 0.817 | 0.862 | +0.045 |
| realized vol | calm | 60s | 26.2% | 0.771 | 0.875 | +0.104 |
| realized vol | calm | 120s | 30.3% | 0.766 | 0.891 | **+0.125** |

Both tails of both targets are reported, since any selection would overstate the result.

The short rungs already predict spikes well on their own, at 0.76 to 0.83, and the long rungs add
0.045 there. **The long rungs earn their place on the calm tail rather than the busy one**, where
they add 0.086 to 0.125, roughly twice as much. The pattern holds on both targets, so it follows
from which tail is being forecast rather than from how the target is defined.

The calm tail is also the more useful of the two. Whether the next two minutes will be quiet
decides between working an order now and waiting, and it is the call the current ladder is worst
at.


## How the trees are built

An importance ranking establishes that a column matters. It cannot distinguish a column that sets
the regime near the root from one making small corrections near the leaves, and those are
different arguments for carrying it. Recording where in the tree a column is used does distinguish
them.

Spike classifier on range at 120 seconds: 100 trees, mean depth 10.3, 30 splits per tree, 3,000
splits in total. Each split is one test on one column, and depth counts how far down the tree it
sits.

| depth | splits | what the tree asks about at that level |
|---|---|---|
| 0 | 100 | **rv_120s 72%**, rv_10s 13%, rv_1s 8% |
| 1 | 190 | **rv_600s 52%**, rv_120s 23%, rv_10s 10% |
| 2 | 330 | rv_600s 46%, rv_120s 26%, rv_10s 13% |
| 3 | 446 | rv_600s 42%, rv_120s 27%, rv_10s 13% |
| 6 | 358 | rv_600s 32%, rv_120s 24%, rv_1s 19% |
| 9 | 125 | rv_600s 26%, rv_120s 23%, rv_1s 21% |

**The levels do organise by feature.** At the root, nearly three splits in four test the
two-minute rung. The next two levels are dominated by the ten-minute rung. The short rungs are
largely absent before depth three, and even at depth six they account for only a fifth of splits.

The long rungs are not contributing marginal signal alongside the short ones. They establish the
regime, and the short rungs refine within a regime already selected.

The regressor on range shows the same layering more weakly, with the two-minute rung taking 37%
of root splits rather than 72%. Forecasting the tail sharpens the structure.

## Where the classifier fails: scheduled announcements

The tail result above is measured across every second of every session, where most spikes are the
market reacting to something already under way, and trailing volatility picks that up. A scheduled
announcement is the opposite case. Nothing has started, the minutes beforehand are usually quieter
than normal because participants stand aside, and the move arrives on a signal that exists nowhere
in the price history.

Thirteen of the fourteen FOMC decision days since January 2025 are in the archive. For each, the
model is trained on the preceding non-FOMC sessions only, so it has never been rewarded for
recognising an announcement, then scored second by second through the statement at 13:00 Chicago.
Reproduce with `scripts/fomc_spike_test.py`.

| | |
|---|---|
| Realized spike rate, 13:00 to 13:30 on FOMC days | **43.0%** |
| Same clock window on non-FOMC days | 8.1% |
| Model probability going in, 12:30 to 13:00 | **4.5%** |
| Shortfall | **+38.5 points** |

An announcement window is five times more likely to spike than the same half hour on an ordinary
day, and the model walks into it assigning 4.5%, which is below the 9.1% it assigns on control days
at the same clock time. The pre-announcement lull actively misleads it. Across meetings the
shortfall runs from +0.07 to +0.98, and on 17 September 2025 every second of the window was in the
busy tail.

**The failure is one of anticipation rather than of ranking.** Inside the window the model still
scores 0.831 AUC, because trailing volatility catches up once the move is under way. It cannot see
the statement coming, and no amount of price history would let it, since the information does not
exist in the price until the release.

That shortfall is what a calendar feature would buy, and it is the clearest case in this work for
adding one.

## Conclusions

The case for carrying the two long rungs is stronger than the original test showed. A regime split
at the root cannot be reconstructed from the fast columns, which makes the argument structural
rather than marginal.

Range is the better target. It resists the gaps in the data, and it corresponds to what an
execution costs rather than to a statistical quantity.

The remaining gap is in recognising quiet, not trouble. The existing ladder already identifies
volatile windows, and the long rungs contribute most where it is weakest.

Scheduled events sit outside what any of these columns can reach. The ladder assigns 4.5% going
into an FOMC statement that spikes 43% of the time, so a calendar is the next feature to add, and
it would not compete with anything already in the store.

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

- **Correction, 16 September 2026.** The tails were first cut at the mean plus or minus one
  standard deviation of the log target. Range can be exactly zero, and on a log scale that becomes
  a large negative outlier, which inflates the standard deviation and pushes the upper cut past the
  data. The base rate of 0.4% at ten seconds reported earlier was an artefact of this rather than a
  real scarcity of spikes. The cut is now the 15.87th and 84.13th percentiles, which is the same
  one sigma defined so that skew cannot distort it, and the table above carries the corrected
  figures. The direction of the finding is unchanged, but the calm tail leads the spike tail by
  about two to one rather than the four to one first reported.
- **The FOMC test covers 13 meetings on one instrument.** Training windows for consecutive meetings
  overlap, so the rows are not independent, and the statement time is hardcoded at 13:00 Chicago
  rather than read from a source.
- **The calm-tail result is the untested half in production.** It is the larger gain and the one
  with an obvious use, and it has only been measured on ES at one-second resolution.
- 27 scored sessions, two months of one year, ESM6 only, and a single contract with no roll.
- Tested only inside the period that produced it. The store holds April and May, so this unblocks
  when June lands.
- Results hold at 20,000 rows a session as well as 50,000.
- The multiple-testing correction applies within each script rather than across every block I
  tested.
- I grouped and tested 85 of the store's 524 columns, so a finished search means finished within
  the volatility ladder rather than across the store.
