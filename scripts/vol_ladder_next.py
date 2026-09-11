"""What else is missing from the volatility ladder, after the 2-minute rung.

vol_shape_shared.py established one thing. The store's HAR ladder stops at 10 seconds, and
adding trailing realized vol at 2 and 10 minutes is worth +0.0370 R2 over the adopted
67-feature block. It also killed two indirect routes to the same information, the shape
reduction and the MSP noise split, by testing them against those raw rungs rather than against
the bare baseline.

That result says where the information is. It does not say the ladder is finished. This script
asks what else the ladder cannot express, and it uses the bar that killed the last two ideas:

    baseline = HAR + FLOW + rv_120s + rv_600s

Anything that beats the bare baseline and not this one is another indirect route and should be
dropped. Five candidates, each with a reason to exist rather than a hope:

  jump        Realized variance squares returns, so one large move dominates a window. On
              2026-04-08 the ten largest of about four million one-event returns carry 59% of
              the session's RV. A ladder built on RV alone is therefore partly a jump detector,
              and jumps decay far faster than continuous volatility. Bipower variation
              estimates the continuous part and RV minus BV the jump part. If the two persist
              differently, separating them beats the total.

  semivar     RV throws away the sign of each return. Downside and upside variation of the same
              size predict different amounts of future movement. The store carries only totals,
              at any horizon.

  harq        A realized vol measured off few events, or off one large move, is measured
              imprecisely, and a forecaster that treats a noisy reading like a clean one
              attenuates its own coefficient. Realized quarticity measures that imprecision.
              HAR-Q scales the RV term by its square root, so both the level and the product
              go in.

  intensity   The only block here that never touches the price path. The store's clock is the
              packet, not the second, so equal wall-clock windows hold very different amounts
              of trading. This separates "the market is volatile" from "the market is busy".

  rungs       Whether 120s and 600s are the right two, or whether 30s, 60s, 300s and 1800s add
              more on top. This is the boring question and it decides what to actually ship.

  ctrl        Gaussian noise. It must come out at zero. If it does not, the framework rewards
              extra columns and no other row here means anything.

    uv run python scripts/vol_ladder_next.py
    uv run python scripts/vol_ladder_next.py --cap 30000 --train 10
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

from ofv.arms import GBM_KW, oos_r2
from ofv.features import FLOW, FWD_H, HAR
from ofv.forward_rv import log_rv_target
from ofv.vol_curve import (jump_split, trailing_intensity, trailing_quarticity,
                           trailing_rv, trailing_semivar)

STORES = [r"F:\intraday\htmicro_features\ES-2026-04",
          r"F:\intraday\htmicro_features\ES-2026-05"]

WIDE = ["rv_120s", "rv_600s"]
EXTRA_RUNGS = [30.0, 60.0, 300.0, 1800.0]

BLOCKS = {
    "jump": ["bv_120s", "jump_120s"],
    "jump_wide": ["bv_120s", "jump_120s", "bv_600s", "jump_600s"],
    "semivar": ["rvneg_120s", "rvpos_120s"],
    "harq": ["rq_120s", "rvq_120s"],
    "intensity": ["n_120s", "n_10s"],
    "rungs": [f"rv_{h:g}s" for h in EXTRA_RUNGS],
    "ctrl": ["ctrl_noise"],
}

META = ["ts_event_utc", "ts_recv_utc", "mid", "spread_ticks",
        "seconds_since_rth_open", "seconds_until_rth_close"]


def load_day(fp: str, cap: int, max_spread: float, skip_open: float, max_lat_ms: float,
             seed: int):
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

    for h in (120.0, 600.0):
        df[f"rv_{h:g}s"] = trailing_rv(ts, mid, h)
        bv, jp = jump_split(ts, mid, h)
        df[f"bv_{h:g}s"], df[f"jump_{h:g}s"] = bv, jp
    neg, pos = trailing_semivar(ts, mid, 120.0)
    df["rvneg_120s"], df["rvpos_120s"] = neg, pos
    rq = trailing_quarticity(ts, mid, 120.0)
    df["rq_120s"] = rq
    df["rvq_120s"] = df["rv_120s"] * rq ** 2          # the HAR-Q form, RV times sqrt(RQ)
    df["n_120s"] = trailing_intensity(ts, 120.0)
    df["n_10s"] = trailing_intensity(ts, 10.0)
    for h in EXTRA_RUNGS:
        df[f"rv_{h:g}s"] = trailing_rv(ts, mid, h)
    df["ctrl_noise"] = np.random.default_rng(seed).standard_normal(len(df))
    for name, h in FWD_H.items():
        df[name] = log_rv_target(ts, mid, h, seconds_until_close=close)

    extra = [c for b in BLOCKS.values() for c in b]
    cols = list(dict.fromkeys(HAR + FLOW + WIDE + extra + list(FWD_H)))
    clean = df[cols].replace([np.inf, -np.inf], np.nan)
    df = df.loc[clean.notna().all(axis=1), cols].reset_index(drop=True)
    if len(df) < 5_000:
        return None
    if len(df) > cap:
        df = df.iloc[np.linspace(0, len(df) - 1, cap).astype(int)].reset_index(drop=True)
    return df


def dm(d):
    d = np.asarray(d, dtype="float64")
    if len(d) < 3 or d.std(ddof=1) == 0:
        return float("nan"), float("nan")
    from scipy import stats as sps
    t = d.mean() / (d.std(ddof=1) / np.sqrt(len(d)))
    return t, 2 * (1 - sps.t.cdf(abs(t), len(d) - 1))


def holm(pairs):
    order = sorted(pairs, key=lambda kv: (np.isnan(kv[1]), kv[1]))
    m, out, run = len(order), {}, 0.0
    for i, (lab, p) in enumerate(order):
        adj = min(1.0, (m - i) * p) if not np.isnan(p) else float("nan")
        if not np.isnan(adj):
            run = max(run, adj)
        out[lab] = run
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cap", type=int, default=50_000)
    ap.add_argument("--train", type=int, default=14)
    ap.add_argument("--step", type=int, default=2)
    ap.add_argument("--max-spread", type=float, default=4.0)
    ap.add_argument("--skip-open", type=float, default=5.0)
    ap.add_argument("--max-lat-ms", type=float, default=1000.0)
    args = ap.parse_args()

    files = []
    for st in STORES:
        files += [f for f in sorted(glob.glob(os.path.join(st, "*.parquet")))
                  if os.path.getsize(f) > 200 * 1024**2]
    files.sort(key=lambda f: os.path.basename(f)[9:19])

    days, labels = [], []
    for k, fp in enumerate(files, 1):
        d = load_day(fp, args.cap, args.max_spread, args.skip_open, args.max_lat_ms, seed=k)
        if d is not None:
            days.append(d)
            labels.append(os.path.basename(fp)[9:19])
        print(f"   loaded {k}/{len(files)} {os.path.basename(fp)[9:19]} "
              f"{0 if d is None else len(d):>7,}", flush=True)

    base_cols = HAR + FLOW + WIDE
    print(f"\n{len(days)} sessions, {np.median([len(d) for d in days]):,.0f} rows each, "
          f"{labels[0]} to {labels[-1]}")
    print(f"baseline = HAR + FLOW + the two wide rungs = {len(base_cols)} features")
    print("Every gain below is measured over that, not over the bare baseline.\n")

    horizons = list(FWD_H)
    per = {h: {"base": [], **{b: [] for b in BLOCKS}} for h in horizons}
    for start in range(args.train, len(days), args.step):
        tr = pd.concat(days[max(0, start - args.train):start], ignore_index=True)
        test = days[start:start + args.step]
        for h in horizons:
            ybar = float(tr[h].mean())
            fits = {"base": HistGradientBoostingRegressor(**GBM_KW)
                    .fit(tr[base_cols].to_numpy(), tr[h].to_numpy())}
            for b, cols in BLOCKS.items():
                fits[b] = HistGradientBoostingRegressor(**GBM_KW).fit(
                    tr[base_cols + cols].to_numpy(), tr[h].to_numpy())
            for te in test:
                y = te[h].to_numpy()
                per[h]["base"].append(
                    oos_r2(y, fits["base"].predict(te[base_cols].to_numpy()), ybar))
                for b, cols in BLOCKS.items():
                    per[h][b].append(
                        oos_r2(y, fits[b].predict(te[base_cols + cols].to_numpy()), ybar))
        del tr
        print(f"   refit at session {start}, scored {len(per[horizons[0]]['base'])}", flush=True)

    n = len(per[horizons[0]]["base"])
    print(f"\n1. incremental OOS R2 over the wide baseline, mean of {n} scored sessions")
    print(f"   {'horizon':>10s} {'baseline':>10s} " + " ".join(f"{b:>10s}" for b in BLOCKS))
    for h in horizons:
        b0 = np.mean(per[h]["base"])
        print(f"   {h:>10s} {b0:>10.4f} "
              + " ".join(f"{np.mean(per[h][b]) - b0:>+10.4f}" for b in BLOCKS))

    print(f"\n2. paired test per block, longest horizon ({horizons[-1]}), {n} sessions")
    h = horizons[-1]
    raw = {}
    print(f"   {'block':>12s} {'mean gain':>10s} {'t':>7s} {'p':>8s} {'positive':>10s}")
    for b in BLOCKS:
        d = np.array(per[h][b]) - np.array(per[h]["base"])
        t, p = dm(d)
        raw[b] = p
        print(f"   {b:>12s} {d.mean():>+10.4f} {t:>7.2f} {p:>8.4f} "
              f"{f'{int((d > 0).sum())} of {len(d)}':>10s}")
    adj = holm(list(raw.items()))
    print("\n3. Holm-adjusted p, correcting for testing seven blocks at once")
    for b in BLOCKS:
        verdict = "survives" if adj[b] < 0.05 else "null"
        print(f"   {b:>12s} {adj[b]:>8.4f}  {verdict}")

    print("\n4. the control")
    d = np.array(per[h]["ctrl"]) - np.array(per[h]["base"])
    print(f"   Gaussian noise gains {d.mean():+.4f} with t of {dm(d)[0]:.2f}. A number away from "
          f"zero here\n   invalidates every other row.")


if __name__ == "__main__":
    main()
