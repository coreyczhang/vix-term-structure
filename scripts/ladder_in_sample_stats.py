"""The volatility ladder scored in the `in_sample_stats.csv` format used by the kb2 feature runs.

WHAT THIS ANSWERS
-----------------
The kb2 feature runs under `blackpearl/kb2/hft_features_<CONTRACT>.zip` report one row per
feature per horizon with columns `feature,horizon,r2,corr,n_obs,abs_corr`, at h in
{1,3,5,10,20,50,100,200} events. This produces the same rows for the HAR ladder plus the proposed
2-minute rung, so the numbers slot into that table instead of sitting in a convention of their own.

THE THREE TARGETS, AND WHY THEY DIFFER
--------------------------------------
Everything here turns on which question is being asked. Three targets appear across this work and
they are not interchangeable.

  A. forward realized volatility, used in the feature-store result (+0.0334)

         collect every mid change in (t, t+H] for H in seconds
         square each, sum them, take the root, take the log

     Asks HOW FAR the price will wander. Squaring discards sign by construction.
     Horizons are wall clock. Scored with a gradient-boosted tree against the training mean.

  B. signed forward mid change, which the kb2 runs score        <- `signed_*` below

         log(mid at row i+h) - log(mid at row i)

     Asks WHICH WAY the price will go. Sign is the entire content.
     Horizons are counted in events. Scored with least squares.

  C. absolute forward mid change, added here                     <- `abs_*` below

         |log(mid at row i+h) - log(mid at row i)|

     Asks HOW FAR, on target B's grid and horizons. This is the closest thing to question A
     that can be asked inside the kb2 convention, and it is the fair test for a volatility
     feature.

WHY THE LADDER SCORES ZERO ON TARGET B
--------------------------------------
`rv_120s` is built by squaring price changes, and squaring destroys sign. The feature returns the
same value whether the last two minutes were a steady climb or a steady fall. Correlating a
sign-blind number against a signed target gives zero on any data, with any model. That is
arithmetic rather than a weak result, and no amount of extra data changes it.

The book features in the kb2 runs predict direction. This one predicts size. They belong on
different targets and they complement each other.

WHY IT WEAKENS EVEN ON TARGET C
-------------------------------
Two reasons, both about the setup rather than the feature.

  The grid. About 97% of raw packet rows carry an unchanged mid, so one event forward is almost
  always a zero move and there is little to predict at short h. The feature-store result ran on
  filtered rows where each observation carries a real price.

  The model. `rv_120s` correlates roughly +0.71 to +0.79 with `rv_10s`. Inside least squares that
  overlap amounts to substitution. A tree can use the two differently because the fit is free to
  bend.

METHOD
------
Univariate rows report the Pearson correlation and its square, which is what an in-sample
single-regressor R2 equals. The two `signal_*` rows fit least squares with an intercept over the
named columns and report the in-sample R2, matching how the existing runs score their combined
signal. Nothing here is out of sample, because the file being matched is not either.

ASSUMPTIONS, AND WHERE THEY BITE
--------------------------------
  Book updates only (`record_type == 1`). Trades are excluded, so the grid is quote revisions.

  Two-sided quotes only. Rows with a zero on either side are dropped, which removes the worst of
  the opening dislocation without a time filter.

  Ordered by `recv_dt`, the receive clock. `exch_dt` would order differently on a handful of rows
  and the choice is not tested here.

  Full session rather than regular hours. Overnight is quiet, which lowers every R2 in the table
  relative to a regular-hours run.

  Horizons are counted in rows. A row is one book update, so h=200 spans a median of 0.58 seconds
  and ranges from 0.14 to 4.5 seconds depending on activity. The horizon is therefore not a fixed
  length of time, and the whole grid sits below one second. A 2-minute trailing window asked about
  the next half second is being tested well outside its range.

  Pooling across sessions before fitting. Session effects are not removed, so a single busy day
  carries more weight than a quiet one.

DATA
----
Reads raw kb2 directly, so it runs unchanged against
`/public/onepipeline/02_intermediate/blackpearl/kb2/` by pointing `--base` at it. Book updates
only (`record_type == 1`), two-sided quotes only, ordered by `recv_dt`.

    uv run python scripts/ladder_in_sample_stats.py --contract ESM6
    uv run python scripts/ladder_in_sample_stats.py --contract NQM6 --base /public/onepipeline/02_intermediate/blackpearl/kb2
"""
from __future__ import annotations

import argparse
import glob
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from ofv.vol_curve import trailing_rv

BASE = r"F:\czhang\kb2_raw"
LADDER = [0.01, 0.1, 1.0, 10.0, 120.0]
HORIZONS = [1, 3, 5, 10, 20, 50, 100, 200]
COLS = ["recv_dt", "record_type", "bP1", "aP1"]


