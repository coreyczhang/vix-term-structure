# Volatility features from the ES order book

A feature-research report on the ES message-by-message store. The brief was to find a new
intraday volatility feature for the lab.

There is one, it is simpler than the idea it came from, and finding it required fixing three
data problems first. All three are documented here because two of them affect work that already
exists.

## Summary

**The feature.** HAR's realized-vol ladder in this store stops at `realized_vol_10s`, and that
turns out to be the binding limitation. Adding trailing realized vol at 120 seconds and 600
seconds is worth **+0.0370 out-of-sample R2** over the full 67-feature adopted block, rising to
**+0.0652 at the 30-second horizon**, positive on **27 of 27** scored sessions, t = 10.8, Holm
p = 1.2e-10. For scale, the entire curated 63-feature flow block is worth +0.060 at 1s over HAR
(`FINDINGS.md` section 8); two extra columns add +0.0142 at 1s **on top of** that block.

**The idea it came from is dead.** The project started from a term-structure analogy: reduce the
RV ladder to level, slope and curvature the way a yield curve is reduced, and separately use the
in-house MSP fair value to split observed variance into signal and bid-ask bounce. Measured
against the adopted block, both looked strong (+0.0249 and +0.0321). Measured against the two
raw long rungs, both add **nothing**: t = -0.50 and t = 0.14. Each was an indirect way of
smuggling in trailing volatility past 10 seconds, and the direct way is better.

**Independently replicated.** On 430 usable sessions of 1-second data, 370 of them scored, where
the baseline ladder already ran out to 30 minutes, the shape reduction was worth +0.0007. That near-null was not a weak-data
result; it was the same answer reached from the other direction.

**Three data problems.**

1. 143 of the store's 311 columns are forward-looking, and three families are named to look
   trailing. Using one as a predictor gives an 88.7% out-of-sample direction hit rate that would
   pass a walk-forward and a cross-validation.
2. The local extract this project began on is contaminated on 10 of 14 sessions. The maintained
   shared store is not.
3. In the **shared** store, a handful of rows in the first millisecond after the open carry a
   dislocated book. Because variance is a sum of squares, those few rows reach 62% of a session's
   measured variance and inflate it by up to 38%, on roughly 10 to 14% of sessions. This one
   affects anyone using `realized_vol_*`.

**One defensive check.** Time of day alone does not forecast forward realized volatility at these
horizons, with negative out-of-sample R2 at all four. So the existing forecasting results are not
a restatement of the intraday volatility seasonal, which is the first objection a reviewer raises.

## Why this question

Three things were already established and they narrow the search. Direction is not predictable
beyond the spread at short horizons. Variance is predictable, with the existing forecaster sorting
calm from busy at AUC 0.83 to 0.90. And execution is where a weak signal can still pay, because
the trade is happening anyway.

That points at volatility features rather than directional ones, and at features informing
execution timing rather than generating a return. It also fits the remit: a term structure is a
feature family, not a strategy.

The specific gap was that the lab's volatility features are all **level**. HAR is a ladder of
trailing realized-vol windows fed to the model as levels. Nothing described the **shape** of the
curve, and a steep curve (calm now, building) implies a different execution decision from an
inverted one (a burst decaying) at the same level of volatility.

That reasoning was sound and the conclusion drawn from it was wrong. The ladder's problem was not
that its shape was being discarded. It was that the ladder was too short.

## Data

Three stores, and the distinction between them matters more than it should.

| store | sessions | columns | state |
|---|---|---|---|
| `intraday\htmicro_features\ES-2026-04` and `-05` | 41 usable | 524 | maintained, clean |
| `czhang\features\ES-2026-04-full` | 14 usable | 311 | stale partial build, contaminated |
| `data\databento\ES_bbo_1s` | 430 usable | 1s BBO | clean, Jan 2025 to Sep 2026 |

All on the shared NAS, `\\htaanas02\volume1\flashdata`, mapped as `F:`. The underlying source is
a Databento GLBX.MDP3 pull (`glbx-mdp3-*.mbo.dbn.zst`) held in `intraday\databento`; the feature
columns are computed on top of it and are not Databento's.

This project ran on the middle row for most of its life, which is why the early results were not
reproducible and why so much of this report is about data quality. The first row is what should
be used.

## Design choices

The decisions that shaped the tests, with the reasoning, because most could have gone the other
way.

