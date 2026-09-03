"""Does the shape of the realized-vol curve add over its levels? Tested on 430 sessions.

The same question as vol_term_structure_es.py, on a dataset that can actually answer it.

That script ran on a 14-session copy of the message-by-message store and could not resolve
anything: every candidate gain moved by more than its own size when the subsample density
changed, because 5M events a session had to be thinned to fit a model. The shared 1-second BBO
store removes both problems at once. The store holds 522 daily files of which 430 are usable,
against 14 sessions in the local extract, and a session is
about 23,400 one-second rows, so the model sees every row and nothing is subsampled.

Two things are given up by moving to 1-second sampling and both are worth stating. There is no
MSP column here, so the RV(mid) minus RV(MSP) noise split cannot be tested on this store. And the
horizon ladder has to start above the sampling interval, so this measures a 10s to 1800s curve
rather than the 0.1s to 600s one. The question is the same and the scale is coarser.

What is gained, besides sessions: this store carries BBO sizes and counts, so the book-thinness
filter can be a size filter rather than a spread proxy, which is what the earlier note said
should be tried.

Design:

    baseline    the trailing RV ladder as levels, which is what HAR is
    shape       plus slope and curvature of that ladder
    book        plus BBO size and count state, as a separate pre-registered block

Refit on a rolling 60-session window every 20 sessions, then score each of the next 20 sessions
on its own. That gives roughly 450 independent daily gain observations off about 23 fits per arm,
so the test has power without the cost of refitting daily. Diebold-Mariano on the daily gains,
Holm across the blocks and horizons.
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
from ofv.forward_rv import log_rv_target
from ofv.vol_curve import curve_shape, rv_ladder

STORE = r"F:\data\databento\ES_bbo_1s"

LADDER = [10.0, 30.0, 60.0, 300.0, 900.0, 1800.0]
FWD = {"fwd_30s": 30.0, "fwd_60s": 60.0, "fwd_300s": 300.0, "fwd_900s": 900.0}

RTH_OPEN, RTH_CLOSE = 8 * 3600 + 30 * 60, 15 * 3600      # Chicago, seconds since midnight
TICK = 0.25

BASE = [f"rv_{h:g}s" for h in LADDER]
BLOCKS = {
    "shape": ["rvc_slope", "rvc_curv"],
    "book": ["spread_ticks", "log_bid_sz", "log_ask_sz", "sz_imb", "log_bid_ct", "log_ask_ct"],
}

# Independent replication of the shared-store result. There, HAR's ladder stopping at 10s was
# the binding limitation and adding 120s/600s rungs was worth +0.037 R2 over the whole adopted
# block, while the shape reduction added nothing on top. This reproduces that comparison on a
# different dataset: hold the baseline to short rungs only, then add the long ones back.
SHORT_BASE = [f"rv_{h:g}s" for h in (10.0, 30.0, 60.0)]
LONG_BLOCKS = {
    "long": [f"rv_{h:g}s" for h in (300.0, 900.0, 1800.0)],
    "shape": ["rvc_slope", "rvc_curv"],
    "long+shape": [f"rv_{h:g}s" for h in (300.0, 900.0, 1800.0)] + ["rvc_slope", "rvc_curv"],
}


def load_day(fp: str, max_spread: float, min_size: int):
    """One RTH session of 1-second bars with the ladder, the shape and the forward targets.

    Every row is kept: at about 23,400 rows a session there is no reason to subsample, which is
    the point of using this store.
    """
    cols = ["chicago_timestamp", "bid_px_00", "ask_px_00", "bid_sz_00", "ask_sz_00",
            "bid_ct_00", "ask_ct_00"]
    df = pd.read_parquet(fp, columns=cols)
    ts = pd.to_datetime(df["chicago_timestamp"])
    sod = ts.dt.hour * 3600 + ts.dt.minute * 60 + ts.dt.second
    keep = (sod >= RTH_OPEN) & (sod < RTH_CLOSE)

    bid, ask = df["bid_px_00"], df["ask_px_00"]
    keep &= (bid > 0) & (ask > 0) & (ask >= bid)
    spread = (ask - bid) / TICK
    if max_spread > 0:
        keep &= spread <= max_spread
    if min_size > 0:
        keep &= np.minimum(df["bid_sz_00"], df["ask_sz_00"]) >= min_size

    df = df.loc[keep].copy()
    if len(df) < 5_000:
        return None
    df["sod"] = sod.loc[keep].to_numpy()
    df = df.sort_values("sod").reset_index(drop=True)

    tsec = df["sod"].to_numpy("float64")
    tns = (tsec * 1e9).astype("int64")
    mid = ((df["bid_px_00"] + df["ask_px_00"]) / 2.0).to_numpy("float64")

    lad = rv_ladder(tns, mid, LADDER)
    for h in LADDER:
        df[f"rv_{h:g}s"] = lad[h]
    _, slope, curv = curve_shape(lad)
    df["rvc_slope"], df["rvc_curv"] = slope, curv

    df["spread_ticks"] = (df["ask_px_00"] - df["bid_px_00"]) / TICK
    df["log_bid_sz"] = np.log1p(df["bid_sz_00"])
    df["log_ask_sz"] = np.log1p(df["ask_sz_00"])
    df["sz_imb"] = ((df["bid_sz_00"] - df["ask_sz_00"])
                    / (df["bid_sz_00"] + df["ask_sz_00"]).replace(0, np.nan))
    df["log_bid_ct"] = np.log1p(df["bid_ct_00"])
    df["log_ask_ct"] = np.log1p(df["ask_ct_00"])

    until_close = RTH_CLOSE - tsec
    for name, h in FWD.items():
        df[name] = log_rv_target(tns, mid, h, seconds_until_close=until_close)

    cols_keep = BASE + [c for b in BLOCKS.values() for c in b] + list(FWD)
    clean = df[cols_keep].replace([np.inf, -np.inf], np.nan)
    df = df.loc[clean.notna().all(axis=1), cols_keep].reset_index(drop=True)
    return df if len(df) >= 3_000 else None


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
    ap.add_argument("--store", default=STORE)
    ap.add_argument("--days", type=int, default=0, help="0 = all sessions")
    ap.add_argument("--train", type=int, default=60, help="rolling train window, sessions")
    ap.add_argument("--step", type=int, default=20, help="sessions scored per refit")
    ap.add_argument("--max-spread", type=float, default=4.0)
    ap.add_argument("--min-size", type=int, default=0)
    ap.add_argument("--replicate", action="store_true",
                    help="short-rung baseline plus long rungs, replicating the shared-store test")
    args = ap.parse_args()

    files = sorted(glob.glob(os.path.join(args.store, "2*.parquet")))
    if args.days:
        files = files[:args.days]
    days, labels = [], []
    for k, fp in enumerate(files, 1):
        d = load_day(fp, args.max_spread, args.min_size)
        if d is not None:
            days.append(d)
            labels.append(os.path.basename(fp)[:8])
        if k % 50 == 0:
            print(f"   loaded {k}/{len(files)}, kept {len(days)}", flush=True)
    print(f"{len(days)} usable sessions, {np.median([len(d) for d in days]):,.0f} rows/session, "
          f"{labels[0]} to {labels[-1]}")
    print(f"no subsampling; spread filter <= {args.max_spread:g} ticks"
          + (f", min BBO size >= {args.min_size}" if args.min_size else ""))

    horizons = list(FWD)
    base_cols, blocks = (SHORT_BASE, LONG_BLOCKS) if args.replicate else (BASE, BLOCKS)
    if args.replicate:
        print(f"REPLICATION MODE: baseline is {len(base_cols)} short rungs "
              f"({', '.join(base_cols)}); blocks add the long ones back")
    per_day = {h: {"base": [], **{b: [] for b in blocks}} for h in horizons}
    scored = 0
    for start in range(args.train, len(days), args.step):
        tr = pd.concat(days[max(0, start - args.train):start], ignore_index=True)
        test = days[start:start + args.step]
        for h in horizons:
            ybar = float(tr[h].mean())
            fits = {"base": HistGradientBoostingRegressor(**GBM_KW)
                    .fit(tr[base_cols].to_numpy(), tr[h].to_numpy())}
            for b, cols in blocks.items():
                fits[b] = HistGradientBoostingRegressor(**GBM_KW).fit(
                    tr[base_cols + cols].to_numpy(), tr[h].to_numpy())
            for te in test:
                y = te[h].to_numpy()
                per_day[h]["base"].append(
                    oos_r2(y, fits["base"].predict(te[base_cols].to_numpy()), ybar))
                for b, cols in blocks.items():
                    per_day[h][b].append(
                        oos_r2(y, fits[b].predict(te[base_cols + cols].to_numpy()), ybar))
        scored += len(test)
        print(f"   refit at session {start}, scored {scored}", flush=True)

    n = len(per_day[horizons[0]]["base"])
    print(f"\n1. out-of-sample R2 over the RV ladder, mean of {n} scored sessions")
    print(f"   {'horizon':>9s} {'ladder':>9s} " + " ".join(f"{b:>11s}" for b in blocks))
    for h in horizons:
        b0 = np.mean(per_day[h]["base"])
        print(f"   {h:>9s} {b0:>9.4f} "
              + " ".join(f"{np.mean(per_day[h][b]) - b0:>+11.4f}" for b in blocks))

    print(f"\n2. Diebold-Mariano on the per-session gain, Holm over "
          f"{len(horizons) * len(blocks)} tests")
    raw = {}
    for h in horizons:
        b0 = np.asarray(per_day[h]["base"])
        for b in blocks:
            raw[f"{b}/{h}"] = dm(np.asarray(per_day[h][b]) - b0)
    adj = holm([(k, v[1]) for k, v in raw.items()])
    print(f"   {'block/horizon':>18s} {'gain':>9s} {'t':>8s} {'p raw':>9s} {'p Holm':>9s}"
          f"  {'sessions up':>12s}")
    for h in horizons:
        for b in blocks:
            k = f"{b}/{h}"
            g = np.asarray(per_day[h][b]) - np.asarray(per_day[h]["base"])
            t, p = raw[k]
            print(f"   {k:>18s} {g.mean():>+9.4f} {t:>8.2f} {p:>9.2e} {adj[k]:>9.2e}"
                  f"  {int((g > 0).sum()):>5d}/{len(g):<5d}")

    win = [k for k in raw if adj[k] < 0.05 and raw[k][0] > 0]
    print("\n3. survives the correction: " + (", ".join(sorted(win)) if win else "nothing"))
    print(f"   {n} scored sessions against 13 in vol_term_structure_es.py. At this sample a real")
    print("   effect of +0.005 R2 is unmissable and a null is conclusive, so unlike that script")
    print("   this test can distinguish the two.")

    out = os.path.join(os.path.dirname(__file__), "..", "vol_shape_1s_scores.npz")
    np.savez(out, **{f"{h}|{k}": np.asarray(v)
                     for h in horizons for k, v in per_day[h].items()})
    print(f"   per-session scores written to {os.path.normpath(out)}")


if __name__ == "__main__":
    main()
