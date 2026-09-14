"""What the 2-minute rung is worth in basis points, on the clean store.

Two gaps close here.

The first is the one the report calls out. The ladder extension is quoted in R2 and never in
money, so nobody can say what adding the column buys. execution_value.py already turns a
volatility forecast into execution terms by scheduling into the forecast-calm third of the
session. Adding a fourth arm to that comparison prices the rung directly.

The second is quieter. execution_value.py defaults to the local extract, which later turned out
to be a stale partial build contaminated on 10 of its 14 sessions, so the published 29% figure
comes from that data. This runs the same construction on the maintained store with the opening,
spread and latency filters applied.

Four selections of events on each test session:

    uniform          every event, the trade-anytime baseline
    calm_HAR         the calmest third by a HAR-only forecast
    calm_flow        the calmest third by HAR plus the adopted flow block
    calm_flow_wide   the calmest third by HAR plus flow plus rv_120s and rv_600s

uniform to calm_flow is the value of timing at all. calm_flow to calm_flow_wide is what the new
column adds, which is the number the report is missing.

    uv run python scripts/exec_value_wide.py --days 20
"""
from __future__ import annotations

import argparse
import glob
import os
import sys

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from ofv.arms import GBM_KW
from ofv.features import EPS, FLOW, HAR
from ofv.forward_rv import log_rv_target
from ofv.vol_curve import trailing_rv

STORES = [r"F:\intraday\htmicro_features\ES-2026-04",
          r"F:\intraday\htmicro_features\ES-2026-05"]
WIDE = ["rv_120s", "rv_600s"]
HZ = "rv_fwd_10s"
TICK_PTS = 0.25
Q = 1 / 3
META = ["ts_event_utc", "ts_recv_utc", "mid", "spread_ticks",
        "seconds_since_rth_open", "seconds_until_rth_close"]


def band(x):
    x = np.asarray(x, dtype="float64")
    m = x.mean()
    sem = x.std(ddof=1) / np.sqrt(len(x)) if len(x) > 1 else float("nan")
    return m, m - 2 * sem, m + 2 * sem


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
    df[HZ] = log_rv_target(ts, mid, 10.0, seconds_until_close=close)
    cols = list(dict.fromkeys(HAR + FLOW + WIDE + [HZ, "mid", "spread_ticks"]))
    clean = df[cols].replace([np.inf, -np.inf], np.nan)
    df = df.loc[clean.notna().all(axis=1), cols].reset_index(drop=True)
    if len(df) < 5_000:
        return None
    if len(df) > cap:
        df = df.iloc[np.linspace(0, len(df) - 1, cap).astype(int)].reset_index(drop=True)
    return df


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--days", type=int, default=20)
    ap.add_argument("--cap", type=int, default=60_000)
    ap.add_argument("--max-spread", type=float, default=4.0)
    ap.add_argument("--skip-open", type=float, default=5.0)
    ap.add_argument("--max-lat-ms", type=float, default=1000.0)
    args = ap.parse_args()

    files = []
    for st in STORES:
        files += [f for f in sorted(glob.glob(os.path.join(st, "*.parquet")))
                  if os.path.getsize(f) > 200 * 1024**2]
    files.sort(key=lambda f: os.path.basename(f)[9:19])
    files = files[:args.days]

    days = []
    for k, fp in enumerate(files, 1):
        d = load_day(fp, args.cap, args.max_spread, args.skip_open, args.max_lat_ms)
        if d is not None:
            days.append(d)
        print(f"   loaded {k}/{len(files)} {os.path.basename(fp)[9:19]} "
              f"{0 if d is None else len(d):>7,}", flush=True)

    scale = 1e9 if np.median(days[0]["mid"]) > 1e6 else 1.0
    print(f"\n{len(days)} sessions, {len(days) - 1} folds, maintained store, "
          f"opening {args.skip_open:g}s dropped, spread <= {args.max_spread:g} ticks")

    arms = {"calm_HAR": HAR, "calm_flow": HAR + FLOW, "calm_flow_wide": HAR + FLOW + WIDE}
    groups = ["uniform"] + list(arms)
    vol = {g: [] for g in groups}
    bps = {g: [] for g in groups}

    for i in range(1, len(days)):
        tr = pd.concat(days[:i], ignore_index=True)
        te = days[i]
        ytr = tr[HZ].to_numpy()
        realized = np.exp(te[HZ].to_numpy()) - EPS
        half_spread_bps = (te["spread_ticks"].to_numpy() * TICK_PTS
                           / (te["mid"].to_numpy() / scale)) * 1e4 / 2
        sel = {"uniform": np.ones(len(te), dtype=bool)}
        for a, cols in arms.items():
            m = HistGradientBoostingRegressor(**GBM_KW).fit(tr[cols].to_numpy(), ytr)
            pred = m.predict(te[cols].to_numpy())
            sel[a] = pred <= np.quantile(pred, Q)
        for g in groups:
            mask = sel[g]
            vol[g].append(float(np.mean(realized[mask])))
            bps[g].append(float(np.mean(half_spread_bps[mask])))
        del tr
        print(f"   fold {i}/{len(days) - 1}", flush=True)

    print(f"\n1. what each scheduler trades through, mean of {len(days) - 1} folds")
    u_vol, u_bps = np.mean(vol["uniform"]), np.mean(bps["uniform"])
    print(f"   {'selection':>15} {'realized vol':>14} {'vs uniform':>11} {'half-spread bps':>16}")
    for g in groups:
        vm, bm = np.mean(vol[g]), np.mean(bps[g])
        red = "" if g == "uniform" else f"{(vm / u_vol - 1) * 100:>+10.1f}%"
        print(f"   {g:>15} {vm:>14.3e} {red:>11} {bm:>16.4f}")

    print("\n2. volatility reduction against trading uniformly, per fold")
    uvec = np.array(vol["uniform"])
    for g in arms:
        m, lo, hi = band((np.array(vol[g]) / uvec - 1) * 100)
        print(f"   {g:>15} {m:>+7.1f}%  [{lo:>+6.1f}%, {hi:>+6.1f}%]")

    print("\n3. the number the report is missing. What the two rungs add on top of the flow block.")
    d_vol = np.array(vol["calm_flow"]) - np.array(vol["calm_flow_wide"])
    rel = (np.array(vol["calm_flow_wide"]) / np.array(vol["calm_flow"]) - 1) * 100
    m, lo, hi = band(rel)
    verdict = "rungs better" if hi < 0 else ("flow better" if lo > 0 else "within noise")
    print(f"   further cut in volatility traded through: {m:>+.2f}% [{lo:>+.2f}%, {hi:>+.2f}%] "
          f"{verdict}")
    m2, lo2, hi2 = band(d_vol)
    print(f"   in absolute volatility units: {m2:>+.3e} [{lo2:>+.3e}, {hi2:>+.3e}]")
    print(f"   folds where the rungs picked a calmer third: {int((d_vol > 0).sum())} "
          f"of {len(d_vol)}")

    print("\n   Timing risk scales with the volatility traded through, so a further cut of x%")
    print("   is a further x% off the timing-risk component of implementation shortfall.")


if __name__ == "__main__":
    main()