**The baseline is HAR plus the adopted flow block, not HAR alone.** Beating HAR alone is a much
easier question and not the one that decides whether a feature ships. A feature that beats HAR
but not HAR plus flow is already proxied in production.

**Blocks were fixed before anything was scored.** With 74 untested columns and a few dozen
sessions, an unrestricted search finds something every time.

**Every block was also tested against `wide`, not only against the baseline.** This is the check
that killed the shape and noise ideas. All three blocks derive from the same ladder, so a gain
measured against the baseline alone cannot say whether they are substitutes. They are.

**The forward target is rebuilt from the raw mid path, not read from the store's `fwd_*`
columns.** Originally a consistency choice; it turned out to matter, because it keeps the target
independent of whatever those columns contain.

**Trailing windows are bounded by event index, not timestamp.** With 18.8% tied timestamps a
timestamp-bounded window silently admits same-nanosecond events from later in the stream. The
index-bounded version agrees with a brute-force sum to 3e-16.

**The ladder and target are built on the full event path before subsampling.** Thinning first
would truncate windows at both ends.

**Same model class on both sides of every comparison,** so a gain is the features and not
nonlinearity the baseline could not express.

**Walk-forward by session.** Train on earlier sessions, score later ones, roll. Session-level
generalisation is the honest bar for a feature that would run tomorrow.

**Two densities and two filter settings on every reported result.** Added after a result appeared
at one subsample density and vanished at another. It is the check that decides whether anything
here is believable, it is the reason this report's conclusions changed twice, and it is what
separates the headline result from the two that did not survive.

## The result

41 clean sessions, 27 scored, HAR plus the 67-feature adopted block as the baseline.

| block | 1s | 5s | 10s | 30s | joint | t | Holm p | up |
|---|---|---|---|---|---|---|---|---|
| baseline R2 | 0.2391 | 0.3785 | 0.6006 | 0.7308 | | | | |
| **wide** (120s, 600s rungs) | +0.0142 | +0.0302 | +0.0386 | +0.0652 | **+0.0370** | 10.84 | 1.2e-10 | 27/27 |
| noise (RV mid minus RV MSP) | +0.0122 | +0.0251 | +0.0329 | +0.0580 | +0.0321 | 11.54 | 4.0e-11 | 27/27 |
| shape (slope, curvature) | +0.0087 | +0.0193 | +0.0256 | +0.0457 | +0.0249 | 8.59 | 9.2e-09 | 26/27 |
| tod (the control) | -0.0017 | -0.0022 | -0.0006 | +0.0002 | -0.0011 | -0.16 | 0.87 | 20/27 |

`tod` is the internal control: four extra columns, t = -0.16, one of four horizons up. So the
framework is not simply rewarding column count, which is worth knowing given the size of the
other three.

### Why it is `wide` and not the other two

Measured against `wide` instead of against the baseline:

| arm | vs baseline | vs wide | t | p | up |
|---|---|---|---|---|---|
| wide | +0.0370 | | | | |
| wide + shape | +0.0370 | **-0.0001** | -0.50 | 0.62 | 11/27 |
| wide + noise | +0.0371 | **+0.0000** | 0.14 | 0.89 | 15/27 |
| wide + shape + noise | +0.0374 | +0.0003 | 1.40 | 0.17 | 16/27 |

The shape block is fitted across a ladder running to 600s, and the noise block includes a 120s
rung. Both therefore carry trailing volatility beyond 10 seconds regardless of whether the curve
fit or the MSP denoising contributes anything. Hand the model that information as two raw rungs
and both constructions become worthless.

The ordering follows: `wide` (most direct) beats `noise` beats `shape` (least direct). That is
what you would expect if the whole effect is "the ladder is too short."

### Most of it is the 2-minute rung

Entering the two rungs separately, at both skip settings:

| block | 5s skip after the open | 300s skip |
|---|---|---|
| 120s rung alone | +0.0334 (t = 10.78) | +0.0351 (t = 10.42) |
| 600s rung alone | +0.0270 (t = 8.81) | +0.0272 (t = 8.55) |
| both | +0.0370 (t = 10.84) | +0.0381 (t = 10.99) |

The 120-second rung alone delivers about 90% of the pair's gain, and adding 600s on top is worth
roughly +0.0036. The two overlap heavily, which is what two trailing windows of the same series
should do: 0.0334 plus 0.0270 is 0.0604 against a joint 0.0370.

