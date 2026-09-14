# Vol ladder

**A trailing 2-minute window improved the forecast on 27 of 27 scored sessions.**

The store's HAR ladder stops at `realized_vol_10s`. My proposal is to add the 2-minute rung. It is
worth +0.0334 out-of-sample R2 over the adopted 67-feature block, and a 10-minute rung takes it to
+0.0370.

## Setup

| item | value |
|---|---|
| store | `ES-2026-04`, `ES-2026-05`, ESM6, 41 sessions |
| split | rolling 14-session train, step 2, 27 scored |
| rows | 50,000 a session, out of 5.8-9.0M |
| baseline | HAR + adopted 63-feature flow block = 67 features |
| model | HistGradientBoostingRegressor, 200 iter, lr 0.05, 31 leaves, fixed both arms |
| target | forward log RV at 1s, 5s, 10s, 30s, rebuilt from the raw mid path |
| windows | bounded by event index, not timestamp. 18.8% of timestamps are tied |
| filters | 5s after open dropped, spread <= 4 ticks, recv-event latency <= 1s |

## Results

| block | 1s | 5s | 10s | 30s | joint | t | sessions up |
|---|---|---|---|---|---|---|---|
| baseline R2 | 0.2391 | 0.3785 | 0.6006 | 0.7308 | | | |
| 2min + 10min | +0.0142 | +0.0302 | +0.0386 | +0.0652 | **+0.0370** | 10.84 | **27/27** |
| 2min alone | | | | | +0.0334 | 10.78 | **27/27** |
| 10min alone | | | | | +0.0270 | 8.81 | |
| time of day (control) | -0.0017 | -0.0022 | -0.0006 | +0.0002 | -0.0011 | -0.16 | 20/27 |

For scale, the adopted flow block is worth +0.060 at 1s over HAR alone.

## Checks

| question | result | verdict |
|---|---|---|
| Does the framework reward column count? | control adds 4 columns, t = -0.16, 20/27 | no |
| Leakage? | windows backward and index-bounded, target from raw mid path, agrees with brute force to 3e-16 | clean |
| Sensitive to measurement choices? | 2 densities x 2 opening filters agree within 0.001. 5s to 5min filter moves +0.0370 to +0.0381 | no |
| Holds on other data? | 430 sessions of 1s data, baseline ladder already to 30min, shape worth +0.0007 | same conclusion |
| Tree artefact? | ridge on HAR 0.3463 to 0.6625, +0.3162, 27/27. Tree +0.0907 same sessions | no |
| Better rung missed? | 6 further extensions over HAR+flow+2 rungs, best +0.0036, none survives Holm | no |
| Independent confirmation? | permutation importance over 69 columns ranks `rv_120s` 2nd, `rv_600s` 3rd | yes |

The six extensions are jump/continuous split, downside/upside split, realized quarticity, event
intensity, and rungs at 30s, 60s, 300s and 1800s.

## Substitution

| block | vs baseline | vs the two raw rungs |
|---|---|---|
| shape (level, slope, curvature) | +0.0249, t 8.59 | t -0.50 |
| noise (RV mid minus RV MSP) | +0.0321, t 11.54 | t +0.14 |

Both were indirect routes to trailing volatility past 10 seconds, which is why the baseline
includes the whole flow block.

## Execution value

Scheduling into the forecast-calm third of the session, 20 sessions, 19 folds, 10s horizon.

| scheduler | vol traded through | vs uniform |
|---|---|---|
| uniform | 2.769e-04 | |
| HAR | 1.767e-04 | -35.5% |
| HAR + flow | 1.742e-04 | -36.6% |
| HAR + flow + 2 rungs | 1.711e-04 | -37.8% |

The rungs add a further -1.75%, range -1.33 to -2.17%, on 19 of 19 folds. Timing risk scales with
vol traded through, and the whole scheduling decision is worth ~0.8 bps a window, so one column is
~0.04 bps a window.

## Implementation

Add `realized_vol_120s`, same event grid and construction as the existing rungs.
`realized_vol_600s` is optional and adds +0.0036. No further rungs.

## Caveats

| caveat | number |
|---|---|
| A longer window holds a bad opening print for 120s of rows against 10s, and the first 120s is 1.28% of session rows against ~0.1% for the first 10s | ~12x more rows contaminated if built on the raw mid path rather than the filtered one used here |
| Window is partial for the first 120s of each session | 1.2-1.3% of rows, 1.3-2.2% of session variance. 600s is ~4.6% of rows |
| No carry across the session boundary | window resets at 08:30 |
| Live state | 40,000-100,000 events against a few thousand for 10s, so a few hundred KB |
| Scored sessions share 12 of 14 training sessions | gains not independent, t overstated, 27/27 not 27 independent trials |
| Ridge on HAR is a weak baseline against a 30s target | part of +0.3162 measures the baseline, not the column |

The column should ship with the price-definition fix in `HFT_REPORT.md`.

## Limits

27 scored sessions, two months of one year, ESM6 only, never across a contract roll, and untested
outside the period that produced it. The store holds April and May, so this unblocks when June
lands. Results hold at 20,000 rows a session as well as 50,000. Holm is applied within each script
rather than across every block tested.

## Rerun

```
uv run python scripts/vol_shape_shared.py            # headline
uv run python scripts/vol_ladder_next.py             # six extensions
uv run python scripts/vol_deployable.py              # linear check, top-k
uv run python scripts/exec_value_wide.py             # execution value
uv run python scripts/vol_shape_1s.py --replicate    # 430-session replication
```
