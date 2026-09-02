# The ES feature store: what is safe to use as a predictor

Working note on the 311 columns in `F:\czhang\features\ES-2026-04-full`. Written because 143 of
them are forward-looking and three families are named in a way that hides it, so "train on all
the features" produces a model that looks excellent and is worthless.

Nothing here is a criticism of the store. It was built to hold both the inputs and the targets,
which is the right design. The problem is only that the column names do not mark the boundary,
and the boundary is not where you would guess.

## The count

| group | columns | use |
|---|---|---|
| forward-looking | 143 | targets only, never predictors |
| metadata, prices, book state | 9 | joins, filters, target construction |
| legitimate predictors | 159 | features |
| total | 311 | |

Of the 159 legitimate predictors, 85 are already in the named families in
`src/ofv/families.py`. The other 74 were untested until `scripts/fast_band_es.py`.

## The trap

The forward columns share one horizon grid: 1ms, 3ms, 10ms, 100ms, 300ms, 1s, 3s, 10s, 30s,
45s, 60s. Thirteen families sit on that grid, at 11 columns each, which is where the 143 comes
from.

Eight of the thirteen are obvious from the name:

    fwd_bid  fwd_ask  fwd_mid  fwd_micro  fwd_v  fwd_vp  fwd_n  fwd_vwap

Two more are clear enough once you know the convention, being the up and down move indicators:

    up_*  dn_*

The remaining three are the trap:

    mid_ret_*  micro_ret_*  signed_ticks_*

Those names read as trailing returns and trailing signed order flow. `signed_ticks_1s`
especially sounds like a one-second order-flow measure, which is exactly the sort of thing you
would reach for as a feature. It is the forward return.

Verified on 2026-04-06, 5.2M rows, against the mid path:

| check | correlation |
|---|---|
| `mid_ret_1s` against `(fwd_mid_1s - mid) / mid` | +1.0000 |
| `mid_ret_10s` against `(fwd_mid_10s - mid) / mid` | +1.0000 |
| `signed_ticks_1s` against `mid_ret_1s` | +1.0000 |
| `up_1s` against `mid_ret_1s > 0` | +0.9336 |

Not merely correlated. `mid_ret_1s` has mean +2.410e-06 and sd 1.019e-04 against the forward
move's +2.416e-06 and 1.019e-04. It is the same series.

For contrast, on the same rows a genuinely trailing feature looks nothing like this:
`ofi_1s` against `mid_ret_1s` is -0.04.

## What the leak buys you

One day, 5.2M rows, train on the first 60% and test on the last 40%. Nine legitimate book and
flow features, then the same nine plus the matched-horizon forward column:

| target | 9 legitimate features | plus the forward column |
|---|---|---|
| direction over the next 1s | 74.4% | 86.3% |
| direction over the next 10s | 57.7% | **88.7%** |
| size of the next 1s move, R2 | +0.2002 | **+1.0000** |
| size of the next 10s move, R2 | +0.2715 | **+1.0000** |

R2 of exactly 1.0000 because the feature is the target. The direction number is the one to
watch: 88.7% out of sample, on a proper time split, with no obvious sign of anything wrong. It
would survive a walk-forward. It would survive a cross-validation. It is entirely an artefact of
one column name.

## Two other columns that will waste your time

**The `cross_*` families are empty.** All 16 columns (`cross_mid_ret_p1_*`,
`cross_mid_ret_p2_*`, `cross_micro_ret_p1_*`, `cross_micro_ret_p2_*`) are 100% null on every day
checked. The peer feed was never wired into the builder. They are not dangerous, but a
`dropna()` across them silently deletes the entire sample, which is a confusing failure. The
cross-asset work in this repo goes through `src/ofv/peer.py` and `align.py` instead, which build
peer series from separate aligned pulls.

**The `msp_*_minus_ema_*` columns extrapolate.** Standard deviations of 7.4e8 and 2.7e9 on
`msp_l1_minus_ema_msp_l1_3s` and `..._60s`. These are level-like and a tree model will happily
split on them and then fail out of sample. `FINDINGS.md` sections 7 and 8 record dropping them
from the adopted block; the scale is the reason.

## Was anything in this repo already affected?

Audited, and no. The separation was handled correctly before this note existed:

- `src/ofv/families.py`, all 85 columns across the eight families, is backward or
  contemporaneous. No forward column appears in any family.
- `src/ofv/features.py` builds its target from the raw `ts_event_utc` and `mid` path through
  `forward_rv.log_rv_target`, rather than reading the store's `fwd_*` columns. It also subsamples
  after building the target, so truncating rows never truncates a forward window.
- `scripts/directional_es.py` and `scripts/directional_alpha.py` use `mid_ret_*` and
  `signed_ticks_*` as `TARGETS`. That is the correct use of those columns.

So the intraday results in `FINDINGS.md` stand. The `~88%` direction figure in the README is a
real prediction of a forward column from backward features, not a leak, which is worth stating
plainly because the number happens to be close to what the leak produces.

## The RTH flags are not enough: degenerate books dominate realized variance

This is the one to fix first, because it sits underneath the volatility work rather than beside
it.

Filtering on `seconds_since_rth_open >= 0` and `seconds_until_rth_close > 0` still admits rows
where the book is not a market. Just after the open the BBO can be size 1 against size 2 with a
spread of thousands of ticks, and the midpoint of that is not a price. Here is 2026-04-16, row
63 of 3.4M, times in Chicago:

| time | mid | bid | ask | bid size | ask size | spread (ticks) |
|---|---|---|---|---|---|---|
| 08:42:25.802 | 7434.12 | 6951.50 | 7916.75 | 1 | 2 | 3861 |
| 08:44:04.368 | 7013.38 | 6951.50 | 7075.25 | 1 | 1 | 495 |

The mid falls 421 points, a log return of -0.0583, or 583 basis points in one event. Nothing
traded. The ask simply improved from 7916.75 to 7075.25 as the book filled in after the open,
and the midpoint of a 3,861-tick spread re-centred. That single non-event carries **98.8% of the
day's entire quadratic variation**, and the session's apparent mid range of 7013 to 7434 is
almost entirely this artefact.

That day's spread distribution: median 1.0 tick, p99.9 3.0 ticks, maximum 4,162 ticks. 723 rows,
0.021% of the session, have a spread wider than 20 ticks.

### What it does to realized variance

Realized variance is a sum of squares, so a handful of these rows dominates it. Across eight
April days, the ten largest of roughly four million one-event returns carry between 2% and 99%
of the session's realized variance, and the share tracks the largest single tick almost exactly.

Dropping rows with `spread_ticks > 4`, which is a median of **0.044% of rows**:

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

Median top-10 share falls from 55.8% to 0.9%. Median jump share, measured by bipower variation
on a 60-second grid, falls from 63.1% to 10.4%, which is where the literature puts equity index
futures, so the filter looks correct rather than over-aggressive. On 2026-04-16 the measured
session volatility falls by a factor of 9.1 after removing 0.04% of rows.

### Why it matters for everything else

The store's `realized_vol_*` columns are computed from this mid, and those columns are HAR, the
benchmark every forecasting result in this repo is measured against. The forward realized-vol
target is built from the same mid. So the contamination is in the baseline and in the target, not
only in new features.

What it probably does **not** do is flip the comparative results in `FINDINGS.md`. Every
comparison there puts two arms on identical rows, so both arms see the same contaminated data and
the contamination mostly adds noise rather than favouring one side. What it does do:

1. **Absolute R2 and volatility levels are unreliable** on affected days.
2. **It inflates the day-to-day variance of any measured gain**, which is the most likely reason
   the shape and noise blocks in `VOL_TERM_STRUCTURE.md` sit at p of 0.09 and 0.14 with a
   consistent sign. If the contamination is injecting variance, filtering should raise those t
   statistics rather than change the point estimates much.
3. It is a candidate explanation for the subsample instability in `fast_band_es.py --ladder`,
   where the same nominal density gave gains differing by a factor of two depending on the grid.
   A grid that lands near one of these rows fits something different.

### The fix

```python
rth = (df["seconds_since_rth_open"] >= 0) & (df["seconds_until_rth_close"] > 0)
rth &= df["spread_ticks"] <= 4          # median is 1.0, p99.9 is 3.0
```

`scripts/vol_term_structure_es.py --max-spread 4` applies it. A size filter on the BBO would
probably be a better instrument than the spread, since the underlying problem is an empty book,
and that has not been tested.

## Tied timestamps make "backward-looking" ambiguous

`ts_event_utc` is not a unique key. On 2026-04-07, 18.8% of RTH rows share a timestamp with
another row. These are intra-file ties, several events stamped to the same nanosecond, not
duplicated data: a cross-file check found 1,121 repeated rows out of 5.4M, 0.002%, so nothing is
double-counted.

The ties matter for any feature computed over a trailing window. If the window is defined by
comparing timestamps, as in

```python
mask = (ts >= ts[i] - horizon) & (ts <= ts[i])      # wrong
```

then for event `i` the mask picks up every event stamped `ts[i]`, including the ones that sit at
a **later index** in the stream. Those events have not happened yet from `i`'s point of view, so
the feature is very slightly forward-looking. Bounding by index instead fixes it:

```python
lo = np.searchsorted(ts, ts[i] - horizon, side="left")
window = slice(lo, i + 1)                           # right
```

Measured on 300 sampled events at a 1-second window, the difference is not academic. The
timestamp-masked version disagrees with the index-bounded one on 55 of 300 windows, with a
maximum error of 1.9e-05 against realized-vol values around 1.8e-04, so roughly 10% on the
affected rows. The index-bounded version agrees with a brute-force sum to 3.0e-16, which is
machine precision.

`src/ofv/vol_curve.py` bounds by index. This is worth checking in anything else that builds a
window from raw timestamps.

## The safe way to read the store

Exclude by prefix, not by inspection:

```python
FORWARD_PREFIXES = ("fwd_", "up_", "dn_", "mid_ret_", "micro_ret_", "signed_ticks_")
predictors = [c for c in cols if not c.startswith(FORWARD_PREFIXES)]
```

Then drop the nine metadata and price-state columns (`ts_event_utc`, `ts_recv_utc`,
`ts_chicago`, `mid`, `micro`, `bbo_bid`, `bbo_ask`, `bbo_bid_sz`, `bbo_ask_sz`) from the feature
set, and the constants (`front_month`, `packet_number`, and `session`, which takes three values
but is effectively constant within RTH).

Two checks worth keeping in any feature script, both cheap:

1. **Correlate every candidate against the target at the matched horizon before fitting
   anything.** Anything above about 0.9 is the target wearing a different name.
2. **Look at the standard deviation.** Anything at 1e8 is a level, not a feature.

## Reproduce

```
uv run python scripts/fast_band_es.py          # the untested families, with the exclusion applied
```

The audit numbers above come from `2026-04-06` and were checked against `2026-04-07` and
`2026-05-11`, which agree.
