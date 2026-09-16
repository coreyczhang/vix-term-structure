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
archive carries no flow columns. So these gains are not on the same scale as the ones above. The
shape is the finding, not the level.

The gain keeps climbing to 300 seconds.

The 1-second row costs something, and the reason is the sampling rate rather than the feature.
One row per second means one price change per second at most, and 56.5% of seconds carry none. So
the 1-second target is close to a yes-or-no question about whether the price ticks at all, and
knowing whether the last second moved answers that about as well as anything can. On the store one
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

## Range instead of realized volatility

The target is the range of the window, highest mid minus lowest mid, rather than realized
volatility. These are different questions. Realized volatility adds up every wiggle inside the
window. Range asks only how far apart the two extremes finished. A price that runs ten ticks up
and ten ticks back scores high on the first and near zero on the second.

Range is also what an execution desk is exposed to, since a working order fills somewhere between
the extremes and a bracket is set against them.

250 ES sessions, 185 scored, regular hours, one-second clock. This section and the two below it
come from `scripts/ladder_range_classifier.py`.

| horizon | ladder | ladder + rungs | gain | sessions up |
|---|---|---|---|---|
| 10s | 0.3274 | 0.4299 | +0.1025 | 184/185 |
| 30s | 0.3526 | 0.4817 | +0.1291 | 185/185 |
| 60s | 0.3603 | 0.4974 | +0.1371 | 184/185 |
| 120s | 0.3524 | 0.4979 | +0.1455 | 184/185 |
| 300s | 0.3333 | 0.4863 | **+0.1529** | 183/185 |

Baseline is the three short rungs, same as the horizons table above. Different sample and a
different row cap, so the levels are not comparable with that table. The shape is.

**The two long rungs are worth about a tenth to a seventh of the variance on range, and they help
in every session but one or two.** The gain still grows with the horizon and has not turned over
by five minutes.

Realized volatility on the same run reaches +0.51. That number should not be quoted. Seconds
with no quote are forward filled and contribute a zero return, so forward realized volatility
partly measures how many seconds carried a quote at all, and a ten-minute trailing window predicts
that almost mechanically. Range is immune, since repeating a price moves neither extreme.
**Range is the cleaner measurement of the two.**

## Predicting the tails instead of the number

A classifier on whether the next window lands in the top or the bottom tail, in place of a
regressor on the value.

Nobody changes what they do because the next two minutes will be averagely busy. They change it
when the next two minutes will be unusually busy or unusually quiet. A regression spends most of
its capacity fitting the dense middle of the distribution, which is the part nobody acts on.

Both tails are forecast, as two separate binary problems fitted side by side.

    spike   forward target above  training mean + 1 SD
    calm    forward target below  training mean - 1 SD

Both targets are bounded below and heavily skewed, so one standard deviation below the mean on
the raw scale is negative and labels nothing. Both are taken in logs, where a one sigma cut means
what it should. The cut is computed on the training sessions and applied unchanged to the scored
ones, so no row is labelled using its own distribution. The base rate is the share of scored rows
that fell in the tail, and it sits away from the 16% a normal would give because the cut is
carried forward from a different window rather than refitted.

| target | tail | horizon | base rate | ladder | ladder + rungs | gain |
|---|---|---|---|---|---|---|
| range | spike | 60s | 12.9% | 0.779 | 0.821 | +0.042 |
| range | spike | 120s | 14.0% | 0.766 | 0.814 | +0.048 |
| range | calm | 60s | 21.1% | 0.705 | 0.791 | +0.085 |
| range | calm | 120s | 24.2% | 0.706 | 0.789 | +0.083 |
| realized vol | spike | 60s | 11.8% | 0.799 | 0.826 | +0.027 |
| realized vol | spike | 120s | 13.3% | 0.814 | 0.842 | +0.028 |
| realized vol | calm | 60s | 28.8% | 0.764 | 0.869 | +0.105 |
| realized vol | calm | 120s | 34.1% | 0.771 | 0.891 | **+0.121** |

Figures are area under the ROC curve, where 0.50 is a coin flip. Both tails of both targets are
shown, because the gain differs by a factor of four between them and a selection would read as a
result.

Spikes are already well predicted by the short rungs alone, at 0.77 to 0.81, and the long rungs
add 0.03 to 0.05 on top. **The long rungs earn their place on the calm tail, not the busy one**,
where they add 0.08 to 0.12 and lift average precision from 0.31 to 0.37 on range at a minute.
The split holds on both targets, so it is a property of which tail is being asked about rather
than of how the target is defined.

That is the more useful half. Whether the next two minutes will be quiet decides whether to work
an order now or wait, and it is the call the current ladder is worst at.

At ten seconds the spike base rate falls to 0.4%, the fit has too few positive cases to train on
and the numbers there should be ignored.

## How the trees are built

The structure of the fitted model rather than its score.

An importance ranking says a column matters. It does not distinguish a column that sets the regime
at the top of the tree from one making small corrections near the leaves, and those are different
arguments for carrying it. Reading where in the tree a column is used separates the two.

Spike classifier on range at 120 seconds: 100 trees, mean depth 10.3, 30 splits per tree, 3,000
splits in total.

| depth | splits | what the tree asks about at that level |
|---|---|---|
| 0 | 100 | **rv_120s 72%**, rv_10s 13%, rv_1s 8% |
| 1 | 190 | **rv_600s 52%**, rv_120s 23%, rv_10s 10% |
| 2 | 330 | rv_600s 46%, rv_120s 26%, rv_10s 13% |
| 3 | 446 | rv_600s 42%, rv_120s 27%, rv_10s 13% |
| 6 | 358 | rv_600s 32%, rv_120s 24%, rv_1s 19% |
| 9 | 125 | rv_600s 26%, rv_120s 23%, rv_1s 21% |

**The levels do organise themselves by feature.** At the root the tree asks about the two-minute
rung nearly three times in four. The next two levels hand over to the ten-minute rung. The short
rungs barely appear until depth three and only reach a fifth of the splits by depth six.

The long rungs are not adding a little extra signal alongside the short ones. They set the
regime, and the short rungs refine inside a regime already chosen.

The regressor on range shows the same layering more weakly, with the two-minute rung at 37% of
root splits rather than 72%. Asking for the tail sharpens the structure.

## What the three changes add up to

A stronger reason to carry the two long rungs than the original test gave. A regime split at the
root cannot be recovered from the fast columns, so the argument is structural rather than
marginal.

A target that resists the gaps in the data, and that maps onto what an execution costs rather than
onto a statistical quantity.

And the more useful half of the problem identified. The ladder is already good at spotting
trouble. What it is weak at, and what the long rungs fix, is recognising quiet.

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

- **The spike classifier is not conditioned on events.** It learns spikes generically from the
  ladder and has never been shown a calendar, so scheduled events such as FOMC announcements are
  untested. Joining a schedule and scoring announcement windows separately is a small job and a
  different test.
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
