"""The extended HAR ladder across horizons, on all four contracts, from the capture data.

Supersedes the 1-second version. The databento 1-second archive only covers ES and VX, so two of
the four contracts could not be tested there at all. The kb2-format capture under
`tdesauty\\kb2_clean` carries ES, NQ, RTY and YM on matching dates at nanosecond resolution, which
is both the right instruments and a finer grid than the store.

That grid matters for the shortest horizons. On 1-second bars the shortest HAR rung is 1 second,
which is also the 1-second target, so the long rungs could only dilute it and the measured gain
came out negative. Here the ladder starts at 10ms and matches what the feature store carries, so
the short end is a fair comparison rather than an artefact of the sampling.

Two targets, because the question names the second one.

    forward realized volatility over the horizon, as a log
    absolute change in the midpoint over the horizon, in ticks

Arms isolate the single column so the "only that feature" case is answerable.

    har         10ms, 100ms, 1s, 10s, the ladder as the store stops today
    har_wide    that plus 120s and 600s
    rv120_only  one column

Tick size is measured from the data rather than assumed. Prices arrive as scaled integers.

    uv run python scripts/har_horizons_kb2.py --inst ES
    uv run python scripts/har_horizons_kb2.py --inst NQ --sessions 30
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

from ofv.arms import oos_r2
from ofv.vol_curve import trailing_rv

BASE = r"F:\tdesauty\kb2_clean"
ROOTS = {"ES": ["ESM6", "ESU6"], "NQ": ["NQM6", "NQU6"],
         "RTY": ["RTYM6", "RTYU6"], "YM": ["YMM6", "YMU6"]}
HAR = [0.01, 0.1, 1.0, 10.0]
WIDE = [120.0, 600.0]
HORIZONS = [1, 5, 10, 30, 60, 120, 300]
GBM = {"max_iter": 100, "learning_rate": 0.08, "max_leaf_nodes": 31, "random_state": 0}
EPS = 1e-9
RTH = (8 * 3600 + 30 * 60, 15 * 3600)          # 08:30 to 15:00 Chicago, in seconds

ARMS = {
    "har": [f"rv_{h:g}s" for h in HAR],
    "har_wide": [f"rv_{h:g}s" for h in HAR + WIDE],
    "rv120_only": ["rv_120s"],
}


def session_files(inst: str):
    out = []
    for root in ROOTS[inst]:
        out += sorted(glob.glob(os.path.join(BASE, f"{root}_L3_depth10_last_per_ns",
                                             "*.parquet")))
    return sorted(out, key=lambda f: os.path.basename(f))


def load_day(fp: str, cap: int, rth: bool):
    df = pd.read_parquet(fp, columns=["ts_ns", "bid_1_price", "ask_1_price"])
    df = df.dropna()
    if len(df) < 100_000:
        return None, None
    ts = df["ts_ns"].to_numpy("int64")
    bid = df["bid_1_price"].to_numpy("float64")
    ask = df["ask_1_price"].to_numpy("float64")
    del df

    # Tick size from the data. Prices are scaled integers, so this is the raw increment.
    d = np.abs(np.diff(bid))
    d = d[d > 0]
    tick = float(np.median(d)) if len(d) else 1.0

    sec = ((ts // 1_000_000_000) % 86400)
    # ts is UTC nanoseconds; Chicago is UTC-5 over this sample.
    sec = (sec - 5 * 3600) % 86400
    if rth:
        keep = (sec >= RTH[0]) & (sec <= RTH[1])
        ts, bid, ask = ts[keep], bid[keep], ask[keep]
    if len(ts) < 50_000:
        return None, None

    mid = (bid + ask) / 2.0
    del bid, ask
    n = len(mid)

    out = {}
    for h in HAR + WIDE:
        out[f"rv_{h:g}s"] = trailing_rv(ts, mid, h).astype("float32")

    r = np.zeros(n)
    good = (mid[1:] > 0) & (mid[:-1] > 0)
    r[1:][good] = np.log(mid[1:][good] / mid[:-1][good])
    csum = np.concatenate([[0.0], np.cumsum(r ** 2)])
    del r

    idx = np.arange(n)
    for H in HORIZONS:
        hi = np.searchsorted(ts, ts + int(H * 1e9), side="left")
        ok = hi < n
        fwd = np.full(n, np.nan)
        fwd[ok] = mid[hi[ok]] - mid[ok]
        out[f"move_{H}"] = (np.abs(fwd) / tick).astype("float32")
        rv = np.full(n, np.nan)
        rv[ok] = np.sqrt(np.clip(csum[hi[ok]] - csum[idx[ok]], 0.0, None))
        out[f"rvfwd_{H}"] = np.log(rv + EPS).astype("float32")
    del mid, csum, ts

    d = pd.DataFrame(out).replace([np.inf, -np.inf], np.nan).dropna().reset_index(drop=True)
    del out
    if len(d) < 5_000:
        return None, None
    if len(d) > cap:
        d = d.iloc[np.linspace(0, len(d) - 1, cap).astype(int)].reset_index(drop=True)
    return d, tick


def tstat(x):
    x = np.asarray(x, dtype="float64")
    if len(x) < 3 or x.std(ddof=1) == 0:
        return float("nan")
    return float(x.mean() / (x.std(ddof=1) / np.sqrt(len(x))))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--inst", default="ES", choices=list(ROOTS))
    ap.add_argument("--sessions", type=int, default=40)
    ap.add_argument("--cap", type=int, default=15_000)
    ap.add_argument("--train", type=int, default=10)
    ap.add_argument("--step", type=int, default=5)
    ap.add_argument("--full-session", action="store_true")
    args = ap.parse_args()

    files = session_files(args.inst)[-args.sessions:]
    days, ticks = [], []
    for k, fp in enumerate(files, 1):
        d, tk = load_day(fp, args.cap, not args.full_session)
        if d is not None:
            days.append(d)
            ticks.append(tk)
        print(f"   {k}/{len(files)} {os.path.basename(fp)[:10]} "
              f"{0 if d is None else len(d):>6,} kept={len(days)}", flush=True)

    print(f"\n{args.inst}: {len(days)} sessions, tick {np.median(ticks):g} in raw units, "
          f"{os.path.basename(files[0])[:10]} to {os.path.basename(files[-1])[:10]}")
    print(f"ladder {', '.join(f'{h:g}s' for h in HAR)} extended by "
          f"{', '.join(f'{w:g}s' for w in WIDE)}\n")

    per = {t: {H: {a: [] for a in ARMS} for H in HORIZONS} for t in ("rvfwd", "move")}
    for start in range(args.train, len(days), args.step):
        tr = pd.concat(days[max(0, start - args.train):start], ignore_index=True)
        test = days[start:start + args.step]
        for t in ("rvfwd", "move"):
            for H in HORIZONS:
                col = f"{t}_{H}"
                y, ybar = tr[col].to_numpy(), float(tr[col].mean())
                fits = {a: HistGradientBoostingRegressor(**GBM).fit(tr[c].to_numpy(), y)
                        for a, c in ARMS.items()}
                for te in test:
                    yy = te[col].to_numpy()
                    for a, c in ARMS.items():
                        per[t][H][a].append(oos_r2(yy, fits[a].predict(te[c].to_numpy()), ybar))
        del tr
        print(f"   refit at {start}, scored {len(per['rvfwd'][HORIZONS[0]]['har'])}", flush=True)

    n = len(per["rvfwd"][HORIZONS[0]]["har"])
    for t, label in (("rvfwd", "forward realized volatility"),
                     ("move", "absolute midpoint move, in ticks")):
        print(f"\n=== {args.inst}: {label}, OOS R2, mean of {n} sessions ===")
        print(f"   {'horizon':>8s} {'har':>9s} {'har_wide':>9s} {'rv120_only':>11s} "
              f"{'gain':>9s} {'t':>7s} {'up':>9s} {'alone/har':>10s}")
        for H in HORIZONS:
            hw = np.array(per[t][H]["har_wide"])
            h0 = np.array(per[t][H]["har"])
            a0 = np.mean(per[t][H]["rv120_only"])
            g = hw - h0
            sh = f"{a0 / np.mean(h0):>9.0%}" if np.mean(h0) > 0 else "n/a"
            print(f"   {f'{H}s':>8s} {np.mean(h0):>9.4f} {np.mean(hw):>9.4f} {a0:>11.4f} "
                  f"{g.mean():>+9.4f} {tstat(g):>7.2f} {f'{int((g>0).sum())}/{n}':>9s} {sh:>10s}")


if __name__ == "__main__":
    main()
