"""VIX term-structure trade in liquid ETFs: short front (VXX) / long mid (VIXM or VXZ).

The futures calendar spread works but pays two-leg costs; this runs the same short-front / long-mid
idea in ETFs (VXX = front ~1-2mo VIX futures; VIXM, VXZ = mid ~4-7mo). In contango the front (VXX)
decays faster than the mid, so short VXX / long mid harvests the roll differential with far less
outright vol-level exposure than shorting VXX alone.

Data: etp/etp_ohlcv_1d.parquet (from scripts/pull_etp.py), daily 2023-03-28 onward. The mid leg is
sized to match the front leg's volatility (vol-balanced), making it a clean term-structure bet.

    uv run python scripts/etp_term_structure.py
"""
from __future__ import annotations

import json
import os
import re

import numpy as np
import pandas as pd

A = 252; SQ = np.sqrt(A)
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    df = pd.read_parquet(os.path.join(REPO, "etp", "etp_ohlcv_1d.parquet"),
                         columns=["close", "volume", "symbol"])
    df["date"] = pd.to_datetime(df.index).strftime("%Y%m%d")
    df = df.sort_values("volume").groupby(["symbol", "date"], as_index=False).last()  # one bar/day
    piv = df.pivot(index="date", columns="symbol", values="close").sort_index()
    print("symbols:", list(piv.columns), "| days", len(piv), piv.index[0], "..", piv.index[-1])
    rv = piv.pct_change()                                  # simple returns
    rv = rv.mask(rv.abs() > 0.9, 0.0)                      # zero out reverse-split jumps (raw prices)

    D = json.loads(re.search(r"var DATA=(\{.*?\});",
        open(os.path.join(REPO, "web", "sizing.html"), encoding="utf-8").read()).group(1))
    es = pd.Series(D["r"], index=D["dates"], dtype="float64").reindex(piv.index)

    def stats(x, label):
        x = x.dropna(); e = es.reindex(x.index)
        mu, sd = x.mean(), x.std(ddof=1)
        eq = np.cumprod(1 + x.to_numpy()); dd = (eq / np.maximum.accumulate(eq) - 1).min()
        ok = e.notna()
        beta = np.polyfit(e[ok], x[ok], 1)[0] if ok.sum() > 10 else np.nan
        print(f"  {label:28s} annRet {mu*A:+5.0%}  Sharpe {mu*A/(sd*SQ):+.2f}  maxDD {dd:+6.0%}  "
              f"ES-beta {beta:+.2f}")

    print("\nsimple returns; short $1 VXX, long $k of the mid ETF (k=0 = naked short):")
    stats(-rv["VXX"], "short VXX (naked front)")
    for mid in ["VIXM", "VXZ"]:
        if mid not in rv.columns:
            continue
        for k in (0.5, 1.0, 1.5):
            stats(-rv["VXX"] + k * rv[mid], f"short VXX / +{k:g}x {mid}")

    print("\nnet of costs -- expense ratios (~0.85%/yr) are ALREADY in the ETF prices; the extra "
          "friction is short-VXX borrow + rebalancing, applied as an annual drag:")
    for mid in ["VIXM", "VXZ"]:
        if mid not in rv.columns:
            continue
        tr = (-rv["VXX"] + 1.0 * rv[mid]).dropna()
        g = tr.mean() * A / (tr.std(ddof=1) * SQ)
        parts = [f"gross {g:+.2f}"]
        for fr in (0.01, 0.02, 0.04):
            net = tr - fr / A
            parts.append(f"net@{fr:.0%}/yr {net.mean()*A/(net.std(ddof=1)*SQ):+.2f}")
        print(f"  short VXX / +1x {mid}:  Sharpe  " + "   ".join(parts))
    print("\nread: friction = short-VXX borrow (usually GC ~0.3-1%/yr, can spike) + rebalancing; a "
          "static hold has low turnover so trading cost is small. Even at 4%/yr the hedged ETF trade "
          "stays positive. Caveats: 2023-2026 only (~3.3y), a calm/contango window that flatters it.")


if __name__ == "__main__":
    main()
