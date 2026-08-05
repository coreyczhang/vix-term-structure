"""Out-of-month check: does the April-trained forecaster hold on May days?

Trains HAR and HAR+flow on every usable day of one store (April) and tests on the days of another
(May). Only a couple of May days are complete, so this is a directional cross-regime signal, not
a verdict with error bars. Reports per test day so the day-to-day result is visible.

    uv run python scripts/cross_month.py --train-store F:\czhang\features\ES-2026-04-full \
        --test-store F:\czhang\features\ES-2026-05-week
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


def big_days(store, cap):
    out = []
    for f in sorted(glob.glob(os.path.join(store, "*.parquet"))):
        if os.path.getsize(f) <= 200 * 1024**2:
            continue
        d = load_day(f, cap=cap)
        if d is not None:
            out.append((os.path.basename(f).split("_")[1], d))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--train-store", default=STORE_DEFAULT)
    ap.add_argument("--test-store", default=r"F:\czhang\features\ES-2026-05-week")
    ap.add_argument("--cap", type=int, default=120_000)
    args = ap.parse_args()

    train = big_days(args.train_store, args.cap)
    test = big_days(args.test_store, args.cap)
    print(f"train {len(train)} days ({os.path.basename(args.train_store)}), "
          f"test {len(test)} days ({os.path.basename(args.test_store)}: {[d for d, _ in test]})")
    tr = pd.concat([d for _, d in train], ignore_index=True)

    horizons = list(FWD_H)
    models = {}
    for h in horizons:
        ytr = tr[h].to_numpy()
        models[h] = (
            HistGradientBoostingRegressor(**GBM_KW).fit(tr[HAR].to_numpy(), ytr),
            HistGradientBoostingRegressor(**GBM_KW).fit(tr[HAR + FLOW].to_numpy(), ytr),
            ytr.mean(),
            np.quantile(ytr, 2 / 3),
        )

    print(f"\n{'test day':>12} {'horizon':>8} {'HAR R2':>8} {'HAR+flow R2':>12} {'gain':>8} "
          f"{'HAR AUC':>8} {'flow AUC':>9}")
    for date, te in test:
        for h in horizons:
            har, flw, ybar, thr = models[h]
            yte = te[h].to_numpy()
            hp = har.predict(te[HAR].to_numpy())
            fp = flw.predict(te[HAR + FLOW].to_numpy())
            rh, rf = oos_r2(yte, hp, ybar), oos_r2(yte, fp, ybar)
            lab = (yte > thr).astype(int)
            ah = af = float("nan")
            if lab.min() != lab.max():
                ah, af = roc_auc_score(lab, hp), roc_auc_score(lab, fp)
            print(f"  {date:>12} {h:>8} {rh:>+8.3f} {rf:>+12.3f} {rf-rh:>+8.4f} "
                  f"{ah:>8.3f} {af:>9.3f}")
    print("\nTrained on April, tested on May. If HAR AUC stays in the April range (0.83-0.89) the "
          "forecaster holds out of month; if R2 goes negative the level/regime shifted enough to "
          "hurt. Two test days only, so read it as directional.")


if __name__ == "__main__":
    main()