So the recommendation simplifies. If one column is added, make it trailing realized volatility at
two minutes. The second rung is a small extra.

### It survives every check that killed the earlier results

Three settings, chosen because each is a way an earlier result in this project turned out to be
an artefact.

| setting | `wide` gain | t | 120s alone | 600s alone |
|---|---|---|---|---|
| 50,000 rows a session, 5s skip | +0.0370 | 10.84 | +0.0334 | +0.0270 |
| 50,000 rows a session, 300s skip | +0.0381 | 10.99 | +0.0351 | +0.0272 |
| 20,000 rows a session, 5s skip | +0.0371 | 10.05 | +0.0333 | +0.0275 |

**Subsample density.** This is the check that turned the sub-10ms band from apparently
significant into noise, where the gain moved by more than its own size between densities. Here a
2.5-fold change in density moves the result by 0.0001, from +0.0370 to +0.0371.

**The opening filter.** Dropping the first 5 minutes rather than the first 5 seconds moves it to
+0.0381. So this is not an artefact of the opening dislocation documented below, which was the
obvious worry given that dislocation inflates session variance by up to 38% on some sessions.

**The `tod` control stays null at all three settings**, at t = -0.16, +0.06 and +0.32.

The nested nulls hold too, though with one honest wrinkle. At 20,000 rows the shape block adds
+0.0003 over `wide` with t = 1.79 against -0.0001 and t = -0.50 at 50,000 rows. The sign flips
and neither reaches significance, which is what a zero effect looks like when you measure it
twice.

### The independent replication

`vol_shape_1s.py`, 430 usable sessions of 1-second data, 370 scored. Its baseline was the full
six-rung ladder **including 300s, 900s and 1800s**, so the long-horizon information was already
present. Against that, the shape block was worth +0.0003 to +0.0014, surviving Holm at three of
four horizons on 63 to 66% of sessions: statistically real, economically nil.

Two datasets, opposite baselines, same conclusion. Long-horizon trailing volatility is what
matters; the shape reduction adds nothing once you have it.

A second finding from that run: a block of BBO size, count and spread state is **negative** at
every horizon (-0.0024 to -0.0143), most likely the same level-extrapolation trap that killed the
MSP features in `FINDINGS.md` sections 7 and 8.

### The time-of-day defence

Levels rather than gains, over the same scored sessions.

| horizon | time of day alone | HAR | HAR+FLOW |
|---|---|---|---|
| 1s | -0.1531 | 0.1445 | 0.2010 |
| 5s | -0.0650 | 0.2116 | 0.3172 |
| 10s | -0.0296 | 0.3040 | 0.3973 |
| 30s | -0.0401 | 0.3405 | 0.4097 |

Negative at every horizon, so worse than predicting the training mean. The intraday pattern moves
enough session to session that a model fitted on earlier sessions' clock generalises worse than a
constant. Replicated at two densities and with and without the filters.

## The data problems

### Forward-looking columns

143 of 311 columns are forward-looking: 13 families on one horizon grid of 1ms, 3ms, 10ms, 100ms,
300ms, 1s, 3s, 10s, 30s, 45s, 60s, at 11 columns each. Eight are obvious from the name (`fwd_*`)
and two are conventional (`up_*`, `dn_*`). Three are not:

    mid_ret_*    micro_ret_*    signed_ticks_*

`signed_ticks_1s` reads as a one-second order-flow measure, which is exactly the sort of thing
you reach for as a feature. It is the forward return: `mid_ret_1s` correlates +1.0000 with
`(fwd_mid_1s - mid) / mid` with mean and standard deviation matching to three decimals. Verified
on three sessions across two months.

On one session with a 60/40 time split, nine legitimate features against the same nine plus the
matched forward column:

| target | 9 legitimate | plus the forward column |
|---|---|---|
| direction over the next 10s | 57.7% | **88.7%** |
| size of the next 10s move, R2 | +0.2715 | **+1.0000** |

The direction figure is the dangerous one: 88.7% out of sample with nothing visibly wrong. The
genuine direction result in this project is also near 88%, so the two are easy to confuse.

**Nothing in the repo was affected.** All 85 columns across the named feature families are
backward or contemporaneous, the target is built from the raw mid path, and the directional
scripts use `mid_ret_*` as their target, which is the correct use.

