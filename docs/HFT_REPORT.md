# Volatility features from the ES order book

## Summary

The HAR ladder in the ES feature store terminates at `realized_vol_10s`. Extending it to 120 and
600 seconds adds **+0.0370 out-of-sample R2** over the adopted 67-feature block, +0.0652 at the
30-second horizon, positive on 27 of 27 scored sessions (t = 10.84, Holm p = 1.2e-10). The
120-second rung supplies 90% of this. Estimates are stable to within 0.001 across two subsample
densities and two opening filters.

Two constructions motivated by the term-structure analogy add nothing beyond those rungs: a
level/slope/curvature reduction of the ladder (t = -0.50) and an MSP-based signal/noise split
(t = 0.14). Both carry trailing volatility past 10 seconds indirectly; the raw rungs do it
directly.

Three data-quality problems were identified. 143 of 311 columns are forward-looking, three of
them named as though trailing. The local extract used for the first version of this work is
contaminated on 10 of 14 sessions. In the maintained store, rows in the first millisecond after
the open carry a dislocated book and reach 62% of a session's measured variance on 12% of
sessions; `realized_vol_*` and the forward target are both computed from that mid.

Time of day alone gives negative out-of-sample R2 at all four horizons, so existing forecasting
results are not a restatement of the intraday volatility seasonal.

`VOL_LADDER.md` covers the ladder result on its own, for a reader who wants that finding
and the checks against it without the rest of this note.

## Motivation

Three prior results constrain the search. Direction is not predictable beyond the spread at short
horizons. Variance is predictable, with the existing forecaster separating calm from busy windows
at AUC 0.83 to 0.90. Execution is where a weak signal pays, because the trade occurs regardless.

The lab's volatility features are all levels. HAR supplies a ladder of trailing realized-vol
windows as levels; nothing describes the curve's shape, and a steep curve implies a different
execution decision from an inverted one at the same volatility level.

That premise led to the wrong conclusion. The ladder's limitation is its length, not the discarded
shape.

## Data

| store | sessions | columns | state |
|---|---|---|---|
| `intraday\htmicro_features\ES-2026-04`, `-05` | 41 usable | 524 | maintained |
| `czhang\features\ES-2026-04-full` | 14 usable | 311 | stale partial build, contaminated |
| `data\databento\ES_bbo_1s` | 430 usable | 1s BBO | Jan 2025 to Sep 2026 |

All on `\\htaanas02\volume1\flashdata`, mapped as `F:`. Source is a Databento GLBX.MDP3 pull
(`glbx-mdp3-*.mbo.dbn.zst`) in `intraday\databento`; feature columns are computed on top of it.

Results below use the maintained store. The first version of this work used the local extract,
which accounts for the data-quality section.

## Method

**Baseline: HAR plus the adopted flow block (67 features).** A feature beating HAR alone but not
HAR plus flow is already proxied in production.

**Blocks fixed before scoring.** With 74 untested columns and 41 sessions, an unrestricted search
returns a winner every time.

**Each block tested against `wide` as well as against the baseline.** All three candidate blocks
derive from the same ladder, so a marginal gain over the baseline cannot distinguish complements
from substitutes.

**Forward target rebuilt from the raw mid path**, not read from the store's `fwd_*` columns, which
keeps the target independent of their contents.

**Trailing windows bounded by event index, not timestamp.** At 18.8% tied timestamps, a
timestamp-bounded window admits same-nanosecond events from later in the stream. Index-bounded
windows agree with a brute-force sum to 3e-16.

**Ladder and target built on the full event path before subsampling**, so windows are never
truncated.

**Identical model class on both sides of every comparison**, isolating the feature contribution
from nonlinearity.

**Walk-forward by session**, training on earlier sessions and scoring later ones.

**Two subsample densities and two opening filters on every reported result.**

Filters, each addressing a measured problem: rows within 5 seconds of the open dropped; spread
capped at 4 ticks; receive-minus-event latency capped at 1 second.

## Results

### Ladder extension

41 sessions, 27 scored.

