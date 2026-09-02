# Volatility features from the ES order book

A feature-research report on the ES message-by-message store. The brief was to find a new
intraday volatility feature for the lab. What came out is one candidate feature family, three
data-integrity problems that sit underneath the existing work, and a measurement result: effects
of the size we are looking for are not resolvable on the data currently available.

The negative result is the most useful part, so it is stated first rather than buried.

## Summary

**The feature question has no answer on this data.** Two new feature blocks were tested against
the block the lab already uses. Both looked promising at some settings. Neither replicated when
an arbitrary setting changed. Across the whole exercise four separate results crossed
significance under different combinations of subsample density, spread filter and horizon, and
not one of them survived a change in any of those. With four free choices available, four
spurious winners is roughly the expected yield.

**Three data problems were found, and the third is serious.**

1. 143 of the store's 311 columns are forward-looking, and three families are named in a way
   that hides it. Using one as a predictor produces an 88.7% out-of-sample direction hit rate
   that would pass a walk-forward and a cross-validation.
2. `ts_event_utc` is not unique. 18.8% of rows share a timestamp, so a trailing window defined by
   comparing timestamps admits events that arrive later in the stream.
3. Realized variance on this store is dominated by rows where the book is degenerate. Removing
   0.044% of rows cuts the top-ten-tick share of daily realized variance from a median of 55.8%
   to 0.9%. On one day it cuts measured session volatility by a factor of nine.

The third matters most because the store's `realized_vol_*` columns are the HAR benchmark, and
the forward volatility target is built from the same mid price. The contamination is in the
baseline and in the target, not only in new features.

**Existing results were audited and are clean of the leakage problem.** Every feature column the
repo uses is backward-looking, and the forward columns are used only as targets, which is correct.

**One defensive check came back positive.** Time of day on its own does not forecast forward
realized volatility at these horizons, with negative out-of-sample R2 at all four. So the
existing forecasting results are not a restatement of the intraday volatility seasonal, which is
the first objection a reviewer raises.

## Why this question

Three things were already established in this project and they narrow the search usefully.
Direction is not predictable at short horizons beyond the spread. Variance is predictable, with
the existing forecaster sorting calm from busy at AUC 0.83 to 0.90. And execution is where a weak
signal can still pay, because the trade is happening anyway.

That points at volatility features rather than directional ones, and at features that inform
execution timing rather than ones that try to generate a return. It also fits the lab's remit: a
term structure is a feature family, not a strategy.

The specific gap is that the lab's volatility features are all **level**. HAR is a ladder of
trailing realized-vol windows fed to the model as levels, and the flow block adds order-book
activity measures. Nothing describes the **shape** of the volatility curve. A steep curve means
currently calm but building; an inverted one means a burst decaying. Those imply opposite
execution decisions at the same level of volatility.

An early result supported that framing. The store carries 74 legitimate predictor columns outside
any named feature family, including a whole sub-10-millisecond band of order-event, trade and
VPIN counters at 1ms and 10ms that had never been tested. Adding all 21 of them produced nothing
durable. Piling more level features onto finer horizons does not help, which is what you would
expect if the missing information is in the shape.

## Data

`F:\czhang\features\ES-2026-04-full`, ESM6, message-by-message with 311 derived columns per
event. Fourteen usable sessions in April 2026, from 0.5M to 7M events each. Two further usable
sessions exist in May, duplicated across three directories rather than being additional, so 16
usable ES days exist in total across every store on the machine.

Files under 200MB are stubs, four hold no rows, and one is a 4-byte truncated file. The size
filter used by the existing scripts handles these. Each file is 99.98% or more its nominal date,
so walk-forward by file does not overlap train and test.

## Design choices

These are the decisions that shaped the tests, with the reasoning, because most of them could
have gone the other way.

**The baseline is HAR plus the adopted flow block, not HAR alone.** Adding to HAR alone is a much
easier question and not the one that decides whether a feature is worth shipping. A feature that
beats HAR but not HAR plus flow is already proxied by features in production. Both bars were run;
the strict one is primary.