The safe rule is to exclude by prefix rather than by inspection:

```python
FORWARD_PREFIXES = ("fwd_", "up_", "dn_", "mid_ret_", "micro_ret_", "signed_ticks_")
```

Two other groups waste time. All 16 `cross_*` peer columns are 100% null on every session
checked, so a `dropna` across them silently empties the sample. The `msp_*_minus_ema_*` columns
have standard deviations of 4e8 to 1e9; they are levels, and a tree will split on them and then
extrapolate.

### The local extract is contaminated; the shared store is not

| | shared ES-2026-04/05 | local ES-2026-04-full |
|---|---|---|
| sessions | 41 | 14 |
| sessions with stray rows | **0** | **10** |
| sessions with top-10 rows over 20% of variance | 5 (12%) | **11 (79%)** |
| median top-10 share | **0.9%** | **38.0%** |
| worst one-event move | 70 bp | **583 bp** |

The local extract's 2026-04-16 file contains 602 rows stamped to 04-13, 04-14 and 04-15, with
median spreads of 4,041, 370 and 167 ticks against 1.0 tick for the real rows. They sort first by
event time, and the step from them into real data is a 583bp "move" with nothing traded, which
carries **98.8% of that session's quadratic variation**.

Two clocks identify them exactly. All 602 have `ts_recv_utc` set to precisely
`2026-04-15 19:00:00.000000000` CT, which is midnight UTC of the file's nominal date: a synthetic
value assigned when the true receive time was missing.

| | rows | median `recv - event` |
|---|---|---|
| real rows | 3,403,528 | **0.1 ms** |
| stray rows | 602 | **10.1 hours** (max 53.2 h) |

So a receive time landing on a whole second identifies them with no threshold to choose:

```python
df = df[df["ts_recv_utc"] % 1_000_000_000 != 0]        # matches exactly the 602
```

The practical conclusion is to stop using the local copy. The shared store has three times the
sessions, 524 columns instead of 311, and none of this.

### The opening dislocation, which is in the shared store

This is the one that affects other people's work.

Filtering on the RTH flags admits rows in the opening instant where the book is not a market. On
2026-05-06, at **08:30:00.001033**, the bid momentarily shows 7229.25 against an ask of 7331.25,
a spread of 408 ticks, and the next row is back to 1 tick. Receive latency on those rows is normal
at 0.6 ms, so this is a **real book state and a bad price**, not corrupt data.

31 rows out of 5,813,868, all at `seconds_since_rth_open = 0.000`, carry 62.3% of that session's
measured variance.

| session | rows with spread > 50 | all at the open? | top-10 share | filtered | session RV change |
|---|---|---|---|---|---|
| 2026-04-20 | 1 | yes | 35.8% | 2.4% | **-18.9%** |
| 2026-04-24 | 10 | yes | 49.6% | 0.9% | **-28.7%** |
| 2026-04-29 | 26 | yes | 19.8% | 1.8% | -9.9% |
| 2026-05-06 | 31 | yes | 62.3% | 0.8% | **-38.4%** |
| 2026-04-06 | 6 | yes | 4.7% | 0.8% | -2.0% |
| 2026-04-22 | 0 | n/a | 0.2% | 0.2% | 0.0% |

Since `realized_vol_*` is computed from this mid and is what HAR uses, and the forward target
comes off the same mid, this is in the baseline and in the target rather than only in new
features.

What it does: inflates absolute R2 and volatility levels on affected sessions, and distorts
anything session-level (sorting days by volatility, regime labels, normalising by session vol).
What it probably does not do: change comparative results, since every feature test puts two arms
on identical rows.

Because latency is normal, this is a price-definition problem rather than a data-cleaning one.
The midpoint of a one-sided, barely-quoted book is not a price, and the same would be true on a
live feed. Dropping the first seconds after the open is the fix used here.

**1-second sampling hides it entirely.** Across 430 sessions of the 1-second store the worst
spread is 21 ticks and no session has a move over 50 bp, against 408 ticks and 70 bp at packet
frequency. Anyone working from 1-second or coarser data would never see it, which is probably why
it has gone unnoticed, and it means only MBO-resolution work needs to care.

### Tied timestamps

`ts_event_utc` is not a unique key: 18.8% of RTH rows on 2026-04-07 share a timestamp with
another row. These are intra-file ties, not duplicated data (a cross-file check found 1,121
repeated rows out of 5.4M, 0.002%).