def load_day(fp: str, cap: int):
    df = pd.read_parquet(fp, columns=COLS)
    df = df[(df["record_type"] == 1) & (df["bP1"] > 0) & (df["aP1"] > 0)]
    if len(df) < 100_000:
        return None
    ts = df["recv_dt"].to_numpy("datetime64[ns]").astype("int64")
    mid = ((df["bP1"].to_numpy("float64") + df["aP1"].to_numpy("float64")) / 2.0)
    del df
    order = np.argsort(ts, kind="stable")
    ts, mid = ts[order], mid[order]

    out = {}
    for h in LADDER:
        out[f"rv_{h:g}s"] = trailing_rv(ts, mid, h).astype("float32")

    n = len(mid)
    lg = np.log(np.clip(mid, 1e-12, None))
    for h in HORIZONS:
        d = np.full(n, np.nan)
        d[: n - h] = (lg[h:] - lg[: n - h]) * 1e4          # basis points
        out[f"signed_{h}"] = d.astype("float32")
        out[f"abs_{h}"] = np.abs(d).astype("float32")
    del mid, lg, ts

    d = pd.DataFrame(out).replace([np.inf, -np.inf], np.nan).dropna().reset_index(drop=True)
    del out
    if len(d) < 5_000:
        return None
    if len(d) > cap:
        d = d.iloc[np.linspace(0, len(d) - 1, cap).astype(int)].reset_index(drop=True)
    return d


def combined_r2(X, y):
    """In-sample OLS R2 with an intercept, matching how the existing runs score the signal."""
    A = np.column_stack([np.ones(len(X)), X])
    beta = np.linalg.lstsq(A, y, rcond=None)[0]
    resid = y - A @ beta
    tss = float(np.sum((y - y.mean()) ** 2))
    return float(1.0 - np.sum(resid ** 2) / tss) if tss > 0 else np.nan


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--contract", default="ESM6")
    ap.add_argument("--base", default=BASE)
    ap.add_argument("--cap", type=int, default=200_000)
    ap.add_argument("--days", type=int, default=10)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    files = sorted(glob.glob(os.path.join(args.base, f"kb2_{args.contract}_*.parquet")))[:args.days]
    days = []
    for k, fp in enumerate(files, 1):
        d = load_day(fp, args.cap)
        if d is not None:
            days.append(d)
        print(f"   {k}/{len(files)} {os.path.basename(fp)} kept={len(days)}", flush=True)
    if not days:
        raise SystemExit(f"no usable files for {args.contract} under {args.base}")

    df = pd.concat(days, ignore_index=True)
    del days
    feats = [f"rv_{h:g}s" for h in LADDER]
    har = feats[:-1]
    print(f"\n{args.contract}: {len(files)} files, {len(df):,} pooled rows\n")
    print("Targets, which are not interchangeable:")
    print("  signed  log(mid at i+h) - log(mid at i).  Which way the price goes.")
    print("          This is what the kb2 feature runs score.")
    print("  abs     the absolute value of the same thing.  How far the price goes.")
    print("          Added here, because a volatility feature cannot address a signed target.")
    print("")
    print("  Every rv_* column squares its price changes, so it is blind to sign and returns")
    print("  zero against the signed target on any data with any model. The abs rows are the")
    print("  fair test. The feature-store result (+0.0334) used a third target, forward realized")
    print("  volatility at wall-clock horizons, scored with a tree on filtered rows.\n")

    rows = []
    for kind in ("signed", "abs"):
        for h in HORIZONS:
            y = df[f"{kind}_{h}"].to_numpy("float64")
            n = len(y)
            for c in feats:
                v = df[c].to_numpy("float64")
                r = np.corrcoef(v, y)[0, 1] if v.std() > 0 else np.nan
                rows.append(dict(feature=c, horizon=h, r2=r ** 2, corr=r, n_obs=n,
                                 abs_corr=abs(r), target=kind))
            rows.append(dict(feature="signal_ladder_plus_rv120", horizon=h,
                             r2=combined_r2(df[feats].to_numpy("float64"), y), corr=np.nan,
                             n_obs=n, abs_corr=np.nan, target=kind))
            rows.append(dict(feature="signal_ladder_only", horizon=h,
                             r2=combined_r2(df[har].to_numpy("float64"), y), corr=np.nan,
                             n_obs=n, abs_corr=np.nan, target=kind))

    out = pd.DataFrame(rows)
    path = args.out or f"in_sample_stats_ladder_{args.contract}.csv"
    out.to_csv(path, index=False)

    for kind, label in (("signed", "signed forward mid change"),
                        ("abs", "absolute forward mid change")):
        s = out[out.target == kind]
        print(f"=== {args.contract}: {label} ===")
        print(f"   {'feature':>26s} " + " ".join(f"{f'h={h}':>8s}" for h in HORIZONS))
        for c in feats + ["signal_ladder_only", "signal_ladder_plus_rv120"]:
            v = s[s.feature == c].set_index("horizon")["r2"]
            print(f"   {c:>26s} " + " ".join(f"{v.get(h, np.nan):>8.4f}" for h in HORIZONS))
        a = s[s.feature == "signal_ladder_plus_rv120"].set_index("horizon")["r2"]
        b = s[s.feature == "signal_ladder_only"].set_index("horizon")["r2"]
        print(f"   {'rv120 marginal':>26s} "
              + " ".join(f"{a.get(h, np.nan) - b.get(h, np.nan):>+8.4f}" for h in HORIZONS))
        print()
    print(f"written to {path}")


if __name__ == "__main__":
    main()
