"""Rigorous battery for presentation: is the order-flow contribution real, robust, and useful?

Beyond the marginal-R2 table in run_vol_es.py, this reports:

  1. The same-model flow gain over more days, with wider fold coverage, so the noisy horizons
     either resolve or are honestly called unresolved.
  2. Per-fold consistency: the fraction of walk-forward folds where the flow gain is positive.
  3. A decision-relevant metric: AUC for calling a high-volatility window (top-tercile forward
     RV), HAR vs HAR+flow, and the delta. This is the execution-timing use, where the desk only
     needs to rank the next window as calm or busy, not predict its exact level.
  4. Top order-flow drivers by univariate correlation with the target, for interpretability.

    uv run python scripts/robustness.py --days 14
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


def band(x):
    x = np.asarray(x)
    m = x.mean()
    sem = x.std(ddof=1) / np.sqrt(len(x)) if len(x) > 1 else float("nan")
    return m, m - 2 * sem, m + 2 * sem


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--store", default=STORE_DEFAULT)
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--cap", type=int, default=120_000)
    args = ap.parse_args()

    files = sorted(f for f in glob.glob(os.path.join(args.store, "*.parquet"))
                   if os.path.getsize(f) > 200 * 1024**2)[:args.days]
    days = [d for d in (load_day(f, cap=args.cap) for f in files) if d is not None]
    print(f"{len(days)} days, rows/day ~ {np.median([len(d) for d in days]):.0f}, "
          f"{len(days) - 1} folds")

    horizons = list(FWD_H)
    acc = {h: {k: [] for k in ("har_r2", "flow_r2", "gain", "har_auc", "flow_auc", "dauc")}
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
            acc[h]["har_r2"].append(oos_r2(yte, hp, ybar))
            acc[h]["flow_r2"].append(oos_r2(yte, fp, ybar))
            acc[h]["gain"].append(oos_r2(yte, fp, ybar) - oos_r2(yte, hp, ybar))
            # decision metric: rank the next window as high-vol (top tercile by the train cut)
            thr = np.quantile(ytr, 2 / 3)
            lab = (yte > thr).astype(int)
            if lab.min() != lab.max():
                acc[h]["har_auc"].append(roc_auc_score(lab, hp))
                acc[h]["flow_auc"].append(roc_auc_score(lab, fp))
                acc[h]["dauc"].append(roc_auc_score(lab, fp) - roc_auc_score(lab, hp))

    print(f"\n{'horizon':>10} {'HAR R2':>7} {'flowR2':>7} {'gain':>8} {'gain 2SEM':>17} "
          f"{'fpos':>5} {'HARauc':>7} {'flowauc':>8} {'dAUC':>8} {'dAUC 2SEM':>17}")
    for h in horizons:
        gm, glo, ghi = band(acc[h]["gain"])
        fpos = float(np.mean(np.array(acc[h]["gain"]) > 0))
        dm, dlo, dhi = band(acc[h]["dauc"])
        print(f"  {h:>8} {np.mean(acc[h]['har_r2']):>+7.3f} {np.mean(acc[h]['flow_r2']):>+7.3f} "
              f"{gm:>+8.4f} [{glo:>+.4f},{ghi:>+.4f}] {fpos:>5.2f} "
              f"{np.mean(acc[h]['har_auc']):>7.3f} {np.mean(acc[h]['flow_auc']):>8.3f} "
              f"{dm:>+8.4f} [{dlo:>+.4f},{dhi:>+.4f}]")

    # interpretability: which flow features move with the 10s target
    pooled = pd.concat(days, ignore_index=True)
    y = pooled["rv_fwd_10s"].to_numpy()
    corrs = sorted(((f, abs(np.corrcoef(pooled[f].to_numpy(), y)[0, 1])) for f in FLOW),
                   key=lambda t: -t[1])
    print("\ntop flow drivers by |corr| with rv_fwd_10s:")
    for f, c in corrs[:8]:
        print(f"  {f:>28} {c:.3f}")
    print("\nfpos is the fraction of folds with a positive flow gain. dAUC is the gain in "
          "ranking high-vol windows, the execution-timing use. Both are OOS, walk-forward.")


if __name__ == "__main__":
    main()