A trailing window defined by comparing timestamps picks up every event stamped `ts[i]`, including
those at a later index, which have not happened yet from `i`'s point of view. On 300 sampled
events at a 1-second window the timestamp-bounded version disagreed with the index-bounded one on
55 of 300 windows, with a maximum error of 1.9e-05 against realized-vol values around 1.8e-04.
The index-bounded version agrees with a brute-force sum to 3.0e-16.

## Things that did not work

Recorded because they cost time and would cost the next person the same.

**The curve-shape reduction and the MSP noise split.** Both add nothing over two raw long rungs.
This was the differentiated idea and the framing of the whole project, so it is the main casualty.

**The noise share as an execution-timing signal.** The obvious commercial use of the noise split
is a state variable saying when the mid is mostly flicker. Across 21.6M rows and six sessions it
barely varies: mean 0.530, standard deviation 0.076, and an intraday profile running only 0.510
to 0.559 from open to close. Not simply the spread in disguise (correlation -0.11), but that does
not rescue it.

**Bipower variation at packet frequency.** The standard jump-robust estimator is invalid here:
94.32% of one-event mid returns are exactly zero and 98.37% of adjacent pairs contain a zero, so
nearly every product term vanishes. BV/RV pins at about 0.62 regardless of horizon and the jump
residual is a rescaled RV, carrying no separate information (trailing RV, BV and the jump part
all correlate with forward RV at +0.724, +0.724, +0.725). It needs a coarser grid.

**MSP as a variance benchmark.** MSP denoises the body of the return distribution, with a p99.9
one-event return 20 to 60% smaller than the mid's on every session checked. But its maximum
return is larger on every session, and session quadratic variation runs 0.24 to 4.37 times the
mid's across six sessions. It is never outside the BBO, so these are amplified real jumps. Good
denoiser of typical conditions, not a drop-in variance benchmark.

**The store's untested sub-10ms columns.** 21 order-event, trade and VPIN features at 1ms and
10ms. Not measurable on the contaminated extract: the gain ran +0.0037, +0.0040, +0.0051, +0.0034
at 8,000 / 15,000 / 30,000 / 60,000 rows a session with t swinging 1.30, 2.57, 4.02, 1.85, and
taking a different grid at the same nominal density changed it by nearly a factor of two.

**Conclusions this report previously reached and withdrew.** Two are worth recording. It claimed
that no feature effect was resolvable at all, which was true of the contaminated extract and not
of the data. And it used `wide` as a control demonstrating that the information was in the shape
rather than in more levels, which was exactly backwards: on clean data `wide` is the result and
the shape is the null.

## Limitations

1. **27 scored sessions** on the strict test, from 41 clean ones in two months of one year.
2. **One instrument, one contract month.** ESM6 only. Nothing checked on NQ or RTY.
3. **Subsampled to 50,000 rows per session** for fitting, from sessions of 5 to 9 million events.
   Ladders and targets are built on the full path first, so windows are never truncated, but the
   subsample choice demonstrably moves estimates of this size.
4. **Three robustness settings, not more.** Two subsample densities and two opening filters, all
   reported above and all agreeing to within 0.001. That is enough to rule out the specific
   artefacts that killed the earlier results in this project, and it is not the same as testing
   the result out of sample on a different period, which has not been done.
5. **The 120s and 600s rungs are not tuned.** They were chosen as round extensions of the ladder,
   not searched, which is deliberate given the sample but means the best pair is unknown.
6. **No cost or execution translation.** R2 is not basis points.
7. **The target is log realized volatility throughout,** so nothing here speaks to direction.
8. **The opening filter drops 5 seconds,** chosen because the dislocation sits inside the first
   one. A size-based filter on the BBO would target the cause more directly and is untested.

## Reproduce

```
uv run python scripts/vol_shape_shared.py                       # the result, on the clean store
uv run python scripts/vol_shape_1s.py --replicate               # the independent replication
uv run python scripts/fast_band_es.py --ladder                  # the subsample-density check
uv run python scripts/vol_term_structure_es.py --cap 60000      # the original, on the local extract
```

Supporting notes: [FEATURE_STORE.md](FEATURE_STORE.md) for the full column audit. Reusable pieces
in `src/ofv/vol_curve.py`.
