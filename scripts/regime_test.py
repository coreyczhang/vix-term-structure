"""Does an explicit market-regime label help the volatility forecast?

This is the market-typing analog of poker opponent-typing. Cluster the market state into K
regimes on the training days only, then ask whether adding the regime label to the model beats
the same model without it. The model already sees the raw features, so this measures whether a
discrete type adds anything the boosted model does not already extract.

    base     GBM on HAR + flow
    +regime  GBM on HAR + flow + a one-hot of the K-means regime

regime gain = +regime minus base, same model, 2-SEM band across folds. It also prints the
regimes so they can be named, sorted by how volatile they actually are.

    uv run python scripts/regime_test.py --days 14 --k 4
"""
from __future__ import annotations

import argparse
import glob
import os

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.preprocessing import StandardScaler

from ofv.arms import GBM_KW, oos_r2
from ofv.features import EPS, FLOW, FWD_H, HAR, STORE_DEFAULT, load_day

# Market-state features the regimes are built from. All are already in HAR or flow.
REGIME_FEATS = ["realized_vol_1s", "ofi_1s", "vpin_1s", "trade_count_1s",
                "n_bbo_changes_1s", "spread_ticks"]


def onehot(labels, k):
    oh = np.zeros((len(labels), k))
    oh[np.arange(len(labels)), labels] = 1.0
    return oh


def band(x):
    x = np.asarray(x, dtype="float64")
    m = x.mean()
    sem = x.std(ddof=1) / np.sqrt(len(x)) if len(x) > 1 else float("nan")
    return m, m - 2 * sem, m + 2 * sem


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--store", default=STORE_DEFAULT)
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--k", type=int, default=4)
    ap.add_argument("--cap", type=int, default=120_000)
    args = ap.parse_args()
    k = args.k

    files = sorted(f for f in glob.glob(os.path.join(args.store, "*.parquet"))
                   if os.path.getsize(f) > 200 * 1024**2)[:args.days]
    days = [d for d in (load_day(f, cap=args.cap) for f in files) if d is not None]
    print(f"{len(days)} days, {len(days) - 1} folds, K={k}")

    horizons = list(FWD_H)
    acc = {h: {"base": [], "regime": [], "gain": []} for h in horizons}
    for i in range(1, len(days)):
        tr = pd.concat(days[:i], ignore_index=True)
        te = days[i]
        sc = StandardScaler().fit(tr[REGIME_FEATS])
        km = KMeans(n_clusters=k, n_init=10, random_state=0).fit(sc.transform(tr[REGIME_FEATS]))
        r_tr = km.predict(sc.transform(tr[REGIME_FEATS]))
        r_te = km.predict(sc.transform(te[REGIME_FEATS]))
        Xa_tr, Xa_te = tr[HAR + FLOW].to_numpy(), te[HAR + FLOW].to_numpy()
        Xb_tr = np.column_stack([Xa_tr, onehot(r_tr, k)])
        Xb_te = np.column_stack([Xa_te, onehot(r_te, k)])
        for h in horizons:
            ytr, yte = tr[h].to_numpy(), te[h].to_numpy()
            ybar = ytr.mean()
            a = HistGradientBoostingRegressor(**GBM_KW).fit(Xa_tr, ytr)
            b = HistGradientBoostingRegressor(**GBM_KW).fit(Xb_tr, ytr)
            ra = oos_r2(yte, a.predict(Xa_te), ybar)
            rb = oos_r2(yte, b.predict(Xb_te), ybar)
            acc[h]["base"].append(ra)
            acc[h]["regime"].append(rb)
            acc[h]["gain"].append(rb - ra)

    print(f"\n{'horizon':>10} {'base R2':>8} {'+regime R2':>11} {'regime gain':>12} "
          f"{'2 SEM band':>18} verdict")
    for h in horizons:
        m, lo, hi = band(acc[h]["gain"])
        verdict = "helps" if lo > 0 else ("hurts" if hi < 0 else "within noise")
        print(f"  {h:>8} {np.mean(acc[h]['base']):>+8.3f} {np.mean(acc[h]['regime']):>+11.3f} "
              f"{m:>+12.4f} [{lo:>+.4f}, {hi:>+.4f}] {verdict}")

    # name the regimes: cluster the pooled data once and show how volatile each one actually is
    pooled = pd.concat(days, ignore_index=True)
    sc = StandardScaler().fit(pooled[REGIME_FEATS])
    lab = KMeans(n_clusters=k, n_init=10, random_state=0).fit_predict(sc.transform(pooled[REGIME_FEATS]))
    fwd10 = np.exp(pooled["rv_fwd_10s"].to_numpy()) - EPS
    rows = []
    for c in range(k):
        m = lab == c
        rows.append((c, m.mean(), float(pooled["realized_vol_1s"].to_numpy()[m].mean()),
                     float(fwd10[m].mean())))
    rows.sort(key=lambda t: t[3])
    print(f"\n{'regime':>7} {'share':>7} {'past vol (1s)':>14} {'fwd vol (10s)':>14}")
    for c, share, pv, fv in rows:
        print(f"  {c:>5} {share:>7.2f} {pv:>14.2e} {fv:>14.2e}")
    print("\nRegimes are sorted calmest to busiest by realized forward vol. If the regime gain "
          "is within noise, the boosted model already uses these features and the label adds "
          "nothing past interpretation.")


if __name__ == "__main__":
    main()
