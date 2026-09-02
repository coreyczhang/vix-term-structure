# A volatility term structure for the ES book

Working note. The idea is to take the reduction that a yield curve gets, and that the VIX
futures curve gets in the other half of this repo, and apply it to realized volatility at
packet frequency.

The thing to be careful about up front: **HAR is already a term-structure model.** It is a
ladder of trailing realized-vol windows, so building volatility at several horizons is not new
and a reviewer will say so. Two things here are not in HAR.

**The shape.** HAR hands the rungs to the model as levels. This reduces the ladder to level,
slope and curvature, so the model sees whether the curve is steep (calm now, building) or
inverted (a burst decaying) rather than only how high it sits. Those are opposite execution
decisions at the same level of volatility.

**The noise.** Realized variance of the mid is inflated at packet frequency by bid-ask bounce.
MSP is an in-house denoised fair value that sits inside the spread, so RV(mid) minus RV(MSP) at
each horizon estimates how much of the volatility observed at that scale is flicker rather than
information. That is a cost estimate for crossing the spread, not an alpha claim, which is the
honest framing given that direction is null at these horizons.

Volatility signature plots are standard in the literature. The measurement below is standard;
the MSP-based version of it is what is specific to Hull.

## Construction

`src/ofv/vol_curve.py`. Trailing realized vol at 0.1s, 1s, 5s, 10s, 30s, 120s and 600s, built
from the tick mid path rather than read from the store, because the store stops at 10s and two
of these rungs are past that.

The ladder is reduced by fitting a quadratic in log-horizon to log-RV, one fit per event, solved
in closed form from the design matrix. Log-horizon is centred before fitting, which keeps level
and slope close to orthogonal: measured correlation is **+0.132**. That matters, because the
point is to give the model something HAR does not already have.

Windows are bounded by **event index, not by timestamp**. On a day with 18.8% tied timestamps
that is not a detail; a timestamp-bounded window admits same-nanosecond events that arrive later
in the stream. See [FEATURE_STORE.md](FEATURE_STORE.md) for the measurement.

Two data checks that came out clean and are worth recording so nobody repeats them:

- Files in the store carry a handful of rows stamped to earlier dates (1 to 478 rows, under
  0.05% of a session). The worry was that a return spanning the date boundary would be an
  overnight gap sitting inside the 120s and 600s windows at the open. Measured, the boundary
  log-return is exactly 0.000000 and no row's `rv_600s` moves by even 1%. No contamination.
- Each file is 99.98% or more its nominal date, so walk-forward by file does not overlap train
  and test.

## The curve

Averaged over 14 days, on the full event path before any subsampling.

| horizon | mean RV | against sqrt(H) scaling from 1s |
|---|---|---|
| 0.1s | 2.996e-05 | 1.063 |
| 1s | 8.910e-05 | 1.000 |
| 5s | 1.969e-04 | 0.988 |
| 10s | 2.743e-04 | 0.974 |
| 30s | 4.608e-04 | 0.944 |
| 120s | 8.794e-04 | 0.901 |
| 600s | 1.827e-03 | 0.837 |

RV grows steadily slower than the square root of the horizon. That is the signature-plot effect:
short-horizon variance is inflated by bounce, so the curve flattens as the window widens.

PCA on log-RV across the ladder gives **PC1 78.2%, PC2 17.2%, PC3 3.3%**. The VIX futures curve
in this repo is PC1 95.5%, PC2 3.3%. So the intraday curve carries proportionally about five
times as much shape variation as the monthly one, which is the argument for not throwing the
shape away.

## The noise term structure

| horizon | RV(mid) minus RV(MSP) | as % of RV(mid) |
|---|---|---|
| 0.1s | +1.407e-05 | 47.0% |
| 1s | +4.407e-05 | 49.5% |
| 10s | +1.355e-04 | 49.4% |
| 120s | +4.198e-04 | 47.7% |

Positive at every horizon and close to flat in percentage terms, so roughly half of the
volatility observed in the mid at these scales is bounce rather than information.

Worth comparing against the independent estimate from widening the sampling interval, which put
variance at 9,440 falling to 3,184, a ratio of 2.97. In volatility terms that is sqrt(2.97) =
1.72, implying a noise share of 1 - 1/1.72 = 41.9%. The MSP estimate here runs 47% to 50%, so
the two methods agree on the order of magnitude and the MSP one is consistently higher. They are
not measuring quite the same thing, and neither is calibrated against a known truth, so the
honest reading is that both say roughly 40 to 50% of observed short-horizon mid volatility is
noise.

The flatness is itself a mild negative for the trading idea. A noise curve that is a near
constant fraction of the vol curve is mostly a level, so there is less shape in it to exploit
than the framing would suggest.

## Does it forecast? No answer is available on this data

Four blocks, fixed before any was scored, added to HAR + FLOW: the 67-feature block this repo
already adopted. Walk-forward by day, expanding, 13 test days, same GBM on both sides so a gain
is the features and not the model class.