| block | 1s | 5s | 10s | 30s | joint | t | Holm p | up |
|---|---|---|---|---|---|---|---|---|
| baseline R2 | 0.2391 | 0.3785 | 0.6006 | 0.7308 | | | | |
| **wide** (120s, 600s) | +0.0142 | +0.0302 | +0.0386 | +0.0652 | **+0.0370** | 10.84 | 1.2e-10 | 27/27 |
| noise (RV mid minus RV MSP) | +0.0122 | +0.0251 | +0.0329 | +0.0580 | +0.0321 | 11.54 | 4.0e-11 | 27/27 |
| shape (slope, curvature) | +0.0087 | +0.0193 | +0.0256 | +0.0457 | +0.0249 | 8.59 | 9.2e-09 | 26/27 |
| tod (control) | -0.0017 | -0.0022 | -0.0006 | +0.0002 | -0.0011 | -0.16 | 0.87 | 20/27 |

The adopted 63-feature flow block is worth +0.060 at 1s over HAR (`FINDINGS.md` section 8). Two
rungs add +0.0142 at 1s on top of that block.

`tod` adds four columns for t = -0.16, establishing that the framework does not reward column
count.

### Substitution between blocks

Gains measured against `wide` rather than the baseline.

| arm | vs baseline | vs wide | t | p | up |
|---|---|---|---|---|---|
| wide | +0.0370 | | | | |
| wide + shape | +0.0370 | -0.0001 | -0.50 | 0.62 | 11/27 |
| wide + noise | +0.0371 | +0.0000 | 0.14 | 0.89 | 15/27 |
| wide + shape + noise | +0.0374 | +0.0003 | 1.40 | 0.17 | 16/27 |

The shape block is fitted across a ladder running to 600s; the noise block includes a 120s rung.
Both therefore encode trailing volatility beyond 10 seconds independently of the curve fit or the
MSP denoising. Supplied as raw rungs, that information makes both constructions redundant. The
ordering wide > noise > shape follows directly.

### Rung decomposition

| block | 50k rows, 5s skip | 50k rows, 300s skip | 20k rows, 5s skip |
|---|---|---|---|
| 120s alone | +0.0334 (t = 10.78) | +0.0351 (t = 10.42) | +0.0333 (t = 9.77) |
| 600s alone | +0.0270 (t = 8.81) | +0.0272 (t = 8.55) | +0.0275 (t = 8.17) |
| both | +0.0370 (t = 10.84) | +0.0381 (t = 10.99) | +0.0371 (t = 10.05) |

The 120s rung supplies 90% of the pair's gain; 600s adds +0.0036 on top. The two overlap heavily
(0.0334 + 0.0270 = 0.0604 against a joint 0.0370), as two trailing windows of one series should.
A single added column should be trailing realized volatility at two minutes.

### Ladder saturation

The rung decomposition above says two minutes carries the gain. It does not say the ladder is
finished, because 120s and 600s were the two longest rungs of a log grid chosen by convention
rather than by search. `vol_ladder_next.py` asks what else the ladder cannot express, scoring
every candidate over HAR + FLOW + `rv_120s` + `rv_600s` rather than over the bare baseline.
That is the bar that killed the shape and noise blocks.

Same 41 sessions, 27 scored, 50k rows, 5s opening filter. Longest horizon.

| block | columns added | mean gain | t | p | positive |
|---|---|---|---|---|---|
| rungs | rv at 30s, 60s, 300s, 1800s | +0.0036 | 1.82 | 0.080 | 24 of 27 |
| intensity | event count at 120s and 10s | +0.0018 | 0.68 | 0.502 | 23 of 27 |
| harq | realized quarticity and RV x sqrt(RQ) at 120s | +0.0012 | 1.00 | 0.328 | 21 of 27 |
| jump | bipower and jump part at 120s | +0.0004 | 0.91 | 0.370 | 17 of 27 |
| semivar | downside and upside RV at 120s | -0.0002 | -0.53 | 0.603 | 14 of 27 |
| jump_wide | the jump split at 120s and 600s | -0.0010 | -1.53 | 0.138 | 12 of 27 |
| ctrl | one Gaussian noise column | -0.0000 | -0.04 | 0.971 | 4 of 27 |

