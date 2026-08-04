"""How stable are the results across days? The direct answer to "different days, different numbers".

Runs the same walk-forward as robustness.py, but keeps the per-test-day results instead of only
the mean. For each horizon it reports the flow gain's mean, its range across days, the fraction
of days it is positive, and a day-block bootstrap 95% interval for the mean (resamples whole days
with replacement, which respects the overlap inside a day rather than pretending rows are
independent). It also prints the full per-day table at 10s so the day-to-day swing is visible.

    uv run python scripts/robustness_stability.py --days 14
"""
from __future__ import annotations

import argparse
import glob
import os

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.metrics import roc_auc_score

from ofv.arms import GBM_KW, oos_r2
from ofv.features import FLOW, FWD_H, HAR, STORE_DEFAULT, load_day


def block_bootstrap_ci(per_day, b: int = 4000, seed: int = 0):
    """95% interval for the mean, resampling whole days with replacement."""
    per_day = np.asarray(per_day, dtype="float64")
    n = len(per_day)
    rng = np.random.default_rng(seed)
    means = rng.choice(per_day, size=(b, n), replace=True).mean(axis=1)
    return float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--store", default=STORE_DEFAULT)
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--cap", type=int, default=120_000)
    args = ap.parse_args()

    files = sorted(f for f in glob.glob(os.path.join(args.store, "*.parquet"))
                   if os.path.getsize(f) > 200 * 1024**2)[:args.days]
    loaded = []
    for f in files:
        d = load_day(f, cap=args.cap)
        if d is not None:
            date = os.path.basename(f).split("_")[1]  # features_YYYY-MM-DD_...
            loaded.append((date, d))
    dates = [x[0] for x in loaded]
    days = [x[1] for x in loaded]
    print(f"{len(days)} days, {len(days) - 1} folds")

    horizons = list(FWD_H)
    # per (horizon): lists indexed by fold of the test-day metrics
    rec = {h: {"date": [], "har_auc": [], "flow_auc": [], "gain_auc": [], "gain_r2": []}
           for h in horizons}
    for i in range(1, len(days)):
        tr = pd.concat(days[:i], ignore_index=True)
        te = days[i]
        Xh_tr, Xh_te = tr[HAR].to_numpy(), te[HAR].to_numpy()
        Xf_tr, Xf_te = tr[HAR + FLOW].to_numpy(), te[HAR + FLOW].to_numpy()
        for h in horizons:
            ytr, yte = tr[h].to_numpy(), te[h].to_numpy()
            ybar = ytr.mean()
            har = HistGradientBoostingRegressor(**GBM_KW).fit(Xh_tr, ytr)
            flw = HistGradientBoostingRegressor(**GBM_KW).fit(Xf_tr, ytr)
            hp, fp = har.predict(Xh_te), flw.predict(Xf_te)
            thr = np.quantile(ytr, 2 / 3)
            lab = (yte > thr).astype(int)
            rec[h]["date"].append(dates[i])
            rec[h]["gain_r2"].append(oos_r2(yte, fp, ybar) - oos_r2(yte, hp, ybar))
            if lab.min() != lab.max():
                ah, af = roc_auc_score(lab, hp), roc_auc_score(lab, fp)
                rec[h]["har_auc"].append(ah)
                rec[h]["flow_auc"].append(af)
                rec[h]["gain_auc"].append(af - ah)

    print(f"\n{'horizon':>8} {'mean gAUC':>10} {'min':>8} {'max':>8} {'frac>0':>7} "
          f"{'bootstrap 95%':>20}")
    for h in horizons:
        g = np.array(rec[h]["gain_auc"])
        lo, hi = block_bootstrap_ci(g)
        print(f"  {h:>6} {g.mean():>+10.4f} {g.min():>+8.4f} {g.max():>+8.4f} "
              f"{float(np.mean(g > 0)):>7.2f} [{lo:>+.4f}, {hi:>+.4f}]")

    print("\nper-day at 10s (the day-to-day swing):")
    print(f"  {'test day':>12} {'HAR auc':>8} {'flow auc':>9} {'gain':>8}")
    r = rec["rv_fwd_10s"]
    for date, ah, af, g in zip(r["date"], r["har_auc"], r["flow_auc"], r["gain_auc"]):
        print(f"  {date:>12} {ah:>8.3f} {af:>9.3f} {g:>+8.4f}")
    print("\nStable means the flow gain stays the same sign across days and the bootstrap interval "
          "clears zero. If min and max straddle zero, the day-to-day result is not robust.")


if __name__ == "__main__":
    main()
