"""Does order flow forecast forward realized volatility over the HAR benchmark?

Walk-forward on the real ES-2026-04 store: train on earlier days, test on the next day, roll.
For each forward horizon report HAR (linear), HAR (GBM, the fair bar), HAR+flow (GBM), and the
same-model flow gain with a 2-SEM band across folds.

    uv run python scripts/run_vol_es.py
    uv run python scripts/run_vol_es.py --days 10
"""
from __future__ import annotations

import argparse
import glob
import os

import numpy as np
import pandas as pd

from ofv.arms import run_arms
from ofv.features import FLOW, FWD_H, HAR, STORE_DEFAULT, load_day


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--store", default=STORE_DEFAULT)
    ap.add_argument("--days", type=int, default=10)
    ap.add_argument("--cap", type=int, default=120_000)
    args = ap.parse_args()

    files = sorted(f for f in glob.glob(os.path.join(args.store, "*.parquet"))
                   if os.path.getsize(f) > 200 * 1024**2)[:args.days]
    days = [d for d in (load_day(f, cap=args.cap) for f in files) if d is not None]
    print(f"{len(days)} days, rows/day ~ {np.median([len(d) for d in days]):.0f}")

    horizons = list(FWD_H)
    acc = {h: {"har_lin": [], "har_gbm": [], "flow": [], "gain": []} for h in horizons}
    for i in range(1, len(days)):
        tr = pd.concat(days[:i], ignore_index=True)
        te = days[i]
        y_tr = {h: tr[h].to_numpy() for h in horizons}
        y_va = {h: te[h].to_numpy() for h in horizons}
        for r in run_arms(tr[HAR].to_numpy(), te[HAR].to_numpy(),
                          tr[HAR + FLOW].to_numpy(), te[HAR + FLOW].to_numpy(),
                          y_tr, y_va):
            acc[r.horizon]["har_lin"].append(r.har_lin)
            acc[r.horizon]["har_gbm"].append(r.har_gbm)
            acc[r.horizon]["flow"].append(r.flow)
            acc[r.horizon]["gain"].append(r.flow_gain)

    print(f"\n{'horizon':>10} {'HAR lin':>8} {'HAR gbm':>8} {'HAR+flow':>9} {'flow gain':>10} "
          f"{'2 SEM band':>18} verdict")
    for h in horizons:
        g = np.array(acc[h]["gain"])
        m = g.mean()
        sem = g.std(ddof=1) / np.sqrt(len(g)) if len(g) > 1 else float("nan")
        lo, hi = m - 2 * sem, m + 2 * sem
        verdict = "clears 0" if lo > 0 else ("hurts" if hi < 0 else "within noise")
        print(f"  {h:>8} {float(np.mean(acc[h]['har_lin'])):>+8.3f} "
              f"{float(np.mean(acc[h]['har_gbm'])):>+8.3f} {float(np.mean(acc[h]['flow'])):>+9.3f} "
              f"{m:>+10.4f} [{lo:>+.4f}, {hi:>+.4f}] {verdict}  n={len(g)}")
    print("\nflow gain is the same-model marginal R2 of the order-flow block over HAR. R2 is in "
          "log-RV space. A gain that 'clears 0' is a real feature contribution; economic value "
          "for sizing/execution is a separate translation, not R2 alone.")


if __name__ == "__main__":
    main()