Nothing survives Holm correction across the seven. The largest adjusted p is 0.56, for `rungs`.
Against +0.0370 for the two wide rungs over the adopted block, the best candidate here is an
order of magnitude smaller.

Three of these had a real prior. Realized variance on this store is jump-dominated, and jumps are
less persistent than continuous volatility. Downside and upside semivariance predict differently
in most published work. A volatility reading taken off few events is measured imprecisely, which
is what HAR-Q corrects. None of the three survives contact with `rv_120s`.

**`rungs` is the load-bearing row.** 30s, 60s, 300s and 1800s on top of 120s and 600s buy +0.0036
and do not survive correction. The pair therefore spans the horizon information, and the earlier
recommendation stands as stated rather than as a lower bound. One column at two minutes.

The `jump` row deserves less weight than the others. The negative result below on bipower
variation at packet frequency already established that BV is degenerate on this grid, because
94% of one-event mid returns are exactly zero. That test was run again here without the coarser
grid that finding called for, so its null reconfirms a known degeneracy rather than testing the
economics.

A post-hoc note, recorded because it qualifies the nulls rather than softening them. A useless
column is not a coin flip. The Gaussian control came out positive on 4 of 27 sessions, because a
wasted split costs a little, so 50% is the wrong reference for no effect. Against the control's
rate, `rungs` at 24 of 27 and `intensity` at 23 of 27 are far from noise (Fisher p of 6e-8 and
3e-7). These blocks do carry information. The magnitudes say `rv_120s` and `rv_600s` have already
absorbed nearly all of it. The pre-registered test was the paired t, and the paired t is null.

### Deployability and model independence

Every result above comes from a 200-iteration gradient-boosted tree on 69 columns. That model
cannot run in a hot path, and holding it fixed across arms left two questions open.
`vol_deployable.py` scores eight arms on the same 41 sessions and the same walk-forward split.

| arm | cols | 1s | 5s | 10s | 30s | share of champion at 30s |
|---|---|---|---|---|---|---|
| ridge on HAR | 4 | 0.0901 | 0.2080 | 0.3168 | 0.3463 | 43% |
| ridge on HAR + wide | 6 | 0.1375 | 0.3113 | 0.5210 | 0.6625 | 83% |
| ridge on all | 69 | 0.1562 | 0.3366 | 0.5606 | 0.7059 | 89% |
| tree on HAR | 4 | 0.1828 | 0.3545 | 0.5625 | 0.6866 | 86% |
| tree on HAR + wide | 6 | 0.2021 | 0.3929 | 0.6216 | 0.7773 | 98% |
| tree on all | 69 | 0.2549 | 0.4106 | 0.6409 | 0.7970 | 100% |
| tree on top 8 | 8 | 0.2068 | 0.4013 | 0.6350 | 0.7927 | 99% |
| tree on top 16 | 16 | 0.2224 | 0.4049 | 0.6389 | 0.7963 | 100% |

Top-k ranking comes from permutation importance on the first training fold only. The top eight
are `realized_vol_10s`, `rv_120s`, `rv_600s`, `slope_ask`, `realized_vol_1s`, `slope_bid`,
`n_bbo_changes_1s` and `realized_vol_10ms`. The two new rungs rank second and third of 69, which
confirms the ladder result by a method independent of the incremental-R2 tests above.

**Sixteen columns match 69.** The gap is -0.0008 at p of 0.0859, the only arm that fails to
separate from the champion. Eight columns hold 99% and six hold 98%. This is a statement about
the block adopted in this repo, which is HAR plus the curated 63 plus the two rungs, and not about
any production model. It says a forecaster built here needs 16 of the store's columns rather than
67, and it says nothing about what the desk runs.