**The blocks were fixed before anything was scored.** Four blocks, named and specified in advance,
rather than searching column combinations. With 74 untested columns and 13 test days, an
unrestricted search would find something every time.

**The forward target is rebuilt from the raw mid path, not read from the store's `fwd_*`
columns.** This was originally a consistency choice and turned out to matter, because it keeps the
target independent of whatever the store's forward columns contain.

**Trailing windows are bounded by event index, not timestamp.** With 18.8% tied timestamps a
timestamp-bounded window silently includes same-nanosecond events from later in the stream. The
index-bounded version agrees with a brute-force sum to 3e-16; the timestamp-bounded version
disagrees by up to 10% on affected rows.

**The ladder and the target are built on the full event path before subsampling.** Thinning rows
first would truncate windows at both ends. Subsampling happens only for model fitting.

**Same model class on both sides of every comparison.** A gradient-boosted tree on the baseline
and on the baseline plus the block, so a gain is the features and not nonlinearity the baseline
could not express.

**Walk-forward by day, expanding.** Train on earlier sessions, test on the next, roll. Day-level
generalisation is the honest bar for a feature that would run tomorrow. It costs power, since 14
sessions give 13 test folds.

**Sixteen marginal tests get a Holm correction, but the primary test is a joint one.** Holm
assumes independent tests. Four blocks each viewed at four nested horizons of the same target are
strongly correlated, so Holm over sixteen is far too conservative. The primary statistic averages
each block's gain across the four horizons, giving one 13-day series per block and one test per
block. Both are reported.

**Everything was re-run at a second subsample density.** This was added after a result appeared
at one density and vanished at another. It is now the check that decides whether anything here is
believable.

## The candidate feature family

Two objects, built in `src/ofv/vol_curve.py` from the tick price path rather than from the store's
precomputed columns, so the horizon ladder is not limited to the four rungs the store carries.

**The shape.** Trailing realized volatility at 0.1s, 1s, 5s, 10s, 30s, 120s and 600s, reduced to
level, slope and curvature by fitting a quadratic in log-horizon to log-RV, one fit per event.
Log-horizon is centred before fitting, which keeps level and slope close to orthogonal: measured
correlation +0.132. That matters, because the point is to hand the model something HAR does not
already have. The two longest rungs are past where the store stops.

**The noise.** Realized variance of the mid is inflated at packet frequency by bid-ask bounce.
MSP is an in-house denoised fair value that sits inside the spread, so RV(mid) minus RV(MSP) at
each horizon estimates how much of the volatility observed at that scale is flicker rather than
information. This is a cost estimate for crossing the spread, not a return claim, which is the
appropriate framing given direction is null at these horizons.

Volatility signature plots are standard in the literature. The measurement is standard; the
MSP-based version of it is what is specific to the firm.

### What the curve looks like

Averaged over 14 sessions, on the full event path.

| horizon | mean RV | against sqrt(H) scaling from 1s |
|---|---|---|
| 0.1s | 2.996e-05 | 1.063 |
| 1s | 8.910e-05 | 1.000 |
| 5s | 1.969e-04 | 0.988 |
| 10s | 2.743e-04 | 0.974 |
| 30s | 4.608e-04 | 0.944 |
| 120s | 8.794e-04 | 0.901 |
| 600s | 1.827e-03 | 0.837 |

Realized volatility grows steadily slower than the square root of the horizon, which is the
signature-plot effect: short-horizon variance is inflated by bounce, so the curve flattens as the
window widens.

PCA on log-RV across the ladder gives PC1 78.2%, PC2 17.2%, PC3 3.3%. The VIX futures curve in
the other half of this project is PC1 95.5%, PC2 3.3%. The intraday curve carries roughly five
times as much shape variation as the monthly one, which is the argument for not discarding the
shape.

