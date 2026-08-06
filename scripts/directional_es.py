"""Does order flow predict the DIRECTION of the next move (signed return), for alpha?

The rest of the project forecasts move size (volatility). This asks the different question: do
the directional flow features (OFI, signed volume, imbalance, micro-price) predict the signed
forward mid return, out of sample. Metrics per horizon: R2 of the signed return, the sign hit
rate, and the up-move AUC. Same walk-forward, same model, 2-SEM bands.

The earlier project found short-horizon direction is close to a null; this quantifies it on the
same store so the alpha question is answered with data, not opinion.

    uv run python scripts/directional_es.py --days 14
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
from ofv.features import STORE_DEFAULT

DIR_FEATS = ["ofi_1ms", "ofi_10ms", "ofi_100ms", "ofi_1s",
             "signed_volume_10ms", "signed_volume_100ms", "signed_volume_1s",
             "imbalance_l1", "imbalance_l3", "weighted_imbalance_lam03", "book_pressure",
             "micro_minus_mid_ticks", "mid_ewm_drift_10ms", "mid_ewm_drift_100ms"]
TARGETS = ["mid_ret_10ms", "mid_ret_100ms", "mid_ret_1s"]
META = ["seconds_since_rth_open", "seconds_until_rth_close", "spread_ticks"]


def load_day(fp, cap):
    df = pd.read_parquet(fp, columns=sorted(set(META + DIR_FEATS + TARGETS)))
    rth = (df["seconds_since_rth_open"] >= 0) & (df["seconds_until_rth_close"] > 0)
    df = df.loc[rth]
    df = df.replace([np.inf, -np.inf], np.nan).dropna(subset=DIR_FEATS + TARGETS)
    if len(df) < 20_000:
        return None
    if len(df) > cap:
        df = df.iloc[np.linspace(0, len(df) - 1, cap).astype(int)]
    return df.reset_index(drop=True)


def band(x):
    x = np.asarray(x)
    m = x.mean()
    s = x.std(ddof=1) / np.sqrt(len(x)) if len(x) > 1 else float("nan")
    return m, m - 2 * s, m + 2 * s


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--store", default=STORE_DEFAULT)
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--cap", type=int, default=120_000)
    args = ap.parse_args()

    files = sorted(f for f in glob.glob(os.path.join(args.store, "*.parquet"))
                   if os.path.getsize(f) > 200 * 1024**2)[:args.days]
    days = [d for d in (load_day(f, args.cap) for f in files) if d is not None]
    print(f"{len(days)} days")

    acc = {h: {"r2": [], "auc": [], "hit": []} for h in TARGETS}
    for i in range(1, len(days)):
        tr = pd.concat(days[:i], ignore_index=True)
        te = days[i]
        Xtr, Xte = tr[DIR_FEATS].to_numpy(), te[DIR_FEATS].to_numpy()
        for h in TARGETS:
            ytr, yte = tr[h].to_numpy(), te[h].to_numpy()
            m = HistGradientBoostingRegressor(**GBM_KW).fit(Xtr, ytr)
            p = m.predict(Xte)
            acc[h]["r2"].append(oos_r2(yte, p, ytr.mean()))
            nz = yte != 0
            acc[h]["hit"].append(float(np.mean(np.sign(p[nz]) == np.sign(yte[nz]))))
            lab = (yte > 0).astype(int)
            if lab.min() != lab.max():
                acc[h]["auc"].append(roc_auc_score(lab, p))

    print(f"\n{'horizon':>12} {'R2 (signed)':>22} {'up-AUC':>8} {'sign hit':>9}")
    for h in TARGETS:
        m, lo, hi = band(acc[h]["r2"])
        v = "clears 0" if lo > 0 else ("hurts" if hi < 0 else "within noise")
        print(f"  {h:>10} {m:>+8.4f} [{lo:>+.4f},{hi:>+.4f}] {v:>12} "
              f"{np.mean(acc[h]['auc']):>8.3f} {np.mean(acc[h]['hit'])*100:>7.1f}%")
    print("\nR2 is out-of-sample against the train mean. up-AUC 0.5 and sign hit 50% are "
          "coin-flip. Even a positive R2 is only tradable if the predicted move beats the "
          "spread; short-horizon direction is typically inside the spread.")


if __name__ == "__main__":
    main()