**The rung is not a tree artefact.** A long trailing window is a smooth level, and trees split on
levels, so the gain could in principle have been an artefact of how a tree partitions rather than
information any forecaster would use. Adding the two rungs to a ridge on HAR moves 30-second R2
from 0.3463 to 0.6625, a gain of +0.3162 on 27 of 27 sessions. The tree gains +0.0907 on the same
27. The linear gain is the larger one, because a tree can partly reconstruct a long window through
interactions among short ones and a linear model cannot. The result is model independent, and it
matters more the simpler the model.

### Economic value of the rungs

`exec_value_wide.py` puts the rungs through the execution-timing construction on the maintained
store, with the opening, spread and latency filters applied. Twenty sessions, 19 folds, 10-second
horizon, calmest third selected.

| scheduler | realized vol traded through | against uniform |
|---|---|---|
| uniform | 2.769e-04 | |
| calmest third by HAR | 1.767e-04 | -35.5% [-38.1%, -33.0%] |
| calmest third by HAR + flow | 1.742e-04 | -36.6% [-39.1%, -34.2%] |
| calmest third by HAR + flow + wide | 1.711e-04 | -37.8% [-40.0%, -35.5%] |

The two rungs cut the volatility traded through by a further **1.75% [1.33%, 2.17%] on 19 of 19
folds**. Timing risk scales with the volatility traded through, so that is 1.75% off the
timing-risk component of implementation shortfall. Against the roughly 0.8 bps a window the full
uniform-to-calm step is worth, the marginal column is worth on the order of 0.04 bps a window.
Small, and it comes from one column that costs nothing to carry.

One correction falls out of this. `execution_value.py` defaults to the local extract, so the
published 29% figure was computed on data contaminated on 10 of its 14 sessions. The same
construction on the maintained store gives 36.6% for the same arm. Days, filters and store all
differ, so the two are not a like-for-like pair, and the direction of the published result is
unaffected.

### Robustness

A 2.5-fold change in subsample density moves the result by 0.0001 (+0.0370 to +0.0371). Extending
the opening filter from 5 seconds to 5 minutes moves it to +0.0381. The `tod` control remains null
at all three settings (t = -0.16, +0.06, +0.32).

The substitution nulls hold at both densities. At 20,000 rows the shape block adds +0.0003 over
`wide` at t = 1.79, against -0.0001 at t = -0.50 for 50,000 rows: the sign reverses and neither
setting reaches significance.

### Replication on 1-second data

`vol_shape_1s.py`, 430 usable sessions, 370 scored. The baseline is the full six-rung ladder
including 300s, 900s and 1800s, so long-horizon information is already present. Against it the
shape block is worth +0.0003 to +0.0014, surviving Holm at three of four horizons on 63 to 66% of
sessions: statistically detectable, economically negligible.

Two datasets with opposite baselines give one conclusion. Long-horizon trailing volatility carries
the information; the shape reduction adds nothing once it is present.

A block of BBO size, count and spread state is negative at every horizon there (-0.0024 to
-0.0143), consistent with the level-extrapolation failure of `FINDINGS.md` sections 7 and 8.

### Time-of-day control

Levels rather than gains.

| horizon | time of day alone | HAR | HAR+FLOW |
|---|---|---|---|
| 1s | -0.1531 | 0.1445 | 0.2010 |
| 5s | -0.0650 | 0.2116 | 0.3172 |
| 10s | -0.0296 | 0.3040 | 0.3973 |
| 30s | -0.0401 | 0.3405 | 0.4097 |

Negative at every horizon, so worse than predicting the training mean. The intraday pattern varies
enough between sessions that a model fitted on earlier sessions' clock generalises worse than a
constant. Replicated at two densities and two filter settings.

## Data quality

### Forward-looking columns

143 of 311 columns are forward-looking: 13 families on one horizon grid (1ms, 3ms, 10ms, 100ms,
300ms, 1s, 3s, 10s, 30s, 45s, 60s) at 11 columns each. Eight are identifiable by prefix (`fwd_*`)
and two by convention (`up_*`, `dn_*`). Three are not:

    mid_ret_*    micro_ret_*    signed_ticks_*