The noise split puts RV(mid) minus RV(MSP) at 47.0%, 49.5%, 49.4% and 47.7% of RV(mid) at 0.1s,
1s, 10s and 120s. An independent estimate from widening the sampling interval, measured earlier
in this project, put variance at 9,440 falling to 3,184, a ratio of 2.97, which implies a noise
share of 1 minus 1/sqrt(2.97), or 41.9%. The two methods agree on the order of magnitude and the
MSP one is consistently higher. Neither is calibrated against a known truth, so the reading is
that roughly 40 to 50% of observed short-horizon mid volatility is noise.

All of these descriptive figures are stable when the spread filter described below is applied,
which is one reason to trust them more than the forecasting results.

## Results

### The feature test has no answer

Four settings: unfiltered and spread-filtered, at two subsample densities each. Thirteen
walk-forward test days throughout.

| cell | unfiltered 60k | filtered 60k | filtered 25k |
|---|---|---|---|
| noise at 1s | +0.0080, Holm 0.053 | +0.0081, **Holm 0.036** | +0.0066, Holm 0.284 |
| shape at 30s | +0.0083, p 0.535 | +0.0004, p 0.979 | +0.0271, **p 0.017** |
| shape, joint | +0.0085, t 1.83 | +0.0024, t 0.33 | +0.0090, t 1.63 |
| noise, joint | +0.0094, t 1.58 | +0.0026, t 0.36 | +0.0113, t 1.26 |

The first two rows are the whole story. The noise block at 1s clears a Holm correction over all
sixteen tests at one density and fails it at another. The shape block at 30s is +0.0004 at one
density and +0.0271 at another, a factor of 68, from changing nothing but how many rows per day
the model sees.

The sub-10ms band fails the same way. Measured at four densities on the same sessions:

| rows/day | baseline R2 | gain | t | raw p | days up |
|---|---|---|---|---|---|
| 8,000 | 0.1827 | +0.0037 | 1.30 | 0.217 | 9/13 |
| 15,000 | 0.1898 | +0.0040 | 2.57 | 0.025 | 10/13 |
| 30,000 | 0.1988 | +0.0051 | 4.02 | 0.002 | 11/13 |
| 60,000 | 0.2037 | +0.0034 | 1.85 | 0.089 | 8/13 |

The baseline strengthens monotonically with density, as it should. The gain does not, and the t
statistic runs 1.30, 2.57, 4.02, 1.85. Worse, gridding the full session at 8,000 rows instead of
thinning the 60,000-row grid to 8,000 gives +0.0067 and t 3.90 rather than +0.0037 and t 1.30. The
same nominal density gives nearly double the gain depending on which grid is taken.

**Effects around +0.005 R2 are not resolvable on 13 test days with this setup.** That is the
result. It is not that the blocks are empty, and not that they work.

### What filtering established by removing it

Unfiltered, both blocks were positive at 4 of 4 horizons and on 10 or 11 of 13 days, which read
as coherent evidence and was reported that way at the time. Applying the spread filter collapsed
the longer horizons to about zero. A good part of that coherence was the model learning to
predict the data artefact described below.

For the noise block that is exactly what you would expect, since RV(mid) minus RV(MSP) responds
to book width and the artefact is a book-width event. The apparent multi-horizon pattern was
contamination.

### One clean control

The `wide` block is the same ladder handed to the model as two extra level rungs at 120s and 600s
instead of as a shape. It does nothing at any setting, with joint t statistics of -0.05, -0.36 and
+0.59 across the three runs. Whatever is in the shape is not simply another level, and that null
holds up across settings in a way the positive results do not.

### The time-of-day check

Volatility has a strong intraday shape, so the first question about any intraday volatility
forecast is whether it beats a clock. Asked directly, as levels rather than gains.

| horizon | time of day alone | HAR | HAR+FLOW | HAR+FLOW+shape |
|---|---|---|---|---|
| 1s | -0.1531 | 0.1445 | 0.2010 | 0.2061 |
| 5s | -0.0650 | 0.2116 | 0.3172 | 0.3230 |
| 10s | -0.0296 | 0.3040 | 0.3973 | 0.4119 |
| 30s | -0.0401 | 0.3405 | 0.4097 | 0.4181 |

