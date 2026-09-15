"""The volatility ladder scored in the `in_sample_stats.csv` format used by the kb2 feature runs.

The existing runs under `blackpearl/kb2/hft_features_<CONTRACT>.zip` report one row per feature per
horizon with columns `feature,horizon,r2,corr,n_obs,abs_corr`, at h in {1,3,5,10,20,50,100,200}
events. This produces the same rows for the HAR ladder plus the proposed 2-minute rung, so the
numbers slot into that table rather than sitting in their own convention.

Reads raw kb2 directly, so it runs unchanged against
`/public/onepipeline/02_intermediate/blackpearl/kb2/` by pointing `--base` at it.

Two target sets, because the existing features and this one answer different questions.

    signed    forward mid change at h events, which is what the existing runs score
    abs       its absolute value, which is what a volatility measure can address

A trailing volatility column is symmetric in sign, so the signed rows are expected near zero. They
are reported anyway, since leaving them out would hide the comparison that matters.

    uv run python scripts/ladder_in_sample_stats.py --contract ESM6
    uv run python scripts/ladder_in_sample_stats.py --contract ESM6 --base /public/onepipeline/02_intermediate/blackpearl/kb2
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
