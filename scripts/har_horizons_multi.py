"""How the extended volatility ladder behaves as the forecast horizon grows.

WHAT THIS ANSWERS
-----------------
The feature-store test scored 1s, 5s, 10s and 30s and the gain grew at every step, which leaves
open whether it keeps growing or turns over somewhere further out. This runs the same comparison
to 300 seconds.

It also asks a second question. Can a single trailing window predict how far the midpoint moves,
rather than how much total volatility arrives. Those are different quantities and the script
scores both.

THE TWO TARGETS
---------------
  rvfwd   forward realized volatility over the next H seconds, as a log.
          Add up every squared mid return inside the window and take the root.
          Measures TOTAL DISTANCE TRAVELLED. A price that rises ten ticks and falls ten ticks
          scores high here.

  move    absolute change in the midpoint over the next H seconds, in ticks.
          Measures NET DISPLACEMENT. The same path scores zero here.

Both discard direction, so both are answerable by a volatility column. A signed target is not,
because squaring erases sign, and that case is covered in `ladder_in_sample_stats.py`.

THE ARMS
--------
  har         rv at 1s, 5s, 10s, which is the ladder as the store stops today
  har_wide    that plus rv_120s and rv_600s
  wide_only   the two long rungs with no HAR at all
  rv120_only  a single column, which is the "using only that feature" case

WHY THE DESIGN IS SHAPED THIS WAY
---------------------------------
Model class is held fixed across arms, so a difference is attributable to the columns rather than
to tuning. Nothing here is the best achievable forecast, and that is deliberate.

The ladder and both targets are built on the full 1-second path before any subsampling. Realized
volatility over a thinned sample of a window is not realized volatility over that window, and it
understates by an amount that scales with sampling density. Building first keeps the row cap from
changing the estimator.

Trailing windows are bounded by event index rather than timestamp, matching the feature-store
work. On a clean 1-second grid the two agree, and keeping the convention means the numbers sit
beside those results without a caveat.

Walk-forward by session. Training rows never come from a session that is later scored.

ASSUMPTIONS, AND WHERE THEY BITE
--------------------------------
  The grid is exactly one row a second, so a window of H seconds is exactly H rows. Gaps in the
  feed would break that. The data carries no gaps inside regular hours on the sessions used.

  Mid is the midpoint of the top of book. When one side is thin that midpoint is not a price, and
  the opening dislocation documented in HFT_REPORT.md is the case that matters. Regular hours only
  is the partial defence here, and it is weaker than the 5-second opening filter used on the
  feature store.

  The last H seconds of each session are dropped, so no target reaches past the close.

  Sessions are treated as independent when the per-arm means are compared. Consecutive scored
  sessions share most of their training window, so any t computed downstream runs high.

  VX at 1-second resolution carries an unchanged midpoint on about 97% of seconds, so its R2 is
  low everywhere and the arms separate less than they appear to.

WHAT IT FOUND
-------------
On forward realized volatility the gain keeps climbing to 300 seconds and does not turn over. At
the 1-second horizon it goes negative, because on 1-second data the shortest rung is itself the
1-second target and a long window dilutes it. The column earns its place from about 5 seconds up.

On the midpoint-move target the gain peaks near 120 seconds and falls at 300, so the two targets
part company at the long end.

DATA
----
One-second BBO. ES and VX only. NQ and RTY have no 1-second archive, and EST/NQT/RLT/YMT are BTIC
contracts at roughly 1,650 trades a day rather than outrights. The four-contract question is
answered in `ladder_in_sample_stats.py` against the kb2 capture instead.

    uv run python scripts/har_horizons_multi.py --inst ES
    uv run python scripts/har_horizons_multi.py --inst VX --sessions 150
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

DIRS = {"ES": r"F:\data\databento\ES_bbo_1s", "VX": r"F:\data\databento\VIX_bbo_1s"}
TICK = {"ES": 0.25, "VX": 0.05}
HAR = [1.0, 5.0, 10.0]
WIDE = [120.0, 600.0]
HORIZONS = [1, 5, 10, 30, 60, 120, 300]
GBM = {"max_iter": 100, "learning_rate": 0.08, "max_leaf_nodes": 31, "random_state": 0}
EPS = 1e-9

ARMS = {
    "har": [f"rv_{h:g}s" for h in HAR],
    "har_wide": [f"rv_{h:g}s" for h in HAR + WIDE],
    "wide_only": [f"rv_{h:g}s" for h in WIDE],
    "rv120_only": ["rv_120s"],
}


def load_day(fp: str, inst: str, cap: int, rth_only: bool):
    df = pd.read_parquet(fp, columns=["bid_px_00", "ask_px_00", "chicago_timestamp"])
    df = df.dropna(subset=["bid_px_00", "ask_px_00"])
    if len(df) < 5_000:
        return None
    ct = pd.to_datetime(df["chicago_timestamp"])
    if rth_only:
        t = ct.dt.time
        df = df.loc[(t >= pd.Timestamp("08:30").time()) & (t <= pd.Timestamp("15:00").time())]
    if len(df) < 5_000:
        return None
    df = df.reset_index(drop=True)
    mid = ((df["bid_px_00"] + df["ask_px_00"]) / 2.0).to_numpy("float64")
    # A clean 1-second grid, so a window of H seconds is exactly H rows.
    ts = (np.arange(len(mid), dtype="int64")) * 1_000_000_000

    out = {}
    for h in HAR + WIDE:
        out[f"rv_{h:g}s"] = trailing_rv(ts, mid, h)

    n = len(mid)
    for H in HORIZONS:
        fwd = np.full(n, np.nan)
        fwd[: n - H] = mid[H:] - mid[: n - H]
        # target A: forward realized vol over the next H seconds, as a log
        r = np.zeros(n)
        good = (mid[1:] > 0) & (mid[:-1] > 0)
        r[1:][good] = np.log(mid[1:][good] / mid[:-1][good])
        c = np.concatenate([[0.0], np.cumsum(r ** 2)])
        rv = np.full(n, np.nan)
        rv[: n - H] = np.sqrt(np.clip(c[H:][: n - H] - c[: n - H], 0.0, None))
        out[f"rvfwd_{H}"] = np.log(rv + EPS)
        # target B: absolute midpoint change over the next H seconds, in ticks
        out[f"move_{H}"] = np.abs(fwd) / TICK[inst]

    d = pd.DataFrame(out)
    d = d.replace([np.inf, -np.inf], np.nan).dropna().reset_index(drop=True)
    if len(d) < 2_000:
        return None
    if len(d) > cap:
        d = d.iloc[np.linspace(0, len(d) - 1, cap).astype(int)].reset_index(drop=True)
    return d


def dm(x):
    x = np.asarray(x, dtype="float64")
    if len(x) < 3 or x.std(ddof=1) == 0:
        return float("nan")
    return float(x.mean() / (x.std(ddof=1) / np.sqrt(len(x))))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--inst", default="ES", choices=list(DIRS))
    ap.add_argument("--sessions", type=int, default=250)
    ap.add_argument("--cap", type=int, default=10_000)
    ap.add_argument("--train", type=int, default=20)
    ap.add_argument("--step", type=int, default=25)
    ap.add_argument("--full-session", action="store_true")
    args = ap.parse_args()

    files = sorted(glob.glob(os.path.join(DIRS[args.inst], "*.parquet")))[-args.sessions:]
    days = []
    for k, fp in enumerate(files, 1):
        d = load_day(fp, args.inst, args.cap, not args.full_session)
        if d is not None:
            days.append(d)
        if k % 25 == 0 or k == len(files):
            print(f"   loaded {k}/{len(files)}, kept {len(days)}", flush=True)

    print(f"\n{args.inst}: {len(days)} sessions, {np.median([len(d) for d in days]):,.0f} rows "
          f"each, {os.path.basename(files[0])[:8]} to {os.path.basename(files[-1])[:8]}")
    print(f"ladder stops at {HAR[-1]:g}s, extended by {', '.join(f'{w:g}s' for w in WIDE)}\n")

    per = {t: {H: {a: [] for a in ARMS} for H in HORIZONS} for t in ("rvfwd", "move")}
    base = {t: {H: [] for H in HORIZONS} for t in ("rvfwd", "move")}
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
                    base[t][H].append(float(np.mean(yy)))
                    for a, c in ARMS.items():
                        per[t][H][a].append(oos_r2(yy, fits[a].predict(te[c].to_numpy()), ybar))
        del tr
        print(f"   refit at session {start}, scored "
              f"{len(per['rvfwd'][HORIZONS[0]]['har'])}", flush=True)

    n = len(per["rvfwd"][HORIZONS[0]]["har"])
    for t, label in (("rvfwd", "forward realized volatility"),
                     ("move", "absolute midpoint move, in ticks")):
        print(f"\n=== {args.inst}: {label}, out-of-sample R2, mean of {n} sessions ===")
        print(f"   {'horizon':>8s} " + " ".join(f"{a:>11s}" for a in ARMS)
              + f" {'wide gain':>10s} {'t':>7s}")
        for H in HORIZONS:
            g = np.array(per[t][H]["har_wide"]) - np.array(per[t][H]["har"])
            print(f"   {f'{H}s':>8s} "
                  + " ".join(f"{np.mean(per[t][H][a]):>11.4f}" for a in ARMS)
                  + f" {g.mean():>+10.4f} {dm(g):>7.2f}")
        print(f"   sessions where the two rungs helped, by horizon: "
              + ", ".join(f"{H}s {int((np.array(per[t][H]['har_wide']) - np.array(per[t][H]['har']) > 0).sum())}/{n}"
                          for H in HORIZONS))

    print(f"\n=== {args.inst}: what one column does alone ===")
    print(f"   {'horizon':>8s} {'rv120 only':>11s} {'har':>11s} {'share of har':>13s}   target")
    for t, label in (("rvfwd", "fwd realized vol"), ("move", "abs mid move")):
        for H in HORIZONS:
            a, b = np.mean(per[t][H]["rv120_only"]), np.mean(per[t][H]["har"])
            sh = f"{a / b:>12.0%}" if b > 0 else "n/a"
            print(f"   {f'{H}s':>8s} {a:>11.4f} {b:>11.4f} {sh:>13s}   {label}")


if __name__ == "__main__":
    main()