Time of day alone is negative at every horizon, so it is worse than predicting the training mean.
The intraday pattern moves enough session to session that a model fitted on earlier days' clock
generalises worse than a constant. Added to the adopted block it hurts at the longer horizons and does
nothing at the shortest, where it ranges from -0.0006 to +0.0021 across settings.

This replicated at two densities and with and without the spread filter, which makes it one of
the few results here worth quoting. The existing forecasting results are not a time-of-day
artefact.

## The data problems

### Forward-looking columns

143 of 311 columns are forward-looking, so they are targets and never predictors. They sit on one
horizon grid of 1ms, 3ms, 10ms, 100ms, 300ms, 1s, 3s, 10s, 30s, 45s and 60s, and thirteen
families sit on that grid at 11 columns each.

Eight families are obvious from the name (`fwd_bid`, `fwd_ask`, `fwd_mid`, `fwd_micro`, `fwd_v`,
`fwd_vp`, `fwd_n`, `fwd_vwap`) and two are clear once you know the convention (`up_*`, `dn_*`).
Three are not:

    mid_ret_*    micro_ret_*    signed_ticks_*

Those read as trailing returns and trailing signed order flow. `signed_ticks_1s` in particular
sounds like a one-second order-flow measure, which is the sort of thing you reach for as a
feature. It is the forward return. `mid_ret_1s` correlates +1.0000 with `(fwd_mid_1s - mid) / mid`
with mean and standard deviation matching to three decimals, so it is the same series and not
merely a correlated one. Verified on three sessions across two months.

What the leak buys, on one session with a 60/40 time split, nine legitimate book and flow features
against the same nine plus the matched-horizon forward column:

| target | 9 legitimate features | plus the forward column |
|---|---|---|
| direction over the next 1s | 74.4% | 86.3% |
| direction over the next 10s | 57.7% | **88.7%** |
| size of the next 1s move, R2 | +0.2002 | **+1.0000** |
| size of the next 10s move, R2 | +0.2715 | **+1.0000** |

R2 of exactly 1.0000 because the feature is the target. The direction figure is the dangerous one:
88.7% out of sample on a proper time split, with nothing visibly wrong. It would survive a
walk-forward and a cross-validation. It is worth noting that the genuine direction result in this
project is also near 88%, so the two are easy to confuse.

**Nothing in the repo was affected.** All 85 columns across the eight named feature families are
backward or contemporaneous; the target is built from the raw mid path; and the directional scripts
use `mid_ret_*` and `signed_ticks_*` as targets, which is the correct use.

Two other column groups will waste time. All 16 `cross_*` peer columns are 100% null on every
session checked, so the peer feed was never wired in and a `dropna` across them silently empties
the sample. The `msp_*_minus_ema_*` columns have standard deviations of 4e8 to 1e9, which is the
concrete reason behind dropping them from the adopted block: they are levels, and a tree will
split on them and then extrapolate.

### Degenerate books dominate realized variance

This is the one to fix first.

Filtering on the RTH flags still admits rows where the book is not a market. Just after the open
the BBO can be size 1 against size 2 with a spread of thousands of ticks, and the midpoint of that
is not a price. From 2026-04-16, row 63 of 3.4M, times in Chicago:

| time | mid | bid | ask | bid size | ask size | spread (ticks) |
|---|---|---|---|---|---|---|
| 08:42:25.802 | 7434.12 | 6951.50 | 7916.75 | 1 | 2 | 3861 |
| 08:44:04.368 | 7013.38 | 6951.50 | 7075.25 | 1 | 1 | 495 |

The mid falls 421 points, a log return of -0.0583, or 583 basis points in one event. Nothing
traded. The ask improved from 7916.75 to 7075.25 as the book filled in, and the midpoint of a
3,861-tick spread re-centred. That single non-event carries 98.8% of the session's entire
quadratic variation, and the session's apparent mid range of 7013 to 7434 is almost all this
artefact. That day's spreads run median 1.0 tick, p99.9 3.0 ticks, maximum 4,162 ticks, with 723
rows (0.021%) wider than 20 ticks.

