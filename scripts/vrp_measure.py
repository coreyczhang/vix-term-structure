"""Measure the volatility risk premium (VRP) on our data, honestly.

Front-month VIX future VX.n.0 (F:\\data\\databento\\VIX_minute daily close, from 2018-11) is the
implied-vol proxy; subsequent realized vol of ES (baked into web/sizing.html) is the realized leg.

What this CAN show honestly:
  - the premium itself: VX front minus subsequent 21-day ES realized vol, in vol points;
  - the tail: what a short-vol position loses on spike days;
  - that a forecast-calm regime filter sidesteps most spike days (cuts the peak drawdown).

What it CANNOT show: a tradable carry Sharpe. Differencing a CONTINUOUS front-month misses the
roll-down that is the actual harvest, so the naive short P&L here understates the trade. A real
tradable backtest needs the VX term structure (front + next, or spot VIX) -- a data pull we have
not done. For the strategy Sharpe, see the literature (FINDINGS / docs/VOL_STRATEGIES.md).

    uv run python scripts/vrp_measure.py     (reads ~2400 VIX daily files; ~1-2 min)
"""
from __future__ import annotations

import glob
import json
import os
import re

import numpy as np
import pandas as pd

A = 252; SQ = np.sqrt(A); H = 21
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    vx, vd = [], []
    for f in sorted(glob.glob(r"F:\data\databento\VIX_minute\*.parquet")):
        try:
            c = pd.read_parquet(f, columns=["close"])["close"]
        except Exception:
            continue
        if len(c):
            vx.append(float(c.iloc[-1])); vd.append(os.path.basename(f).split(".")[0])
    vx = pd.Series(vx, index=vd, dtype="float64")

    D = json.loads(re.search(r"var DATA=(\{.*?\});",
        open(os.path.join(REPO, "web", "sizing.html"), encoding="utf-8").read()).group(1))
    es = pd.Series(D["r"], index=D["dates"], dtype="float64")

    idx = sorted(set(vx.index) & set(es.index))
    vx = vx.reindex(idx).to_numpy(); r = es.reindex(idx).to_numpy(); dates = np.array(idx)
    n = len(idx)
    print(f"aligned {n} days {idx[0]}..{idx[-1]}")

    rvf = np.full(n, np.nan)
    for t in range(n - H):
        rvf[t] = np.std(r[t+1:t+1+H], ddof=1) * SQ * 100
    prem = vx - rvf
    ok = ~np.isnan(prem)
    print("\n[VRP] VX front vs subsequent 21d ES realized vol (vol points):")
    print(f"  mean VX {np.nanmean(vx[ok]):.1f}   mean realized {np.nanmean(rvf[ok]):.1f}   "
          f"mean premium {np.nanmean(prem[ok]):+.2f}   positive on {np.mean(prem[ok] > 0):.0%} of days")
    q1, q2 = np.nanquantile(vx, [1/3, 2/3])
    for lbl, m in [("low VX", vx <= q1), ("mid VX", (vx > q1) & (vx <= q2)), ("high VX", vx > q2)]:
        print(f"    {lbl:8s} (VX {vx[m & ok].mean():4.1f}): mean premium {prem[m & ok].mean():+.2f}")

    # tail: worst single days for a short-vol position (illustrative, not a strategy P&L)
    dvx = np.diff(vx, prepend=vx[0]); pnl = -dvx
    print("\n[tail] worst days for a short-vol position (VX jump = loss):")
    for i in sorted(np.argsort(pnl)[:6]):
        print(f"    {dates[i]}: VX {vx[i-1]:.1f}->{vx[i]:.1f}   short P&L {pnl[i]:+.1f} vol pts")

    # forecast-calm regime filter: does it sidestep the spikes? (peak drawdown of the naive short)
    sig = pd.Series(r).pow(2).ewm(halflife=20).mean().pow(0.5).to_numpy()
    sigL = np.concatenate([[sig[0]], sig[:-1]])
    thr = pd.Series(sigL).expanding(min_periods=60).quantile(0.70).to_numpy()
    calmL = np.concatenate([[0], (sigL <= thr).astype(float)[:-1]])

    def maxdd(p):
        cum = np.nancumsum(p); return (cum - np.maximum.accumulate(cum)).min()
    print("\n[regime filter] forecast-calm sidesteps high-vol days:")
    print(f"  always short : peak drawdown {maxdd(pnl):.0f} vol pts")
    print(f"  calm-filtered: peak drawdown {maxdd(pnl * calmL):.0f} vol pts  "
          f"(in market {calmL.mean():.0%} of days)")
    print("\n  NOTE: P&L here is a naive continuous-front proxy and understates the tradable carry;")
    print("  a real Sharpe needs the VX term structure (front+next / spot VIX) -- see docs/VOL_STRATEGIES.md")


if __name__ == "__main__":
    main()
