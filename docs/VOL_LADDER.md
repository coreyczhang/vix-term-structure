# Vol ladder

**A trailing 2-minute window improved the forecast on 27 of 27 scored sessions.**

The store's HAR ladder stops at `realized_vol_10s`. My proposal is to add the 2-minute rung. It is
worth +0.0334 out-of-sample R2 over the adopted 67-feature block, and a 10-minute rung takes it to
+0.0370.

## Setup

- Store: `ES-2026-04` and `ES-2026-05`, ESM6, 41 sessions.
- Split: rolling 14-session train, step 2, 27 scored.
- Rows: 50,000 a session, out of 5.8 to 9.0 million.
- Baseline: HAR plus the adopted 63-feature flow block, 67 features.
- Model: HistGradientBoostingRegressor, 200 iterations, lr 0.05, 31 leaves, held fixed on both arms.
- Target: forward log RV at 1s, 5s, 10s and 30s, rebuilt from the raw mid path.
- Windows: bounded by event index rather than timestamp, since 18.8% of timestamps are tied.
- Filters: first 5s after the open dropped, spread at most 4 ticks, recv minus event latency at
  most 1s.

## Results

| block | 1s | 5s | 10s | 30s | joint | t | sessions positive |
|---|---|---|---|---|---|---|---|
| baseline R2 | 0.2391 | 0.3785 | 0.6006 | 0.7308 | | | |
| 2min + 10min | +0.0142 | +0.0302 | +0.0386 | +0.0652 | **+0.0370** | 10.84 | **27/27** |
| 2min alone | | | | | +0.0334 | 10.78 | **27/27** |
| 10min alone | | | | | +0.0270 | 8.81 | |
| time of day (control) | -0.0017 | -0.0022 | -0.0006 | +0.0002 | -0.0011 | -0.16 | 20/27 |

For scale, the adopted flow block is worth +0.060 at 1s over HAR alone.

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
vol traded through, and the whole scheduling decision is worth about 0.8 bps a window, so one
column is about 0.04 bps a window.

## Checks

- **Does the framework reward column count?** No. The time-of-day control adds four columns for t
  of -0.16 on 20 of 27 sessions.
- **Leakage?** Clean. Windows look only backward and are index-bounded, the target comes from the
  raw mid path, and the implementation agrees with a brute-force sum to 3e-16.
- **Sensitive to measurement choices?** No. Two subsample densities by two opening filters agree
  within 0.001, and stretching the opening filter from 5s to 5min moves +0.0370 to +0.0381.
- **Holds on other data?** Yes. 430 sessions of 1-second data, whose baseline ladder already runs
  to 30 minutes, give the same conclusion with the shape reduction worth +0.0007.
- **Tree artefact?** No. Ridge on HAR goes from 0.3463 to 0.6625 at 30s, a gain of +0.3162 on 27
  of 27, against +0.0907 for the tree on the same sessions.
- **Better rung missed?** No. Six further extensions scored over HAR plus flow plus the two rungs
  give a best of +0.0036 and none survives Holm. They are the jump and continuous split, the
  downside and upside split, realized quarticity, event intensity, and rungs at 30s, 60s, 300s and
  1800s.
- **Independent confirmation?** Yes. Permutation importance over all 69 columns ranks `rv_120s`
  second and `rv_600s` third, behind only `realized_vol_10s`.

## Implementation

- Add `realized_vol_120s`, same event grid and construction as the existing rungs.
- `realized_vol_600s` is optional and adds +0.0036.
- No further rungs.
- Ship it with the price-definition fix in `HFT_REPORT.md`.

## Caveats

- A longer window holds a bad opening print for 120s of rows against 10s. The first 120s is 1.28%
  of session rows against about 0.1% for the first 10s, so the new column would spread that
  contamination over roughly twelve times as many rows if built on the raw mid path rather than
  the filtered one used here.
- The window is partial for the first 120s of each session, covering 1.2 to 1.3% of rows and 1.3
  to 2.2% of session variance. For 600s it is about 4.6% of rows.
- Nothing carries across the session boundary. The window resets at 08:30.
- Live state runs 40,000 to 100,000 events against a few thousand for the 10s window, so a few
  hundred KB.
- Scored sessions share 12 of their 14 training sessions, so the gains are not independent, t is
  overstated, and 27 of 27 is not 27 independent trials.
- Ridge on HAR is a weak baseline against a 30s target, so part of the +0.3162 measures the
  baseline rather than the column.

## Limits

- 27 scored sessions, two months of one year, ESM6 only, never across a contract roll.
- Untested outside the period that produced it. The store holds April and May, so this unblocks
  when June lands.
- Results hold at 20,000 rows a session as well as 50,000.
- Holm is applied within each script rather than across every block tested.

## Rerun

```
uv run python scripts/vol_shape_shared.py            # headline
uv run python scripts/vol_ladder_next.py             # six extensions
uv run python scripts/vol_deployable.py              # linear check, top-k
uv run python scripts/exec_value_wide.py             # execution value
uv run python scripts/vol_shape_1s.py --replicate    # 430-session replication
```
