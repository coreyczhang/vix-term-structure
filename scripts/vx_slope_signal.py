"""The VIX term-structure slope as a signal: time the carry, and flag stress.

The slope (how steeply the curve is in contango) should say when the roll pays. Two tests on the VX
curve (vx_term/):

  1. Time the calendar spread by the slope -- harvest more when contango is steep, step aside when
     it flattens or inverts. Compare always-on vs slope-scaled vs slope-gated.
  2. The slope as a stress signal -- does backwardation (front > next) precede the front spiking,
     which is exactly what hurts a short-vol position?

    uv run python scripts/vx_slope_signal.py
"""
from __future__ import annotations

import json
import os
import re

import numpy as np
import pandas as pd

A = 252; SQ = np.sqrt(A); ROLL = 3
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VXDIR = os.path.join(REPO, "vx_term")
MONTHLY = re.compile(r"^VX/[FGHJKMNQUVXZ][0-9]$")


def main():
    dfd = pd.read_parquet(os.path.join(VXDIR, "vx_definition.parquet"),
                          columns=["instrument_id", "raw_symbol", "expiration"])
    dfd = dfd[dfd["raw_symbol"].astype(str).str.match(MONTHLY)]
    expd = pd.to_datetime(dfd.dropna(subset=["expiration"]).groupby("instrument_id")["expiration"]
                          .first()).dt.strftime("%Y%m%d").to_dict()
    dfo = pd.read_parquet(os.path.join(VXDIR, "vx_ohlcv_1d.parquet"),
                          columns=["instrument_id", "close", "volume", "symbol"])
    dfo = dfo[dfo["symbol"].astype(str).str.match(MONTHLY)].copy()
    dfo["date"] = pd.to_datetime(dfo.index).strftime("%Y%m%d")
    dfo = dfo[dfo["instrument_id"].isin(expd)]; dfo["exp"] = dfo["instrument_id"].map(expd)
    dfo = dfo.sort_values("volume").groupby(["date", "exp"], as_index=False).last()
    dates = sorted(dfo["date"].unique()); n = len(dates)
    by_date = {d: sorted([e for e in g["exp"].tolist() if e > d]) for d, g in dfo.groupby("date")}
    close = {(r.date, r.exp): r.close for r in dfo.itertuples()}

    front = np.empty(n, dtype=object); nxt = np.empty(n, dtype=object)
    fL = np.full(n, np.nan); nL = np.full(n, np.nan)
    for i, d in enumerate(dates):
        exps = by_date[d]
        if not exps:
            continue
        dte = [(pd.Timestamp(e) - pd.Timestamp(d)).days for e in exps]
        fi = next((j for j in range(len(exps)) if dte[j] > ROLL), 0)
        front[i] = exps[fi]; fL[i] = close[(d, exps[fi])]
        if fi + 1 < len(exps):
            nxt[i] = exps[fi + 1]; nL[i] = close[(d, exps[fi + 1])]

    def leg(held):
        r = np.zeros(n)
        for t in range(1, n):
            p0 = close.get((dates[t-1], held[t-1])); p1 = close.get((dates[t], held[t-1]))
            if p0 and p1 and p0 > 0:
                r[t] = p1 / p0 - 1.0
        return r
    spread = -leg(front) + leg(nxt)
    slope = (nL - fL) / np.where(fL > 0, fL, np.nan)                 # % contango, front->next
    slopeL = pd.Series(slope).shift(1).rolling(3, min_periods=1).mean().to_numpy()  # causal, smoothed

    es = pd.Series(json.loads(re.search(r"var DATA=(\{.*?\});",
        open(os.path.join(REPO, "web", "sizing.html"), encoding="utf-8").read()).group(1))["r"],
        index=None)
    Dd = json.loads(re.search(r"var DATA=(\{.*?\});",
        open(os.path.join(REPO, "web", "sizing.html"), encoding="utf-8").read()).group(1))
    es = pd.Series(Dd["r"], index=Dd["dates"]).reindex(dates).to_numpy()

    def stats(x, label):
        m, s = np.nanmean(x), np.nanstd(x, ddof=1)
        eq = np.cumprod(1 + np.nan_to_num(x)); dd = (eq / np.maximum.accumulate(eq) - 1).min()
        inmkt = np.mean(np.nan_to_num(x) != 0)
        print(f"  {label:22s} Sharpe {m*A/(s*SQ):+.2f}  maxDD {dd:+.0%}  in-market {inmkt:.0%}")

    med = pd.Series(slopeL).expanding(min_periods=60).median().to_numpy()
    scaled = np.nan_to_num(np.clip(slopeL / np.where(med > 0, med, np.nan), 0, 3)) * spread
    gated = np.where(np.nan_to_num(slopeL) > 0, spread, 0.0)
    print(f"\n[1] timing the calendar spread by the slope ({np.mean(slope[~np.isnan(slope)]>0):.0%} "
          "of days in contango):")
    stats(spread, "always on")
    stats(scaled, "slope-scaled")
    stats(gated, "contango-gated")

    # [2] slope as a stress signal: forward 5-day front return by regime
    ff = np.full(n, np.nan)
    for t in range(n - 5):
        if fL[t] > 0 and fL[t+5] > 0:
            ff[t] = fL[t+5] / fL[t] - 1
    con = slopeL > 0; bak = slopeL < 0; ok = ~np.isnan(ff)
    print("\n[2] slope as a stress signal -- next-5-day front VIX-future return by regime:")
    print(f"  contango (front<next):    mean {np.nanmean(ff[con & ok])*100:+.1f}%  "
          f"({np.sum(con & ok)} days)")
    print(f"  backwardation (front>next): mean {np.nanmean(ff[bak & ok])*100:+.1f}%  "
          f"({np.sum(bak & ok)} days)")
    print("\nread: if backwardation precedes the front rising (positive fwd return), the slope warns "
          "of the exact move that hurts a short -- a reason to step aside, on top of timing the carry.")


if __name__ == "__main__":
    main()
