# The ES feature store: what is safe to use as a predictor

Working note on the columns of the ES feature store. Written because 143 of the 311 in the
extract this project began on are forward-looking, and three families are named in a way that
hides it, so "train on all the features" produces a model that looks excellent and is worthless.

The counts here are for `F:\czhang\features\ES-2026-04-full`. The maintained store at
`F:\intraday\htmicro_features\ES-2026-04` has 524 columns; the same leakage families appear
there, alongside more forward columns of the same kind (`max_mid_drop_*`, `max_mid_run_*`).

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

## Two separate variance problems, in two different stores

Corrected after the fact. This was first written up as one problem and as a property of the
feature store generally. It is two problems, and only the second is in the store other people
read. The measurements were right and the scope was wrong.

### One: the local extract carries stale rows

`\\htaanas02\volume1\flashdata\czhang\features\ES-2026-04-full` is a stale partial build,
311 columns against the maintained store's 524. Its 2026-04-16 file contains **602 rows stamped
to 04-13, 04-14 and 04-15**, with median spreads of 4,041, 370 and 167 ticks against 1.0 tick for
the real rows. They sort first by event time, so the step from them into real data reads as a
583bp one-event move with nothing traded, and that single non-event carries **98.8% of the
session's quadratic variation**.

Two clocks identify them exactly. All 602 have `ts_recv_utc` set to precisely
`2026-04-15 19:00:00.000000000` CT, which is midnight UTC of the file's nominal date: a synthetic
value assigned when the true receive time was missing.

| | rows | median `recv - event` |
|---|---|---|
| real rows | 3,403,528 | **0.1 ms** |
| stray rows | 602 | **10.1 hours** (max 53.2 h) |

Five orders of magnitude apart, so no threshold needs choosing. A receive time landing on a whole
second is exact:

```python
df = df[df["ts_recv_utc"] % 1_000_000_000 != 0]        # matches exactly the 602 rows
```

It is not one bad session. Across the extract's 14 usable sessions, **10 carry stray rows** and
**11 have a handful of rows accounting for over 20% of session variance**, with a median top-ten
share of **38.0%**.

The conclusion is to stop using this copy. The maintained store has 41 usable sessions against
14, 524 columns against 311, and **zero stray rows**.

### Two: the opening instant, which is in the shared store

This one affects other people's work.

Filtering on the RTH flags admits rows in the opening instant where the book is not a market. On
2026-05-06 at **08:30:00.001033**, the bid momentarily shows 7229.25 against an ask of 7331.25, a
spread of 408 ticks, and the next row is back to 1 tick. Receive latency on those rows is normal
at 0.6 ms, so this is a **real book state and a bad price**, not corrupt data.

31 rows out of 5,813,868, every one at `seconds_since_rth_open = 0.000`, carry 62.3% of that
session's measured variance.

| session | rows spread > 50 | all at the open? | top-10 share | filtered | session RV change |
|---|---|---|---|---|---|
| 2026-04-20 | 1 | yes | 35.8% | 2.4% | **-18.9%** |
| 2026-04-24 | 10 | yes | 49.6% | 0.9% | **-28.7%** |
| 2026-04-29 | 26 | yes | 19.8% | 1.8% | -9.9% |
| 2026-05-06 | 31 | yes | 62.3% | 0.8% | **-38.4%** |
| 2026-04-06 | 6 | yes | 4.7% | 0.8% | -2.0% |
| 2026-04-22 | 0 | n/a | 0.2% | 0.2% | 0.0% |

Five of 41 shared-store sessions, so roughly 12%, have a top-ten share above 20%. The median is
0.9%.

### Why the second one matters beyond this project

`realized_vol_*` is computed from this mid and is what HAR uses, and the forward realized-vol
target is built from the same mid. So the contamination sits in the baseline and in the target,
not only in new features.

What it does: inflates absolute R2 and volatility levels on affected sessions, and distorts
anything session-level, such as sorting sessions by volatility, regime labels, or normalising by
session vol. What it probably does not do: change comparative results, since every feature test
in this repo puts two arms on identical rows.

Because latency is normal, this is a **price-definition** problem rather than a data-cleaning one.
The midpoint of a one-sided, barely-quoted book is not a price, and the same would be true on a
live feed.

**1-second sampling hides it entirely.** Across 430 sessions of `data\databento\ES_bbo_1s`,
January 2025 to September 2026, the worst spread is 21 ticks, the largest one-second move is 49.7
bp, the median top-ten share is 4.7%, and no session contains more than one date. Against 408
ticks and 70 bp at packet frequency. Anyone working from 1-second or coarser data would never see
this, which is probably why it has gone unnoticed, and it means only MBO-resolution work needs to
care.

### The fixes

```python
rth = (df["seconds_since_rth_open"] >= 5) & (df["seconds_until_rth_close"] > 0)   # skip the open
rth &= df["ts_recv_utc"] % 1_000_000_000 != 0                                     # stale rows
rth &= df["spread_ticks"] <= 4                                                    # backstop
```

`scripts/vol_shape_shared.py` applies all three. A size filter on the BBO would target the cause
of the second problem more directly than a spread filter, since the underlying issue is an empty
book, and that is untested.

The general lesson survives both corrections: realized variance is a sum of squares, so a single
bad print can be nearly the whole session. The check is cheap. Look at what share of a session's
RV comes from its ten largest returns, and treat anything above a few percent as a problem.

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
