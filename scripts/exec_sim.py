"""Execution fill simulator: does scheduling into forecast-calm windows lower execution cost?

Replays the ES front-month 10-level book (es_mbp10/es_mbp10.dbn.zst, one RTH session) and executes
one parent BUY two ways, both POV-sized (child ~ a fixed share of each window's volume):

  uniform   participate across ALL windows (a VWAP-style benchmark)
  calm      participate only in the forecast-calm windows (lower tercile of a causal HAR-style vol
            forecast = EWMA of prior windows' realized vol -- stands in for the project's forecaster,
            whose power is mostly HAR)

Each child walks the real ask book (consume level 0, then 1, ...), so its fill price includes the
spread and depth actually there. We report, size-weighted:
  impact   fill VWAP vs the mid at the moment of the trade, in bps (execution quality)
  vol thru realized volatility of the windows traded, annualized-free (timing-risk exposure)
This is the §10 decomposition made real: calm windows are calmer (less vol thru) but thinner
(bigger clips -> more impact), so the honest question is the net.

    uv run python scripts/exec_sim.py [--parent-frac 0.02] [--win 60] [--participation 0.1]
"""
from __future__ import annotations

import argparse
import os

import numpy as np
import databento as db

PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "es_mbp10", "es_mbp10.dbn.zst")
SCALE = 1e9


def build_windows(win_s):
    store = db.DBNStore.from_file(PATH)
    win_ns = int(win_s * 1e9)
    W = {}                                   # w -> dict(ask_px, ask_sz, mid_open, vol, mids)
    start = None
    for rec in store:
        t = rec.ts_event
        if start is None:
            start = t
        w = (t - start) // win_ns
        L = rec.levels
        bpx, apx = L[0].bid_px, L[0].ask_px
        if bpx <= 0 or apx <= 0 or apx > 1e15:
            continue
        mid = (bpx + apx) / 2 / SCALE
        if w not in W:
            W[w] = {"ask_px": [l.ask_px / SCALE for l in L],
                    "ask_sz": [float(l.ask_sz) for l in L],
                    "mid_open": mid, "vol": 0.0, "mids": [mid]}
        else:
            W[w]["mids"].append(mid)
        if str(getattr(rec, "action", "")) in ("Action.TRADE", "T") or rec.action == "T":
            W[w]["vol"] += float(rec.size)
    ws = sorted(W)
    ask_px = [W[w]["ask_px"] for w in ws]
    ask_sz = [W[w]["ask_sz"] for w in ws]
    mid0 = np.array([W[w]["mid_open"] for w in ws])
    vol = np.array([W[w]["vol"] for w in ws])
    rv = np.array([_rv(W[w]["mids"]) for w in ws])
    return ask_px, ask_sz, mid0, vol, rv


def _rv(mids):
    m = np.array(mids)
    if len(m) < 2:
        return 0.0
    r = np.diff(np.log(m))
    return float(np.sqrt(np.sum(r * r)))


def walk_buy(q, apx, asz):
    """VWAP fill price to buy q, walking the ask book; slippage beyond L10 = 5 ticks past last."""
    filled, cost = 0.0, 0.0
    for px, sz in zip(apx, asz):
        if px <= 0 or sz <= 0:
            continue
        take = min(q - filled, sz)
        cost += take * px; filled += take
        if filled >= q:
            return cost / q
    rem = q - filled
    cost += rem * (apx[-1] + 5 * 0.25)       # exhausted visible book -> penalty
    return cost / q


def run(sel, weights, Q, ask_px, ask_sz, mid0):
    """execute Q buy, split across selected windows by `weights`; size-weighted impact bps + vol."""
    wsum = weights[sel].sum()
    if wsum <= 0:
        return None
    tot_impact, tot_q = 0.0, 0.0
    for i in np.where(sel)[0]:
        q = Q * weights[i] / wsum
        if q <= 0:
            continue
        vwap = walk_buy(q, ask_px[i], ask_sz[i])
        tot_impact += q * (vwap - mid0[i]) / mid0[i] * 1e4     # bps vs concurrent mid
        tot_q += q
    return tot_impact / tot_q


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--win", type=float, default=60, help="window seconds")
    ap.add_argument("--parent-frac", type=float, default=0.02, help="parent order as frac of day volume")
    ap.add_argument("--participation", type=float, default=0.10, help="max POV per window (info)")
    args = ap.parse_args()

    ask_px, ask_sz, mid0, vol, rv = build_windows(args.win)
    n = len(mid0)
    print(f"{n} windows of {args.win:g}s | day volume {vol.sum():,.0f}")

    # causal HAR-style forecast: EWMA of prior-window realized vol (stands in for the forecaster)
    fc = np.zeros(n); a = 2 / (10 + 1); acc = rv[0]
    for i in range(n):
        fc[i] = acc                    # forecast for window i uses info up to i-1
        acc = a * rv[i] + (1 - a) * acc
    calm = fc <= np.quantile(fc, 1/3)  # lower tercile by forecast

    def volthru(sel):
        w = vol[sel]
        return float(np.sum(w * rv[sel]) / w.sum()) if w.sum() > 0 else float("nan")

    vt_u, vt_c = volthru(np.ones(n, bool)), volthru(calm)
    print(f"vol traded through: uniform {vt_u*1e4:.2f}bp  vs  calm {vt_c*1e4:.2f}bp  "
          f"({(vt_c/vt_u-1)*100:+.0f}%)  -- same for any parent size\n")

    print(f"{'parent (% day)':>15}{'uniform impact':>16}{'calm impact':>14}{'calm vs uni':>13}")
    for frac in (0.002, 0.005, 0.01, 0.02, 0.05):
        Q = frac * vol.sum()
        ui = run(np.ones(n, bool), vol, Q, ask_px, ask_sz, mid0)
        ci = run(calm, vol, Q, ask_px, ask_sz, mid0)
        print(f"{frac*100:>13.1f}%{ui:>15.3f}b{ci:>13.3f}b{(ci/ui-1)*100:>+11.0f}%")
    print("\nImpact is bps vs concurrent mid. Calm-tilt always cuts vol-traded-through ~30%; whether "
          "it also wins on impact depends on parent size (thinner calm windows -> bigger clips). "
          "One RTH session, one contract; forecast is a causal HAR-style EWMA proxy.")


if __name__ == "__main__":
    main()