`mid_ret_1s` correlates +1.0000 with `(fwd_mid_1s - mid) / mid`, with mean and standard deviation
matching to three decimals. Verified on three sessions across two months.

One session, 60/40 time split, nine legitimate features against the same nine plus the
matched-horizon forward column:

| target | 9 legitimate | plus forward column |
|---|---|---|
| direction over the next 10s | 57.7% | **88.7%** |
| size of the next 10s move, R2 | +0.2715 | **+1.0000** |

The 88.7% figure would survive a walk-forward and a cross-validation. The genuine direction result
in this project is also near 88%.

No feature set in this repo is affected. All 85 columns across the named families are backward or
contemporaneous, the target is built from the raw mid path, and the directional scripts use
`mid_ret_*` as their target.

Exclusion by prefix:

```python
FORWARD_PREFIXES = ("fwd_", "up_", "dn_", "mid_ret_", "micro_ret_", "signed_ticks_")
```

Two further groups are unusable. All 16 `cross_*` peer columns are 100% null on every session
checked, so a `dropna` across them empties the sample. The `msp_*_minus_ema_*` columns have
standard deviations of 4e8 to 1e9 and extrapolate.

### Local extract

| | maintained store | local extract |
|---|---|---|
| sessions | 41 | 14 |
| sessions with stray rows | 0 | 10 |
| sessions with top-10 rows above 20% of variance | 5 (12%) | 11 (79%) |
| median top-10 share | 0.9% | 38.0% |
| largest one-event move | 70 bp | 583 bp |

The extract's 2026-04-16 file contains 602 rows stamped to 04-13, 04-14 and 04-15, with median
spreads of 4,041, 370 and 167 ticks against 1.0 tick for same-date rows. Sorted by event time they
precede the real data, and the transition registers as a 583bp move with no trade, carrying 98.8%
of the session's quadratic variation.

All 602 have `ts_recv_utc` set to `2026-04-15 19:00:00.000000000` CT, midnight UTC of the file's
nominal date: a synthetic value assigned when the receive time was absent.

| | rows | median `recv - event` |
|---|---|---|
| same-date rows | 3,403,528 | 0.1 ms |
| stray rows | 602 | 10.1 hours (max 53.2 h) |

A whole-second receive time identifies them exactly:

```python
df = df[df["ts_recv_utc"] % 1_000_000_000 != 0]        # matches the 602 rows
```

### Opening dislocation

On 2026-05-06 at 08:30:00.001033 the bid shows 7229.25 against an ask of 7331.25, a spread of 408
ticks, reverting to 1 tick on the next row. Receive latency is 0.6 ms, so this is a book state
rather than a data fault. 31 rows out of 5,813,868, all at `seconds_since_rth_open = 0.000`, carry
62.3% of the session's measured variance.

| session | rows spread > 50 | all at open | top-10 share | filtered | session RV change |
|---|---|---|---|---|---|
| 2026-04-20 | 1 | yes | 35.8% | 2.4% | -18.9% |
| 2026-04-24 | 10 | yes | 49.6% | 0.9% | -28.7% |
| 2026-04-29 | 26 | yes | 19.8% | 1.8% | -9.9% |
| 2026-05-06 | 31 | yes | 62.3% | 0.8% | -38.4% |
| 2026-04-06 | 6 | yes | 4.7% | 0.8% | -2.0% |
| 2026-04-22 | 0 | n/a | 0.2% | 0.2% | 0.0% |

`realized_vol_*` and the forward target are both computed from this mid, so the effect is present
in the baseline and the target. It inflates absolute R2 and volatility levels on affected
sessions, and distorts session-level quantities such as volatility rankings, regime labels and
volatility normalisation. Comparative results are unaffected, since every test places two arms on
identical rows.

Normal latency makes this a price-definition problem rather than a data-cleaning one: the midpoint
of a one-sided, barely-quoted book is not a price, on a live feed as much as here.

1-second sampling removes it. Across 430 sessions of `ES_bbo_1s` the widest spread is 21 ticks, the
largest one-second move is 49.7 bp, the median top-10 share is 4.7%, and no session contains more
than one date. Only MBO-resolution work is affected.

