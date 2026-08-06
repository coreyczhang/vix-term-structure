"""Economic translation: what is the volatility forecast worth for execution timing?

R2 and AUC are research and decision metrics. This turns the forecast into the terms the desk
acts on. The setup: you must execute across the session but can choose WHEN inside a tolerance.
A scheduler that concentrates trading in the forecast-calm windows should trade through less
realized volatility and pay a tighter spread than trading uniformly.

For the 10s horizon, walk-forward, we compare three selections of events on each test day:

    uniform        every event, the trade-anytime baseline
    calm by HAR    the third of events with the lowest HAR-forecast volatility
    calm by flow   the third with the lowest HAR+flow-forecast volatility

and report the realized forward volatility actually traded through and the half-spread paid, in
basis points. The gap uniform to calm is the value of timing. The gap calm-by-HAR to
calm-by-flow is the marginal value of the order-flow block, in economic terms.

    uv run python scripts/execution_value.py --days 14
"""
from __future__ import annotations

import argparse
import glob
import os

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from ofv.arms import GBM_KW
from ofv.features import EPS, FLOW, HAR, STORE_DEFAULT, load_day

HZ = "rv_fwd_10s"
TICK_PTS = 0.25          # ES tick size in index points
Q = 1 / 3                # select the calmest third of the session


def band(x):
    x = np.asarray(x, dtype="float64")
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
    days = [d for d in (load_day(f, cap=args.cap, keep_extra=["mid", "spread_ticks"]) for f in files)
            if d is not None]
    scale = 1e9 if np.median(days[0]["mid"]) > 1e6 else 1.0
    print(f"{len(days)} days, {len(days) - 1} folds, mid scale /{scale:g} "
          f"(sample mid {float(np.median(days[0]['mid'])) / scale:.1f} pts)")

    groups = ["uniform", "calm_HAR", "calm_flow"]
    vol = {g: [] for g in groups}       # realized fwd vol traded through (per fold)
    bps = {g: [] for g in groups}       # half-spread paid, bps (per fold)
    for i in range(1, len(days)):
        tr = pd.concat(days[:i], ignore_index=True)
        te = days[i]
        ytr = tr[HZ].to_numpy()
        har = HistGradientBoostingRegressor(**GBM_KW).fit(tr[HAR].to_numpy(), ytr)
        flw = HistGradientBoostingRegressor(**GBM_KW).fit(tr[HAR + FLOW].to_numpy(), ytr)
        p_har = har.predict(te[HAR].to_numpy())
        p_flow = flw.predict(te[HAR + FLOW].to_numpy())

        realized = np.exp(te[HZ].to_numpy()) - EPS                       # actual fwd RV
        half_spread_bps = (te["spread_ticks"].to_numpy() * TICK_PTS
                           / (te["mid"].to_numpy() / scale)) * 1e4 / 2
        sel = {
            "uniform": np.ones(len(te), dtype=bool),
            "calm_HAR": p_har <= np.quantile(p_har, Q),
            "calm_flow": p_flow <= np.quantile(p_flow, Q),
        }
        for g in groups:
            m = sel[g]
            vol[g].append(float(np.mean(realized[m])))
            bps[g].append(float(np.mean(half_spread_bps[m])))

    print(f"\n{'selection':>10} {'realized vol':>14} {'vs uniform':>11} "
          f"{'half-spread bps':>16} {'vs uniform':>11}")
    u_vol = np.mean(vol["uniform"])
    u_bps = np.mean(bps["uniform"])
    for g in groups:
        vm = np.mean(vol[g])
        bm = np.mean(bps[g])
        vred = "" if g == "uniform" else f"{(vm / u_vol - 1) * 100:>+10.1f}%"
        bred = "" if g == "uniform" else f"{bm - u_bps:>+10.3f}"
        print(f"  {g:>8} {vm:>14.2e} {vred:>11} {bm:>16.4f} {bred:>11}")

    # volatility reduction vs uniform, per fold, with an error bar on the headline number
    uvec = np.array(vol["uniform"])
    for g in ("calm_HAR", "calm_flow"):
        red = (np.array(vol[g]) / uvec - 1) * 100
        m, lo, hi = band(red)
        print(f"\n{g} vol reduction vs uniform: {m:>+.1f}% [{lo:>+.1f}%, {hi:>+.1f}%]")

    # marginal value of the order-flow block, with fold-level error bars
    d_vol = np.array(vol["calm_HAR"]) - np.array(vol["calm_flow"])   # >0: flow picks calmer
    d_bps = np.array(bps["calm_HAR"]) - np.array(bps["calm_flow"])   # >0: flow picks cheaper
    for name, d in (("realized vol", d_vol), ("half-spread bps", d_bps)):
        m, lo, hi = band(d)
        verdict = "flow better" if lo > 0 else ("HAR better" if hi < 0 else "within noise")
        print(f"\ncalm_flow vs calm_HAR, {name}: mean improvement {m:>+.4g} "
              f"[{lo:>+.4g}, {hi:>+.4g}] {verdict}")

    print("\nNote: the half-spread metric partly reflects that current spread is an input the "
          "scheduler observes, so realized fwd vol is the cleaner execution-risk measure. This "
          "is a timing proxy, not a full market-impact model.")


if __name__ == "__main__":
    main()