Realized variance is a sum of squares, so a handful of these rows dominates it. Dropping rows
with `spread_ticks > 4`, a median of 0.044% of rows:

| day | RV raw | RV filtered | top-10 share raw | filtered | jump share raw | filtered |
|---|---|---|---|---|---|---|
| 2026-04-06 | 1.285e-02 | 1.260e-02 | 4.7% | 1.2% | 9.5% | 9.5% |
| 2026-04-07 | 6.034e-03 | 5.248e-03 | 25.9% | 1.8% | 42.6% | 11.3% |
| 2026-04-08 | 1.754e-02 | 1.123e-02 | 59.1% | 0.5% | 84.3% | 7.2% |
| 2026-04-09 | 1.093e-02 | 6.593e-03 | 60.3% | 0.5% | 61.8% | 0.0% |
| 2026-04-10 | 1.228e-02 | 5.830e-03 | 77.3% | 0.4% | 77.9% | 15.6% |
| 2026-04-13 | 1.034e-02 | 1.024e-02 | 2.4% | 0.6% | 14.4% | 14.4% |
| 2026-04-15 | 3.823e-03 | 2.673e-03 | 52.6% | 7.0% | 64.4% | 35.1% |
| 2026-04-16 | 5.865e-02 | 6.429e-03 | 98.8% | 2.2% | 99.0% | 0.0% |

Median top-ten share falls from 55.8% to 0.9%, and the median jump share, measured by bipower
variation on a 60-second grid, falls from 63.1% to 10.4%, which is where the literature puts
equity index futures. That the filtered jump share lands in a sensible range is evidence the
filter is correct rather than over-aggressive. On 2026-04-16 measured session volatility falls by
a factor of 9.1 after removing 0.04% of rows.

The store's `realized_vol_*` columns are computed from this mid, and those columns are HAR. The
forward target is built from the same mid. So the contamination is in the baseline and the target.

It probably does not flip the comparative results in `FINDINGS.md`, because every comparison there
puts two arms on identical rows and both arms see the same contaminated data. What it does do is
make absolute R2 and volatility levels unreliable on affected sessions, and inflate the
session-to-session variance of any measured gain, which is the most likely reason the feature
tests above are so unstable.

The fix is two lines:

```python
rth = (df["seconds_since_rth_open"] >= 0) & (df["seconds_until_rth_close"] > 0)
rth &= df["spread_ticks"] <= 4          # median 1.0, p99.9 3.0
```

A size filter on the BBO is probably a better instrument, since the underlying problem is an empty
book rather than a wide spread. That has not been tested.

### Tied timestamps

`ts_event_utc` is not a unique key. On 2026-04-07, 18.8% of RTH rows share a timestamp with
another row. These are intra-file ties, several events stamped to the same nanosecond, and not
duplicated data: a cross-file check found 1,121 repeated rows out of 5.4M, or 0.002%.

For any feature computed over a trailing window this matters. A window defined by comparing
timestamps picks up every event stamped `ts[i]`, including those at a later index, which have not
happened yet from `i`'s point of view. Measured on 300 sampled events at a 1-second window, the
timestamp-bounded version disagrees with the index-bounded one on 55 of 300 windows, with a
maximum error of 1.9e-05 against realized-vol values around 1.8e-04. The index-bounded version
agrees with a brute-force sum to 3.0e-16.

## Things that did not work

Recorded because they cost time and would cost the next person the same.

**Noise share as an execution-timing signal.** The obvious commercial use of the noise split is a
state variable saying when the mid is mostly flicker. Measured across 21.6M rows and six sessions
it barely varies: mean 0.530 with standard deviation 0.076 at a 1-second window, p10 0.471 and p90
0.591, and an intraday profile running only 0.510 to 0.559 from open to close. There is no state
variation to time on. It is not simply the spread in disguise, with a correlation of -0.11, but
that does not rescue it.

