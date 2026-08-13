"""Do VX calendar spreads trade, and does a cheaper (native-spread) roll cost rescue the decay?

Step 1 (free, on disk): the exchange lists native VX calendar-spread instruments. This lists the
adjacent-month 1:1 spreads (the exact thing we roll), their traded volume vs the outright months, and
their tick size. If they trade, the two-leg roll cost in the backtest is pessimistic: you roll the
native spread in one ticket at a tighter price.

Step 3 (partial): re-run the spread's year-by-year Sharpe under a one-ticket roll cost instead of the
two-leg cost, to see whether the 2024-2026 decay is real or partly a cost artifact. (The exact spread
bid-ask still needs a small mbp-1/bbo pull on roll days; this brackets it.)

    uv run python scripts/vx_spread_liquidity.py
"""
from __future__ import annotations

import json
import os
import re

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VXDIR = os.path.join(REPO, "vx_term")
MON = "FGHJKMNQUVXZ"
CAL = re.compile(r"^VX/([FGHJKMNQUVXZ])(\d):1:([SB]) - VX/([FGHJKMNQUVXZ])(\d):1:([SB])$")
MONTHLY = re.compile(r"^VX/[FGHJKMNQUVXZ][0-9]$")
ROLL = 3
A = 252
SQ = np.sqrt(A)


def adjacent(sym):
    m = CAL.match(sym)
    if not m:
        return False
    c1, y1, _, c2, y2, _ = m.groups()
    i1, i2, y1, y2 = MON.index(c1), MON.index(c2), int(y1), int(y2)
    return (y2 == y1 and i2 == i1 + 1) or (y2 == (y1 + 1) % 10 and i1 == 11 and i2 == 0)


def liquidity():
    d = pd.read_parquet(os.path.join(VXDIR, "vx_definition.parquet"),
                        columns=["instrument_id", "raw_symbol", "min_price_increment"]).drop_duplicates("instrument_id")
    rs = d["raw_symbol"].astype(str)
    d["is_mono"] = rs.str.match(MONTHLY)
    d["is_adj"] = rs.apply(adjacent)
    o = pd.read_parquet(os.path.join(VXDIR, "vx_ohlcv_1d.parquet"), columns=["instrument_id", "volume"])
    d["vol"] = d["instrument_id"].map(o.groupby("instrument_id")["volume"].sum()).fillna(0)
    ov, sv = d.loc[d.is_mono, "vol"].sum(), d.loc[d.is_adj, "vol"].sum()
    print("STEP 1  do adjacent-month VX calendar spreads trade?")
    print(f"  adjacent-spread instruments: {int(d.is_adj.sum())}, of which traded: {int((d.is_adj&(d.vol>0)).sum())}")
    print(f"  volume: outrights {int(ov):,} | adjacent spreads {int(sv):,} | ratio {sv/max(1,ov):.0%}")
    tick_o = d.loc[d.is_mono, "min_price_increment"].dropna().mode()
    tick_s = d.loc[d.is_adj, "min_price_increment"].dropna().mode()
    print(f"  min tick: outright {tick_o.iloc[0] if len(tick_o) else 'n/a'} | "
          f"spread {tick_s.iloc[0] if len(tick_s) else 'n/a'}")


def load_curve():
    dfd = pd.read_parquet(os.path.join(VXDIR, "vx_definition.parquet"),
                          columns=["instrument_id", "raw_symbol", "expiration"])
    dfd = dfd[dfd["raw_symbol"].astype(str).str.match(MONTHLY)]
    expd = pd.to_datetime(dfd.dropna(subset=["expiration"]).groupby("instrument_id")["expiration"]
                          .first()).dt.strftime("%Y%m%d").to_dict()
    dfo = pd.read_parquet(os.path.join(VXDIR, "vx_ohlcv_1d.parquet"),
                          columns=["instrument_id", "close", "volume", "symbol"])
    dfo = dfo[dfo["symbol"].astype(str).str.match(MONTHLY)].copy()
    dfo["date"] = pd.to_datetime(dfo.index).strftime("%Y%m%d")
    dfo = dfo[dfo["instrument_id"].isin(expd)]
    dfo["exp"] = dfo["instrument_id"].map(expd)
    dfo = dfo.sort_values("volume").groupby(["date", "exp"], as_index=False).last()
    dates = sorted(dfo["date"].unique())
    by_date = {d: sorted([e for e in g["exp"].tolist() if e > d]) for d, g in dfo.groupby("date")}
    close = {(r.date, r.exp): r.close for r in dfo.itertuples()}
    return dates, by_date, close


def decay_by_cost():
    dates, by_date, close = load_curve()
    n = len(dates)
    front = [None] * n; nxt = [None] * n; fL = np.full(n, np.nan)
    for i, d in enumerate(dates):
        exps = by_date[d]
        if not exps:
            continue
        dte = [(pd.Timestamp(e) - pd.Timestamp(d)).days for e in exps]
        fi = next((j for j in range(len(exps)) if dte[j] > ROLL), 0)
        front[i] = exps[fi]; fL[i] = close[(d, exps[fi])]
        if fi + 1 < len(exps):
            nxt[i] = exps[fi + 1]

    def leg(held):
        r = np.zeros(n)
        for t in range(1, n):
            h = held[t - 1]
            p0, p1 = close.get((dates[t - 1], h)), close.get((dates[t], h))
            if p0 and p1 and p0 > 0:
                r[t] = p1 / p0 - 1.0
        return r
    spread = -leg(front) + leg(nxt)
    roll = np.array([1.0 if (i > 0 and front[i] and front[i] != front[i - 1]) else 0.0 for i in range(n)])
    idx = pd.to_datetime(dates)
    print("\nSTEP 3  spread Sharpe by year, roll cost as ONE spread crossing of C vol points")
    print("  (C=0.10 ~ old two-leg cost, C=0.05 ~ one spread tick, C=0 gross)")
    hdr = "  year " + "".join(f"{('C='+format(c,'.2f')):>9s}" for c in (0.0, 0.05, 0.10))
    print(hdr)
    series = {c: spread - np.nan_to_num((c / np.where(fL > 0, fL, np.nan)) * roll) for c in (0.0, 0.05, 0.10)}
    s0 = pd.Series(series[0.0], index=idx)
    for yr in sorted(set(s0.index.year)):
        row = f"  {yr} "
        ok = None
        for c in (0.0, 0.05, 0.10):
            g = pd.Series(series[c], index=idx)
            g = g[g.index.year == yr]
            if len(g) < 60:
                ok = False; break
            sh = g.mean() * A / (g.std(ddof=1) * SQ)
            row += f"{sh:>+9.2f}"
        if ok is not False:
            print(row)
    print("  full " + "".join(f"{(pd.Series(series[c],index=idx).mean()*A/(pd.Series(series[c],index=idx).std(ddof=1)*SQ)):>+9.2f}" for c in (0.0, 0.05, 0.10)))


def main():
    liquidity()
    decay_by_cost()


if __name__ == "__main__":
    main()
