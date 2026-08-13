"""New angles on the term-structure carry, keeping the calendar spread as the core.

The front/next spread decayed after 2023. Two questions this asks:
  1. Is the decay avoidable by regime? Harvest the carry only when the curve is steeply in contango,
     or when the variance premium is wide, or when vol is not trending up. If a conditioned carry keeps
     the 2019-2023 edge AND survives 2024-2026, that is a new, low-turnover edge.
  2. Do the weekly VX futures (filtered out so far) trade, and is there carry there?

All gates are causal (regime measured through the prior close, vs a trailing median). First pass, gross.

    uv run python scripts/carry_regime.py
"""
from __future__ import annotations

import json
import os
import re

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VXDIR = os.path.join(REPO, "vx_term")
MONTHLY = re.compile(r"^VX/[FGHJKMNQUVXZ][0-9]$")
WEEKLY = re.compile(r"^VX\d\d/[FGHJKMNQUVXZ][0-9]$")
ROLL = 3
A = 252
SQ = np.sqrt(A)


def load(sym_re):
    dfd = pd.read_parquet(os.path.join(VXDIR, "vx_definition.parquet"),
                          columns=["instrument_id", "raw_symbol", "expiration"])
    dfd = dfd[dfd["raw_symbol"].astype(str).str.match(sym_re)]
    expd = pd.to_datetime(dfd.dropna(subset=["expiration"]).groupby("instrument_id")["expiration"]
                          .first()).dt.strftime("%Y%m%d").to_dict()
    dfo = pd.read_parquet(os.path.join(VXDIR, "vx_ohlcv_1d.parquet"),
                          columns=["instrument_id", "close", "volume", "symbol"])
    dfo = dfo[dfo["symbol"].astype(str).str.match(sym_re)].copy()
    dfo["date"] = pd.to_datetime(dfo.index).strftime("%Y%m%d")
    dfo = dfo[dfo["instrument_id"].isin(expd)]
    dfo["exp"] = dfo["instrument_id"].map(expd)
    dfo = dfo.sort_values("volume").groupby(["date", "exp"], as_index=False).last()
    dates = sorted(dfo["date"].unique())
    by_date = {d: sorted([e for e in g["exp"].tolist() if e > d]) for d, g in dfo.groupby("date")}
    close = {(r.date, r.exp): r.close for r in dfo.itertuples()}
    vol = dfo.groupby("date")["volume"].sum()
    return dates, by_date, close, vol


def front_next(dates, by_date, close):
    n = len(dates)
    front = [None] * n; nxt = [None] * n; fL = np.full(n, np.nan); nL = np.full(n, np.nan)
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
            h = held[t - 1]
            p0, p1 = close.get((dates[t - 1], h)), close.get((dates[t], h))
            if p0 and p1 and p0 > 0:
                r[t] = p1 / p0 - 1.0
        return r
    return -leg(front) + leg(nxt), fL, nL


def sh(x):
    x = np.nan_to_num(np.asarray(x, float))
    return x.mean() * A / (x.std(ddof=1) * SQ + 1e-12)


def main():
    dates, by_date, close, _ = load(MONTHLY)
    idx = pd.to_datetime(dates)
    spread, fL, nL = front_next(dates, by_date, close)
    spread = pd.Series(spread, index=idx)
    steep = pd.Series(nL - fL, index=idx)                       # contango steepness, points
    D = json.loads(re.search(r"var DATA=(\{.*?\});",
        open(os.path.join(REPO, "web", "sizing.html"), encoding="utf-8").read()).group(1))
    es = pd.Series(D["r"], index=pd.to_datetime(D["dates"], format="%Y%m%d"), dtype="float64")
    rv21 = (es.rolling(21).std() * SQ * 100).reindex(idx)
    vrp = pd.Series(fL, index=idx) - rv21                       # front VIX minus trailing realized
    mom = pd.Series(fL, index=idx).pct_change(20)               # front 20d momentum (up = vol rising)

    def gate(sig, hi=True):
        med = sig.rolling(252, min_periods=120).median()
        g = (sig > med) if hi else (sig < med)
        return g.shift(1).fillna(False)

    recent = idx.year >= 2024
    gates = {
        "always-on": pd.Series(True, index=idx),
        "steep contango": gate(steep, True),
        "wide premium (VRP)": gate(vrp, True),
        "vol not rising (mom<med)": gate(mom, False),
        "steep AND wide": gate(steep, True) & gate(vrp, True),
    }
    print("conditional front/next carry: Sharpe full vs 2024-2026, and time in market")
    print(f"  {'gate':26s} {'full':>6s} {'2024-26':>8s} {'in-mkt':>7s}")
    for name, g in gates.items():
        r = spread.where(g, 0.0)
        rr = r[recent]
        print(f"  {name:26s} {sh(r):>+6.2f} {sh(rr):>+8.2f} {g.mean():>6.0%}")

    print("\nweekly VX futures: are they tradable?")
    wd, wby, wcl, wvol = load(WEEKLY)
    if len(wd) < 100:
        print(f"  {len(wd)} weekly outright price-days on disk. Cboe delisted weekly VIX futures around "
              f"2020 (low volume), so there is no live weekly futures market to trade a weekly carry. "
              f"Weekly VIX *options* still exist, but that is the options-surface frontier, not futures.")
    else:
        wsp, _, _ = front_next(wd, wby, wcl)
        wsp = pd.Series(wsp, index=pd.to_datetime(wd))
        print(f"  weekly front/next spread gross Sharpe {sh(wsp):+.2f}  ({wd[0]}..{wd[-1]}, {len(wd)} days)")

    print("\nread: a gate is a new edge only if it keeps the full-sample Sharpe AND lifts 2024-2026 out "
          "of negative. If every gate stays negative recently, the decay is broad, not a regime you can "
          "sidestep. First pass, gross, monthly roll (low turnover, so cost is not the killer here).")


if __name__ == "__main__":
    main()