**Bipower variation at packet frequency.** The natural response to jump-dominated variance is to
split continuous from jump variation, since jumps are much less persistent. Bipower variation is
the standard estimator and it is invalid here. 94.32% of one-event mid returns are exactly zero,
and 98.37% of adjacent pairs contain a zero, so nearly every product term vanishes. BV/RV pins at
about 0.62 regardless of horizon and the jump residual is a rescaled RV, carrying no separate
information: trailing RV, BV and the jump part all correlate with forward RV at +0.724, +0.724 and
+0.725. It needs a coarser sampling grid to work.

**MSP as a variance benchmark.** MSP denoises the body of the return distribution, with a p99.9
one-event return 20 to 60% smaller than the mid's on every session checked, which is the real
signal. But its maximum return is larger on every session, and total session quadratic variation
for MSP runs from 0.24 to 4.37 times the mid's across six days. It is never outside the BBO, so
these are amplified real jumps rather than bad prices. MSP is a good denoiser of typical
conditions and not a drop-in replacement for a variance benchmark.

**Interpretations withdrawn during the work.** Two are worth recording. An apparent decay of the
sub-10ms gain with sampling density turned out to be non-monotone once measured properly. And a
pattern where a block's gain was larger but less reliable against a weaker baseline was read as
mild evidence the effect was real; that reading does not survive the density instability, since
the same block's t statistic moves between 0.33 and 1.83 for reasons unrelated to the baseline.

## What would make this answerable

In order of how much they would help.

1. **Apply the spread filter everywhere**, including to the store's `realized_vol_*` columns and
   to the forward target. Nothing downstream is clean until this is done, and it costs 0.04% of
   rows.
2. **Average each fold's gain over several independent subsample grids** instead of taking one.
   The instability above is largely sampling variance sitting inside the t statistic. This is the
   cheapest of the three and should come before any new feature block is tested.
3. **More sessions.** 16 usable ES days exist across every store on the machine, giving 13 to 15
   test days. A well-behaved estimate of this size needs roughly 18 to 23 test days by the usual
   power calculation, and the estimates here are not well behaved, so treat that as a lower bound.

The order matters. More data will not fix an estimator whose answer depends on an arbitrary
subsampling parameter, and neither will fix a target contaminated by non-prices.

## Limitations

1. **Thirteen test days**, one instrument, one contract month, one month of one year. Nothing
   here has been checked on NQ or RTY; the NQ store holds one usable session.
2. **Subsampled to 25,000 or 60,000 rows per session** for fitting, from sessions of 0.5M to 7M
   events. Ladders and targets are built on the full path first, so windows are never truncated,
   but the choice of grid demonstrably moves the answer.
3. **MSP is taken as the truth** in the noise split. It is a model, so the noise estimate is
   conditional on MSP being right, and the jump behaviour above suggests it is not right in the
   tails.
4. **No cost or execution translation.** The noise curve is argued to be an execution-timing
   input and that argument is untested. R2 is not basis points.
5. **The target is log realized volatility throughout**, so nothing here speaks to direction.
6. **The spread filter threshold of 4 ticks was not tuned.** It was chosen just above that day's
   p99.9 of 3.0 ticks. A size-based filter was not tried.

## Reproduce

```
uv run python scripts/vol_term_structure_es.py --cap 60000                      # the curve, unfiltered
uv run python scripts/vol_term_structure_es.py --cap 60000 --max-spread 4       # with the filter
uv run python scripts/vol_term_structure_es.py --cap 25000 --max-spread 4 --fast-only
uv run python scripts/fast_band_es.py                                           # the untested columns
uv run python scripts/fast_band_es.py --ladder                                  # the density curve
```

Supporting notes: [FEATURE_STORE.md](FEATURE_STORE.md) for the full column audit and the data
problems, [VOL_TERM_STRUCTURE.md](VOL_TERM_STRUCTURE.md) for the working note on the curve
itself. Reusable pieces are in `src/ofv/vol_curve.py`.
