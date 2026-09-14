"""How much of the forecast survives a model simple enough to run in the hot path.

Every intraday result in this repo comes from a gradient-boosted tree on 69 features. Holding
that model fixed across arms was the right call for attributing gains to features, and it leaves
two questions unanswered.

The first is deployability. A 200-iteration tree ensemble over 69 columns is not a hot-path
model. If a linear form on a handful of columns captures most of the achievable R2, the
contribution stops being a request to the feature store and becomes a forecaster somebody can
actually run.

The second is a robustness check that should have run earlier. The +0.0370 from extending the
ladder to 2 minutes is a tree result. Trees split on levels, and a long trailing window is a
smooth level, so the gain could in principle be an artefact of how a tree partitions rather than
information a forecaster of any form would use. Scoring the same rung inside a linear model
answers that. If the rung survives, the headline is stronger than reported, because it is model
independent. If it does not, the headline needs qualifying.

Arms, all on identical rows and the same walk-forward split:

    lin_har         ridge on the store's four HAR columns
    lin_har_wide    ridge on HAR plus rv_120s and rv_600s
    lin_all         ridge on all 69
    gbm_har         tree on HAR
    gbm_har_wide    tree on HAR plus the two rungs
    gbm_all         tree on all 69, which is the published champion
    gbm_top8        tree on the eight highest-importance columns
    gbm_top16       tree on the sixteen highest

Ranking for the top-k arms comes from permutation importance on the first training fold only,
never from scored data, and stays fixed across folds.

Loading 41 sessions off the shared store takes about an hour, so the first run writes a cache
and later runs read it.

    uv run python scripts/vol_deployable.py
    uv run python scripts/vol_deployable.py --cache-only
"""
from __future__ import annotations

import argparse
import glob
import os
import sys

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.inspection import permutation_importance
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from ofv.arms import GBM_KW, oos_r2
from ofv.features import FLOW, FWD_H, HAR
from ofv.forward_rv import log_rv_target
from ofv.vol_curve import trailing_rv

STORES = [r"F:\intraday\htmicro_features\ES-2026-04",
          r"F:\intraday\htmicro_features\ES-2026-05"]
WIDE = ["rv_120s", "rv_600s"]
META = ["ts_event_utc", "ts_recv_utc", "mid", "spread_ticks",
        "seconds_since_rth_open", "seconds_until_rth_close"]


def load_day(fp, cap, max_spread, skip_open, max_lat_ms):
    df = pd.read_parquet(fp, columns=sorted(set(META + HAR + FLOW)))
    keep = (df["seconds_since_rth_open"] >= skip_open) & (df["seconds_until_rth_close"] > 0)
    if max_spread > 0:
        keep &= df["spread_ticks"] <= max_spread
    if max_lat_ms > 0:
        lat = df["ts_recv_utc"].astype("int64") - df["ts_event_utc"].astype("int64")
        keep &= lat.between(0, int(max_lat_ms * 1e6))
    df = df.loc[keep].sort_values("ts_event_utc").reset_index(drop=True)
    if len(df) < 20_000:
        return None
    ts = df["ts_event_utc"].to_numpy("int64")
    mid = df["mid"].to_numpy("float64")
    close = df["seconds_until_rth_close"].to_numpy("float64")
    df["rv_120s"] = trailing_rv(ts, mid, 120.0)
    df["rv_600s"] = trailing_rv(ts, mid, 600.0)
    for name, h in FWD_H.items():
        df[name] = log_rv_target(ts, mid, h, seconds_until_close=close)
    cols = list(dict.fromkeys(HAR + FLOW + WIDE + list(FWD_H)))
    clean = df[cols].replace([np.inf, -np.inf], np.nan)
    df = df.loc[clean.notna().all(axis=1), cols].reset_index(drop=True)
    if len(df) < 5_000:
        return None
    if len(df) > cap:
        df = df.iloc[np.linspace(0, len(df) - 1, cap).astype(int)].reset_index(drop=True)
    return df


def gather(cache, cap, max_spread, skip_open, max_lat_ms):
    if cache and os.path.isdir(cache) and glob.glob(os.path.join(cache, "*.parquet")):
        fs = sorted(glob.glob(os.path.join(cache, "*.parquet")))
        print(f"reading {len(fs)} cached sessions from {cache}")
        return [pd.read_parquet(f) for f in fs], [os.path.basename(f)[:10] for f in fs]
    files = []
    for st in STORES:
        files += [f for f in sorted(glob.glob(os.path.join(st, "*.parquet")))
                  if os.path.getsize(f) > 200 * 1024**2]
    files.sort(key=lambda f: os.path.basename(f)[9:19])
    days, labels = [], []
    if cache:
        os.makedirs(cache, exist_ok=True)
    for k, fp in enumerate(files, 1):
        lab = os.path.basename(fp)[9:19]
        d = load_day(fp, cap, max_spread, skip_open, max_lat_ms)
        if d is not None:
            days.append(d)
            labels.append(lab)
            if cache:
                d.to_parquet(os.path.join(cache, f"{lab}.parquet"), index=False)
        print(f"   loaded {k}/{len(files)} {lab} {0 if d is None else len(d):>7,}", flush=True)
    return days, labels


def fit_ridge(tr_x, tr_y, te_x):
    sc = StandardScaler().fit(tr_x)
    m = Ridge(alpha=1.0).fit(sc.transform(tr_x), tr_y)
    return m.predict(sc.transform(te_x))