### Timestamp ties

18.8% of RTH rows on 2026-04-07 share a timestamp with another row. These are intra-file ties, not
duplicated data: a cross-file check found 1,121 repeated rows out of 5.4M (0.002%).

A timestamp-bounded trailing window admits every event stamped `ts[i]`, including those at later
indices. On 300 sampled events at a 1-second window the two definitions disagreed on 55 of 300
windows, with a maximum error of 1.9e-05 against realized-vol values near 1.8e-04. The
index-bounded version agrees with a brute-force sum to 3.0e-16.

## Negative results

**Curve-shape reduction and MSP noise split.** No contribution beyond two raw long rungs.

**Noise share as an execution-timing state variable.** Across 21.6M rows and six sessions: mean
0.530, standard deviation 0.076, intraday profile 0.510 to 0.559 from open to close. Correlation
with spread is -0.11, so it is not a spread proxy, but the variation is too small to time on.

**Bipower variation at packet frequency.** 94.32% of one-event mid returns are exactly zero and
98.37% of adjacent pairs contain a zero, so most product terms vanish. BV/RV is pinned near 0.62
at every horizon and the jump residual is a rescaled RV: trailing RV, BV and the jump part
correlate with forward RV at +0.724, +0.724 and +0.725. A coarser grid is required.

**MSP as a variance benchmark.** The p99.9 one-event return is 20 to 60% smaller than the mid's on
every session checked, but the maximum is larger on every session, and session quadratic variation
ranges from 0.24 to 4.37 times the mid's across six sessions. MSP is never outside the BBO, so
these are amplified real jumps.

**Sub-10ms columns (21 order-event, trade and VPIN features at 1ms and 10ms).** Not measurable on
the contaminated extract: gains of +0.0037, +0.0040, +0.0051, +0.0034 at 8,000 / 15,000 / 30,000 /
60,000 rows a session, with t at 1.30, 2.57, 4.02, 1.85. A different grid at the same nominal
density changed the gain by nearly a factor of two.

**Six further ladder extensions.** Jump and continuous split, downside and upside semivariance,
realized quarticity in the HAR-Q form, event intensity, and four extra rungs at 30s, 60s, 300s and
1800s. All null over the two wide rungs, none surviving Holm. See Ladder saturation above.

**Conclusions withdrawn from earlier versions.** That no feature effect was resolvable, which held
for the contaminated extract and not for the data. And that `wide` was a control demonstrating the
information lay in the shape rather than in additional levels; on clean data `wide` is the result
and the shape is the null.

## Limitations

1. 27 scored sessions from 41 clean ones, spanning two months of one year.
2. ESM6 only. Untested on NQ and RTY.
3. Subsampled to 50,000 rows per session for fitting, from sessions of 5 to 9 million events.
   Ladders and targets are built on the full path first.
4. Two subsample densities and two opening filters, agreeing to within 0.001. This excludes the
   artefacts that invalidated earlier results in this project. It is not an out-of-period test,
   which has not been run.
5. The 120s and 600s rungs were chosen as round extensions, not searched. The optimal pair is
   unknown.
6. No cost or execution translation. R2 is not basis points.
7. The target is log realized volatility throughout, so no result here concerns direction.
8. The opening filter drops 5 seconds. A BBO size filter addresses the cause more directly and is
   untested.

## Reproduction

```
uv run python scripts/vol_shape_shared.py                       # main result
uv run python scripts/vol_shape_shared.py --cap 20000           # density check
uv run python scripts/vol_shape_shared.py --skip-open 300       # opening-filter check
uv run python scripts/vol_shape_1s.py --replicate               # 1-second replication
uv run python scripts/fast_band_es.py --ladder                  # subsample-density curve
```

Column audit: [FEATURE_STORE.md](FEATURE_STORE.md). Terms: [GLOSSARY.md](GLOSSARY.md). Reusable
components in `src/ofv/vol_curve.py`.