The result is not a number, it is a warning. Every candidate gain moves by more than its own
magnitude when an arbitrary parameter changes, so no cell here is trustworthy.

Four settings were run: unfiltered and spread-filtered, at two subsample densities each.

| cell | unfiltered 60k | filtered 60k | filtered 25k |
|---|---|---|---|
| noise at 1s | +0.0080, Holm 0.053 | +0.0081, **Holm 0.036** | +0.0066, Holm 0.284 |
| shape at 30s | +0.0083, p 0.535 | +0.0004, p 0.979 | +0.0271, **p 0.017** |
| shape joint | +0.0085, t 1.83 | +0.0024, t 0.33 | +0.0090, t 1.63 |
| noise joint | +0.0094, t 1.58 | +0.0026, t 0.36 | +0.0113, t 1.26 |

Read the first two rows. The noise block at 1s clears a Holm correction over all sixteen tests
at one density and fails it at another. The shape block at 30s is +0.0004 at one density and
+0.0271 at another, a factor of 68, from changing nothing but how many rows per day the model
sees. Neither is a result.

Counting the whole session, four separate cells crossed p < 0.05 or Holm < 0.05 under different
arbitrary settings and not one of them replicated when a setting changed: the sub-10ms band at
t 3.90, then the same band at t 4.02 at a different density, then noise at 1s at Holm 0.036,
then shape at 30s at p 0.017. Four free choices were available (spread filter, subsample density,
horizon, block), and four spurious winners is about what that buys.

**So the honest finding is that this apparatus cannot resolve effects of this size on 13 test
days.** It is not that the shape and noise blocks are empty, and not that they work. There is no
answer here either way, and reporting one would be reporting a coincidence.

One thing the filtering did establish, by removing something. The unfiltered runs showed both
blocks positive at 4 of 4 horizons, which looked like coherent evidence. Filtering the degenerate
rows collapsed the longer horizons to roughly zero, so a good part of that coherence was the
model learning to predict the artefact. That is expected for the noise block in particular, since
RV(mid) minus RV(MSP) is sensitive to book width and the artefact is a book-width event. The
apparent multi-horizon pattern was contamination, and the check that found it is the one worth
keeping.

### What would make this answerable

Three things, in order of how much they would help:

1. **Apply the spread filter everywhere**, including to the store's own `realized_vol_*` columns
   and to the forward target. See [FEATURE_STORE.md](FEATURE_STORE.md). Nothing downstream is
   clean until this is done.
2. **More sessions.** 16 usable ES days exist across every store on this machine, giving 13 to 15
   test days. Effects around +0.005 R2 need roughly 20 to 35 test days even when the estimate is
   well behaved, which here it is not.
3. **Average each fold's gain over several independent subsample grids** rather than taking one.
   The density instability above is largely sampling variance sitting inside the t statistic. This
   is the cheapest of the three and should come before any new feature block is tested.

Until those are done, a single density's p-value from this store should not be believed, and
that applies to the results already in `FINDINGS.md` as much as to anything new.

## The easier bar, and what it separates

Sections above use HAR + FLOW as the baseline, which is the strict bar. Running the same blocks
over HAR alone asks a different question: does the block carry volatility information at all,
independent of whether the adopted flow features already proxy it.

| block | gain over HAR | t | raw p | gain over HAR+FLOW | t | raw p |
|---|---|---|---|---|---|---|
| shape | +0.0113 | 0.71 | 0.491 | +0.0085 | 1.83 | 0.092 |
| noise | +0.0030 | 0.12 | 0.907 | +0.0094 | 1.58 | 0.140 |
| wide | -0.0299 | -0.45 | 0.659 | -0.0004 | -0.05 | 0.959 |
| tod | -0.0664 | -1.96 | 0.074 | -0.0300 | -1.31 | 0.213 |

Neither block is established on this bar either, so the honest summary is unchanged.

The pattern is worth one note, carefully. For the shape block the mean gain is **larger** over
HAR alone (+0.0113 against +0.0085) while the t statistic is much **smaller** (0.71 against
1.83). That is not a contradiction: it means the gain varies far more across days when the
baseline is only HAR. The flow features stabilise the baseline, and against a steadier baseline
the shape's contribution is smaller but much more consistent.

I originally read that as mildly reassuring, on the grounds that a spurious feature does not
usually become more reliable as its baseline strengthens. That reading does not survive the
density instability above. The t statistic on the same block moves between 0.33 and 1.83 across
settings for reasons that have nothing to do with which baseline it is measured against, so a
difference between 0.71 and 1.83 across bars carries no information either. The table is left
here because the numbers are the numbers, and the interpretation is withdrawn.

All of these figures are unfiltered and at one density, so they inherit the same problem as the
rest of the section.

## The time-of-day defence

Volatility has a strong intraday shape, so the first question about any vol forecast is whether
it beats a clock. Asked directly, as levels rather than gains:

| horizon | time of day alone | HAR | HAR+FLOW | HAR+FLOW+shape |
|---|---|---|---|---|
| 1s | -0.1531 | 0.1445 | 0.2010 | 0.2061 |
| 5s | -0.0650 | 0.2116 | 0.3172 | 0.3230 |
| 10s | -0.0296 | 0.3040 | 0.3973 | 0.4119 |
| 30s | -0.0401 | 0.3405 | 0.4097 | 0.4181 |

Time of day alone is **negative at every horizon**, so it is worse than predicting the training
mean. The intraday pattern moves around enough day to day that a model fitted on earlier days'
clock generalises worse than a constant. Added to the adopted block it hurts at every horizon
except the shortest.

So the forecasting results in `FINDINGS.md` are not a time-of-day artefact. This was worth
checking defensively rather than waiting to be asked.

## How much data would settle it

This calculation assumes the effect size and spread are stable and only the sample is short.
That assumption fails here, as the section above shows, so treat what follows as the sample a
*well-behaved* estimate of this size would need, and as a lower bound on the real requirement
rather than a target.

The t statistic grows as the square root of the sample, so the requirement is the smallest `n`
with `t_obs * sqrt(n/13) >= t_crit(n-1)`. The critical value moves with the sample too, so this
has to be solved rather than read off a normal approximation, which would understate it.

For the shape block, t = 1.83 on 13 test days:

| test days | implied t | critical t | clears? |
|---|---|---|---|
| 13 | 1.83 | 2.179 | no |
| 15 | 1.97 | 2.145 | no |
| 17 | 2.09 | 2.120 | no |
| 18 | 2.15 | 2.110 | yes |

So about **18 test days**, meaning 19 sessions, and the noise block at t = 1.58 needs about
**23**. Run the same calculation on the filtered numbers and it asks for 22 and 35, and on the
filtered 60k numbers it asks for more than 400. The spread across those answers is the point:
the binding constraint is the precision of the measurement, not only the number of days.

Across every store on this machine there are 16 usable ES days: 14 in April and two in May, and
the May days are duplicated across three directories rather than being extra. Fifteen test days
would put the shape block at t of about 1.97 against a critical value of 2.145. Still short.

So this cannot be settled on the data to hand. That is a sample-size statement and not a null,
and the distinction matters: the sign is consistent across every horizon and most days, which is
not what a dead feature looks like.

## What is established, and what is not answerable

Established:

- Time of day alone does not forecast forward RV at these horizons, and the existing results are
  not a clock artefact. Replicated at two sampling densities.
- Roughly 40 to 50% of observed short-horizon mid volatility is microstructure noise, by two
  independent methods.
- The intraday RV curve carries far more shape variation than the VIX futures curve, PC2 of
  17.2% against 3.3%.
- Realized variance on this store is dominated by degenerate-book rows, and a spread filter
  removing 0.04% of rows cuts the top-10-tick share of daily RV from a median of 55.8% to 0.9%.
- No feature gain of this size is measurable here: four cells crossed significance under
  different arbitrary settings and none replicated.

Not answerable on this data:

- Whether the shape block adds anything. Joint gain ranges +0.0024 to +0.0090 across settings,
  with t from 0.33 to 1.63, and its best cell swings by a factor of 68 with subsample density.
- Whether the noise block adds anything. Its 1s cell clears a Holm correction at one density
  (0.036) and fails at another (0.284).

Neither is a lead any more. A lead is an effect with a consistent sign that needs more data; these
are estimates whose sign and size depend on arbitrary settings, which needs better measurement
first and more data second.

## Limitations

1. **Thirteen test days.** The single binding constraint. Everything above is measured on 14 ES
   sessions in one month of one year.
2. **One instrument, one contract month.** ESM6 only. Nothing here has been checked on NQ or RTY,
   and the NQ store holds one day.
3. **Subsampled to 60,000 rows per day** for the fitting, from sessions of 0.5M to 7M rows. The
   ladder and target are built on the full path first, so windows are never truncated, but the
   fits see a grid rather than every event, and the density ladder shows the choice of grid moves
   the measured gain by about as much as the gain itself. The fix, not done here, is to average
   each fold's gain over several independent grids instead of taking one, which would cut the
   sampling component of the variance rather than leaving it in the t statistic. Anyone
   continuing this should do that before adding more feature blocks.
4. **MSP is taken as the truth** for the noise decomposition. It is a model, not a measurement,
   so RV(mid) minus RV(MSP) is a noise estimate conditional on MSP being right.
5. **No cost or execution translation.** The noise curve is argued to be an execution-timing
   input, and that argument is not tested here. R2 is not basis points.
6. **The forecast target is log realized vol**, so nothing here speaks to direction, which is
   separately null at these horizons.

## Reproduce

```
uv run python scripts/vol_term_structure_es.py --cap 60000
uv run python scripts/fast_band_es.py --ladder      # the density curve on its own
```
