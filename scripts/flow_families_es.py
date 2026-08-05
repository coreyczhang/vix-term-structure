"""Which families of order-flow features add to the vol forecast over HAR?

We only used about 15 of the store's ~300 columns. This groups the backward features into
families and measures each family's same-model marginal R2 over HAR, walk-forward, with 2-SEM
bands. The point is to learn which kinds of flow carry vol information, not to throw everything
in. All families are backward or contemporaneous; nothing forward is read.

    uv run python scripts/flow_families_es.py --days 14
"""
from __future__ import annotations

import argparse
import glob
import os

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from ofv.arms import GBM_KW, oos_r2
from ofv.families import ALL_FLOW, FAMILIES
from ofv.features import FWD_H, HAR, STORE_DEFAULT
from ofv.forward_rv import log_rv_target

HORIZONS = ["rv_fwd_1s", "rv_fwd_10s"]
META = ["ts_event_utc", "mid", "seconds_since_rth_open", "seconds_until_rth_close"]


def load_ext(fp, cap):
    need = sorted(set(META + HAR + ALL_FLOW))
    df = pd.read_parquet(fp, columns=need)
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
    cols = HAR + ALL_FLOW + HORIZONS
    clean = df[cols].replace([np.inf, -np.inf], np.nan)
    df = df.loc[clean.notna().all(axis=1)].reset_index(drop=True)
    if len(df) > cap:
        df = df.iloc[np.linspace(0, len(df) - 1, cap).astype(int)].reset_index(drop=True)
    return df


def r2_of(tr, te, cols, h, ybar):
    m = HistGradientBoostingRegressor(**GBM_KW).fit(tr[cols].to_numpy(), tr[h].to_numpy())
    return oos_r2(te[h].to_numpy(), m.predict(te[cols].to_numpy()), ybar)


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

    arms = list(FAMILIES) + ["ALL"]
    gain = {h: {a: [] for a in arms} for h in HORIZONS}
    for i in range(1, len(days)):
        tr = pd.concat(days[:i], ignore_index=True)
        te = days[i]
        for h in HORIZONS:
            ybar = tr[h].to_numpy().mean()
            base = r2_of(tr, te, HAR, h, ybar)
            for fam, cols in FAMILIES.items():
                gain[h][fam].append(r2_of(tr, te, HAR + cols, h, ybar) - base)
            gain[h]["ALL"].append(r2_of(tr, te, HAR + ALL_FLOW, h, ybar) - base)

    for h in HORIZONS:
        print(f"\n{h}: marginal R2 over HAR (same model, 2-SEM across {len(days)-1} folds)")
        rows = []
        for a in arms:
            g = np.array(gain[h][a])
            sem = g.std(ddof=1) / np.sqrt(len(g))
            rows.append((g.mean(), a, g.mean() - 2 * sem, g.mean() + 2 * sem, len(FAMILIES.get(a, ALL_FLOW))))
        for m, a, lo, hi, n in sorted(rows, reverse=True):
            verdict = "clears 0" if lo > 0 else ("hurts" if hi < 0 else "noise")
            print(f"  {a:>13} ({n:>2} feats) {m:>+8.4f} [{lo:>+.4f}, {hi:>+.4f}] {verdict}")
    print("\nEach family is HAR + that family, same model. ALL is HAR + every family. A family that "
          "clears zero carries vol information the HAR ladder misses.")


if __name__ == "__main__":
    main()
