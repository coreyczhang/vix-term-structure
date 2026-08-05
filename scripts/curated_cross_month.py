"""Does the curated block still beat the 15-feature block out of month?

Trains HAR, HAR+current15, and HAR+curated6 on all of April and tests on the May days. This
checks the curated-block win survives a month change before we adopt it, since curated6 has more
features and could be overfitting April. Reports per test day, R2 and AUC gain over HAR at 1s
and 10s. Two May days only, so directional.

    uv run python scripts/curated_cross_month.py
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
from ofv.families import ALL_FLOW, FAMILIES
from ofv.features import FLOW_LEGACY15, HAR, STORE_DEFAULT, load_day

HORIZONS = ["rv_fwd_1s", "rv_fwd_10s"]
CURATED6 = list(dict.fromkeys(
    FAMILIES["queue"] + FAMILIES["trade_flow"] + FAMILIES["order_events"]
    + FAMILIES["imbalance"] + FAMILIES["book_shape"] + FAMILIES["ofi"]))
BLOCKS = {"current15": FLOW_LEGACY15, "curated6": CURATED6}
KEEP = list(dict.fromkeys(ALL_FLOW + FLOW_LEGACY15))


def big_days(store, cap):
    out = []
    for f in sorted(glob.glob(os.path.join(store, "*.parquet"))):
        if os.path.getsize(f) <= 200 * 1024**2:
            continue
        d = load_day(f, cap=cap, keep_extra=KEEP)
        if d is not None:
            out.append((os.path.basename(f).split("_")[1], d))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--train-store", default=STORE_DEFAULT)
    ap.add_argument("--test-store", default=r"F:/czhang/features/ES-2026-05-week")
    ap.add_argument("--cap", type=int, default=80_000)
    args = ap.parse_args()

    train = big_days(args.train_store, args.cap)
    test = big_days(args.test_store, args.cap)
    print(f"train {len(train)} April days, test {len(test)} May days: {[d for d, _ in test]}")
    tr = pd.concat([d for _, d in train], ignore_index=True)

    fitted = {}
    for h in HORIZONS:
        ytr = tr[h].to_numpy()
        fitted[h] = {"ybar": ytr.mean(), "thr": np.quantile(ytr, 2 / 3),
                     "HAR": HistGradientBoostingRegressor(**GBM_KW).fit(tr[HAR].to_numpy(), ytr)}
        for b, cols in BLOCKS.items():
            fitted[h][b] = HistGradientBoostingRegressor(**GBM_KW).fit(
                tr[HAR + cols].to_numpy(), ytr)

    print(f"\n{'test day':>12} {'horizon':>10} {'block':>10} {'R2 gain':>9} {'AUC gain':>9}")
    for date, te in test:
        for h in HORIZONS:
            ybar, thr = fitted[h]["ybar"], fitted[h]["thr"]
            yte = te[h].to_numpy()
            lab = (yte > thr).astype(int)
            hp = fitted[h]["HAR"].predict(te[HAR].to_numpy())
            r0 = oos_r2(yte, hp, ybar)
            a0 = roc_auc_score(lab, hp) if lab.min() != lab.max() else float("nan")
            for b, cols in BLOCKS.items():
                p = fitted[h][b].predict(te[HAR + cols].to_numpy())
                r = oos_r2(yte, p, ybar)
                a = roc_auc_score(lab, p) if lab.min() != lab.max() else float("nan")
                print(f"  {date:>12} {h:>10} {b:>10} {r-r0:>+9.4f} {a-a0:>+9.4f}")
    print("\nTrained on April, tested on May. If curated6 keeps a bigger gain than current15 on the "
          "May days, the curated-block win is not just April overfitting. Two days, so directional.")


if __name__ == "__main__":
    main()
