"""The extended HAR ladder evaluated in the hft-features house format.

The feature-store work scored a volatility target with a gradient-boosted tree on wall-clock
horizons. `hft-features` scores a signed forward log return with OLS on event horizons, reporting
univariate Pearson correlation and out-of-sample R2 against zero. This runs the ladder through the
second convention so the numbers sit next to the existing feature findings.

The distinction that matters, and it should be said before any table is read. The book features in
that repo predict **direction**. A trailing realized-volatility column predicts **magnitude**. A
magnitude feature correlates near zero with a signed return by construction, so this reports both
targets:

    log_return      signed forward log mid return at h events, the house target
    abs_log_return  its absolute value, which is what a volatility feature can address

Data is kb2-format capture under `tdesauty\\kb2_clean`, which carries ES, NQ, RTY and YM on
matching dates. The `/public/onepipeline/02_intermediate/blackpearl/kb2/` path the repo cites is a
Linux mount not reachable from this machine.

    uv run python scripts/ladder_hft_format.py --inst ES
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

BASE = r"F:\tdesauty\kb2_clean"
ROOTS = {"ES": ["ESM6", "ESU6"], "NQ": ["NQM6", "NQU6"],
         "RTY": ["RTYM6", "RTYU6"], "YM": ["YMM6", "YMU6"]}
HAR = [0.01, 0.1, 1.0, 10.0]                       # the store's ladder, in seconds
EXTRA = [120.0]                                     # the proposed rung
HORIZONS = [5, 10, 20, 50, 100, 500, 1000]          # events, as the house format uses
RTH = (8 * 3600 + 30 * 60, 15 * 3600)
EPS = 1e-12


def feat_cols():
    return [f"rv_{h:g}s" for h in HAR], [f"rv_{h:g}s" for h in EXTRA]


def load_day(fp: str, cap: int):
    df = pd.read_parquet(fp, columns=["ts_ns", "bid_1_price", "ask_1_price"]).dropna()
    if len(df) < 100_000:
        return None
    ts = df["ts_ns"].to_numpy("int64")
    mid = ((df["bid_1_price"].to_numpy("float64") + df["ask_1_price"].to_numpy("float64")) / 2.0)
    del df
    sec = (((ts // 1_000_000_000) % 86400) - 5 * 3600) % 86400
    keep = (sec >= RTH[0]) & (sec <= RTH[1])
    ts, mid = ts[keep], mid[keep]
    if len(ts) < 50_000:
        return None

    out = {}
    for h in HAR + EXTRA:
        out[f"rv_{h:g}s"] = trailing_rv(ts, mid, h).astype("float32")

    n = len(mid)
    lg = np.log(np.clip(mid, EPS, None))
    for h in HORIZONS:
        r = np.full(n, np.nan)
        r[: n - h] = lg[h:] - lg[: n - h]
        out[f"ret_{h}"] = (r * 1e4).astype("float32")          # in basis points
        out[f"abs_{h}"] = np.abs(r * 1e4).astype("float32")
    del mid, lg, ts

    d = pd.DataFrame(out).replace([np.inf, -np.inf], np.nan).dropna().reset_index(drop=True)
    if len(d) < 5_000:
        return None
    if len(d) > cap:
        d = d.iloc[np.linspace(0, len(d) - 1, cap).astype(int)].reset_index(drop=True)
    return d


def ols_fit(X, y):
    """Least squares with an intercept. Returns the coefficient vector."""
    A = np.column_stack([np.ones(len(X)), X])
    return np.linalg.lstsq(A, y, rcond=None)[0]


def ols_pred(b, X):
    return b[0] + X @ b[1:]


def r2_vs_zero(y, p):
    """The house convention. A return's unconditional mean is zero, so zero is the benchmark."""
    den = float(np.sum(y ** 2))
    return float(1.0 - np.sum((y - p) ** 2) / den) if den > 0 else np.nan


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--inst", default="ES", choices=list(ROOTS))
    ap.add_argument("--sessions", type=int, default=24)
    ap.add_argument("--cap", type=int, default=40_000)
    ap.add_argument("--train", type=int, default=8)
    ap.add_argument("--step", type=int, default=4)
    args = ap.parse_args()

    files = []
    for root in ROOTS[args.inst]:
        files += sorted(glob.glob(os.path.join(BASE, f"{root}_L3_depth10_last_per_ns",
                                               "*.parquet")))
    files = sorted(files, key=os.path.basename)[-args.sessions:]

    days = []
    for k, fp in enumerate(files, 1):
        d = load_day(fp, args.cap)
        if d is not None:
            days.append(d)
        print(f"   {k}/{len(files)} {os.path.basename(fp)[:10]} kept={len(days)}", flush=True)

    har, extra = feat_cols()
    allf = har + extra
    print(f"\n{args.inst}: {len(days)} sessions, {np.median([len(d) for d in days]):,.0f} rows "
          f"each, {os.path.basename(files[0])[:10]} to {os.path.basename(files[-1])[:10]}")
    print(f"ladder {', '.join(har)}; proposed rung {', '.join(extra)}")
    print("targets in basis points, RTH only, OLS, R2 against zero\n")

    arms = {"har": har, "har+rv120": allf, "rv120 only": extra}
    res = {t: {h: {a: [] for a in arms} for h in HORIZONS} for t in ("ret", "abs")}
    corr = {t: {h: {c: [] for c in allf} for h in HORIZONS} for t in ("ret", "abs")}

    for start in range(args.train, len(days), args.step):
        tr = pd.concat(days[max(0, start - args.train):start], ignore_index=True)
        test = days[start:start + args.step]
        for t in ("ret", "abs"):
            for h in HORIZONS:
                y = tr[f"{t}_{h}"].to_numpy("float64")
                fits = {a: ols_fit(tr[c].to_numpy("float64"), y) for a, c in arms.items()}
                for te in test:
                    yy = te[f"{t}_{h}"].to_numpy("float64")
                    for a, c in arms.items():
                        res[t][h][a].append(
                            r2_vs_zero(yy, ols_pred(fits[a], te[c].to_numpy("float64"))))
                    for c in allf:
                        v = te[c].to_numpy("float64")
                        corr[t][h][c].append(np.corrcoef(v, yy)[0, 1] if v.std() > 0 else np.nan)
        del tr
        print(f"   refit at {start}, scored {len(res['ret'][HORIZONS[0]]['har'])}", flush=True)

    n = len(res["ret"][HORIZONS[0]]["har"])
    for t, label in (("ret", "signed forward log return (the house target)"),
                     ("abs", "absolute forward log return (magnitude)")):
        print(f"\n=== {args.inst}: univariate Pearson corr with {label}, {n} val sessions ===")
        print(f"   {'feature':>12s} " + " ".join(f"{f'h={h}':>9s}" for h in HORIZONS))
        for c in allf:
            print(f"   {c:>12s} "
                  + " ".join(f"{np.nanmean(corr[t][h][c]):>+9.3f}" for h in HORIZONS))

        print(f"\n=== {args.inst}: OOS R2 vs zero, {label} ===")
        print(f"   {'arm':>12s} " + " ".join(f"{f'h={h}':>9s}" for h in HORIZONS))
        for a in arms:
            print(f"   {a:>12s} "
                  + " ".join(f"{np.mean(res[t][h][a]):>+9.4f}" for h in HORIZONS))
        print(f"   {'rv120 marg':>12s} "
              + " ".join(f"{np.mean(res[t][h]['har+rv120']) - np.mean(res[t][h]['har']):>+9.4f}"
                         for h in HORIZONS))

    print(f"\n=== {args.inst}: orthogonality, corr between rv_120s and the ladder ===")
    d0 = pd.concat(days[:4], ignore_index=True)
    for c in har:
        print(f"   corr(rv_120s, {c:>12s}) = {d0['rv_120s'].corr(d0[c]):+.3f}")


if __name__ == "__main__":
    main()