def dm(d):
    d = np.asarray(d, dtype="float64")
    if len(d) < 3 or d.std(ddof=1) == 0:
        return float("nan"), float("nan")
    from scipy import stats as sps
    t = d.mean() / (d.std(ddof=1) / np.sqrt(len(d)))
    return t, 2 * (1 - sps.t.cdf(abs(t), len(d) - 1))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cap", type=int, default=50_000)
    ap.add_argument("--train", type=int, default=14)
    ap.add_argument("--step", type=int, default=2)
    ap.add_argument("--max-spread", type=float, default=4.0)
    ap.add_argument("--skip-open", type=float, default=5.0)
    ap.add_argument("--max-lat-ms", type=float, default=1000.0)
    ap.add_argument("--cache", default=os.environ.get("OFV_CACHE", ""))
    ap.add_argument("--cache-only", action="store_true", help="build the cache and stop")
    args = ap.parse_args()

    days, labels = gather(args.cache, args.cap, args.max_spread, args.skip_open, args.max_lat_ms)
    print(f"\n{len(days)} sessions, {np.median([len(d) for d in days]):,.0f} rows each, "
          f"{labels[0]} to {labels[-1]}")
    if args.cache_only:
        return

    allc = HAR + FLOW + WIDE
    hw = HAR + WIDE

    # Importance ranking from the first training fold only, so no scored row informs it.
    h0 = list(FWD_H)[-1]
    tr0 = pd.concat(days[:args.train], ignore_index=True)
    sub = tr0.sample(n=min(8000, len(tr0)), random_state=0)
    g0 = HistGradientBoostingRegressor(**GBM_KW).fit(tr0[allc].to_numpy(), tr0[h0].to_numpy())
    imp = permutation_importance(g0, sub[allc].to_numpy(), sub[h0].to_numpy(),
                                 n_repeats=3, random_state=0, n_jobs=1)
    order = [allc[i] for i in np.argsort(-imp.importances_mean)]
    top8, top16 = order[:8], order[:16]
    print(f"\ntop 8 by permutation importance on the first train fold:\n   {', '.join(top8)}")
    del tr0, g0, sub

    arms = {
        "lin_har": ("ridge", HAR), "lin_har_wide": ("ridge", hw), "lin_all": ("ridge", allc),
        "gbm_har": ("gbm", HAR), "gbm_har_wide": ("gbm", hw), "gbm_all": ("gbm", allc),
        "gbm_top8": ("gbm", top8), "gbm_top16": ("gbm", top16),
    }
    horizons = list(FWD_H)
    per = {h: {a: [] for a in arms} for h in horizons}

    for start in range(args.train, len(days), args.step):
        tr = pd.concat(days[max(0, start - args.train):start], ignore_index=True)
        test = days[start:start + args.step]
        for h in horizons:
            y_tr, ybar = tr[h].to_numpy(), float(tr[h].mean())
            for a, (kind, cols) in arms.items():
                X_tr = tr[cols].to_numpy()
                if kind == "gbm":
                    m = HistGradientBoostingRegressor(**GBM_KW).fit(X_tr, y_tr)
                    for te in test:
                        per[h][a].append(oos_r2(te[h].to_numpy(), m.predict(te[cols].to_numpy()),
                                                ybar))
                else:
                    for te in test:
                        per[h][a].append(oos_r2(te[h].to_numpy(),
                                                fit_ridge(X_tr, y_tr, te[cols].to_numpy()), ybar))
        del tr
        print(f"   refit at session {start}, scored {len(per[horizons[0]]['gbm_all'])}", flush=True)

    n = len(per[horizons[0]]["gbm_all"])
    print(f"\n1. out-of-sample R2 by arm, mean of {n} scored sessions")
    print(f"   {'arm':>13s} {'cols':>5s} " + " ".join(f"{h:>11s}" for h in horizons))
    for a, (_, cols) in arms.items():
        print(f"   {a:>13s} {len(cols):>5d} "
              + " ".join(f"{np.mean(per[h][a]):>11.4f}" for h in horizons))

    h = horizons[-1]
    champ = np.array(per[h]["gbm_all"])
    print(f"\n2. share of the champion's R2 retained at {h}, and the paired gap")
    print(f"   {'arm':>13s} {'cols':>5s} {'R2':>8s} {'share':>7s} {'gap':>8s} {'t':>7s} {'p':>8s}")
    for a in arms:
        v = np.array(per[h][a])
        t, p = dm(v - champ)
        print(f"   {a:>13s} {len(arms[a][1]):>5d} {v.mean():>8.4f} "
              f"{v.mean() / champ.mean():>6.0%} {v.mean() - champ.mean():>+8.4f} "
              f"{t:>7.2f} {p:>8.4f}")

    print(f"\n3. does the 2-minute rung survive a linear model, at {h}")
    for kind, a, b in (("ridge", "lin_har", "lin_har_wide"), ("tree", "gbm_har", "gbm_har_wide")):
        d = np.array(per[h][b]) - np.array(per[h][a])
        t, p = dm(d)
        print(f"   {kind:>6s}: {d.mean():>+8.4f}  t {t:>6.2f}  p {p:>7.4f}  "
              f"positive {int((d > 0).sum())} of {len(d)}")
    print("   A tree-only gain would mean the rung exploits how a tree partitions rather than")
    print("   information any forecaster would use. A gain in both makes it model independent.")


if __name__ == "__main__":
    main()
