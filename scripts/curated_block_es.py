"""Does a curated flow block beat the 15-feature block we have been using?

The family ablation (flow_families_es.py) showed queue dynamics is the strongest family and MSP
features hurt. This tests a few blocks head to head against HAR, same model, walk-forward:

    current15   the flow block used so far (ofv.features.FLOW)
    queue       HAR + the queue family only
    curated3    HAR + queue + trade flow + order events
    curated6    curated3 + imbalance + book shape + ofi (everything that cleared zero, no MSP)

Reports the marginal R2 and the high-vol ranking AUC gain over HAR at 1s and 10s, so we can see
which block is the best deployable feature set.

    uv run python scripts/curated_block_es.py --days 14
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
from ofv.features import FLOW, FLOW_LEGACY15, FWD_H, HAR, STORE_DEFAULT
from ofv.forward_rv import log_rv_target

HORIZONS = ["rv_fwd_1s", "rv_fwd_10s"]
META = ["ts_event_utc", "mid", "seconds_since_rth_open", "seconds_until_rth_close"]


def _dedup(cols):
    return list(dict.fromkeys(cols))


BLOCKS = {
    "current15": FLOW_LEGACY15,
    "queue": FAMILIES["queue"],
    "curated3": _dedup(FAMILIES["queue"] + FAMILIES["trade_flow"] + FAMILIES["order_events"]),
    "curated6": _dedup(FAMILIES["queue"] + FAMILIES["trade_flow"] + FAMILIES["order_events"]
                       + FAMILIES["imbalance"] + FAMILIES["book_shape"] + FAMILIES["ofi"]),
}
NEED = sorted(set(META + HAR + FLOW + FLOW_LEGACY15 + ALL_FLOW))


def load_ext(fp, cap):
    df = pd.read_parquet(fp, columns=NEED)
    rth = (df["seconds_since_rth_open"] >= 0) & (df["seconds_until_rth_close"] > 0)
    df = df.loc[rth].sort_values("ts_event_utc").reset_index(drop=True)
    if len(df) < 20_000:
        return None
    ts = df["ts_event_utc"].to_numpy("int64")
    mid = df["mid"].to_numpy("float64")
    close = df["seconds_until_rth_close"].to_numpy("float64")
    for name, h in FWD_H.items():
        if name in HORIZONS:
            df[name] = log_rv_target(ts, mid, h, seconds_until_close=close)
    cols = sorted(set(HAR + FLOW + FLOW_LEGACY15 + ALL_FLOW)) + HORIZONS
    clean = df[cols].replace([np.inf, -np.inf], np.nan)
    df = df.loc[clean.notna().all(axis=1)].reset_index(drop=True)
    if len(df) > cap:
        df = df.iloc[np.linspace(0, len(df) - 1, cap).astype(int)].reset_index(drop=True)
    return df


def fit_score(tr, te, cols, h, ybar, thr):
    m = HistGradientBoostingRegressor(**GBM_KW).fit(tr[cols].to_numpy(), tr[h].to_numpy())
    p = m.predict(te[cols].to_numpy())
    yte = te[h].to_numpy()
    lab = (yte > thr).astype(int)
    auc = roc_auc_score(lab, p) if lab.min() != lab.max() else float("nan")
    return oos_r2(yte, p, ybar), auc


def band(x):
    x = np.asarray(x)
    m = x.mean()
    s = x.std(ddof=1) / np.sqrt(len(x)) if len(x) > 1 else float("nan")
    return m, m - 2 * s, m + 2 * s


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--store", default=STORE_DEFAULT)
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--cap", type=int, default=60_000)
    args = ap.parse_args()

    files = sorted(f for f in glob.glob(os.path.join(args.store, "*.parquet"))
                   if os.path.getsize(f) > 200 * 1024**2)[:args.days]
    days = [d for d in (load_ext(f, args.cap) for f in files) if d is not None]
    print(f"{len(days)} days, cap {args.cap}")
    for name, cols in BLOCKS.items():
        print(f"  {name}: {len(cols)} features")

    acc = {h: {b: {"r2": [], "auc": []} for b in BLOCKS} for h in HORIZONS}
    for i in range(1, len(days)):
        tr = pd.concat(days[:i], ignore_index=True)
        te = days[i]
        for h in HORIZONS:
            ybar = tr[h].to_numpy().mean()
            thr = np.quantile(tr[h].to_numpy(), 2 / 3)
            r0, a0 = fit_score(tr, te, HAR, h, ybar, thr)
            for b, cols in BLOCKS.items():
                r, a = fit_score(tr, te, HAR + cols, h, ybar, thr)
                acc[h][b]["r2"].append(r - r0)
                acc[h][b]["auc"].append(a - a0)

    for h in HORIZONS:
        print(f"\n{h}: gain over HAR (same model, 2-SEM across {len(days)-1} folds)")
        print(f"  {'block':>10} {'R2 gain':>20} {'AUC gain':>20}")
        for b in BLOCKS:
            rm, rlo, rhi = band(acc[h][b]["r2"])
            am, alo, ahi = band(acc[h][b]["auc"])
            print(f"  {b:>10} {rm:>+8.4f} [{rlo:>+.3f},{rhi:>+.3f}] "
                  f"{am:>+8.4f} [{alo:>+.3f},{ahi:>+.3f}]")
    print("\nBlocks are HAR plus that feature set. current15 is the block used so far. If a curated "
          "block beats it on R2 and AUC, that is the better deployable feature set.")


if __name__ == "__main__":
    main()
