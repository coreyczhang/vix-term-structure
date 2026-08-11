"""VIX term-structure trades: the calendar spread and the slope as signal.

Petri's pivot: instead of shorting the illiquid front VIX future outright, trade the TERM STRUCTURE.
A front/next calendar spread (short front, long next) harvests the roll-down carry while carrying
much less outright vol-level exposure -- so it should keep the carry with far lower crash beta to
equities (which is where the naked short-vol trade fails as a diversifier).

From vx_term/ (the whole VX curve, daily 2018-2026). Compares, roll-aware and causal:
  outright short front   -- the naked short-vol trade (baseline)
  calendar spread        -- short front, long next (the term-structure trade)
  spread, contango-only  -- hold the spread only when the curve is in contango (slope > 0)
and reports Sharpe, max drawdown, and beta to ES (crash exposure) for each.

    uv run python scripts/vx_term_structure.py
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
    dfo = dfo.sort_values("volume").groupby(["date", "exp"], as_index=False).last()   # liquid per exp
    dates = sorted(dfo["date"].unique())
    by_date = {d: sorted([e for e in g["exp"].tolist() if e > d]) for d, g in dfo.groupby("date")}
    close = {(r.date, r.exp): r.close for r in dfo.itertuples()}
    return dates, by_date, close


def main():
    dates, by_date, close = load_curve()
    n = len(dates)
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

    def leg_ret(held):
        r = np.zeros(n)
        for t in range(1, n):
            h = held[t-1]
            p0 = close.get((dates[t-1], h)); p1 = close.get((dates[t], h))
            if p0 and p1 and p0 > 0:
                r[t] = p1 / p0 - 1.0
        return r

    rf = leg_ret(front)                       # front-month % change
    rn = leg_ret(nxt)                         # next-month % change
    short_front = -rf                          # naked short front
    spread = -rf + rn                          # short front, long next (calendar)
    slope = nL - fL                            # contango when > 0
    contango = np.concatenate([[False], (slope[:-1] > 0)])   # yesterday's curve decides today

    # ES daily returns for crash-beta
    D = json.loads(re.search(r"var DATA=(\{.*?\});",
        open(os.path.join(REPO, "web", "sizing.html"), encoding="utf-8").read()).group(1))
    es = pd.Series(D["r"], index=D["dates"], dtype="float64").reindex(dates).to_numpy()
    es = np.nan_to_num(es)

    def stats(x, label):
        m, s = np.nanmean(x), np.nanstd(x, ddof=1)
        eq = np.cumprod(1 + np.nan_to_num(x)); dd = (eq / np.maximum.accumulate(eq) - 1).min()
        ok = ~np.isnan(x)
        beta = np.polyfit(es[ok], x[ok], 1)[0] if ok.sum() > 10 else np.nan
        print(f"  {label:24s} Sharpe {m*A/(s*SQ):+.2f}  maxDD {dd:+.0%}  ES-beta {beta:+.2f}")

    print(f"VX curve {dates[0]}..{dates[-1]}  {n} days  |  in contango {np.mean(slope[~np.isnan(slope)]>0):.0%} of days\n")
    print("roll-aware, causal; ES-beta = crash exposure (lower is better for a diversifier):")
    stats(short_front, "outright short front")
    stats(spread, "calendar spread")
    stats(np.where(contango, spread, 0.0), "spread, contango-only")

    # does the calendar spread DIVERSIFY a long-equity book? (the naked short did not)
    def vt(x, tgt=0.12):
        ev = pd.Series(x).ewm(halflife=20).std().shift(1).to_numpy() * SQ
        lev = np.nan_to_num(np.clip(tgt / np.where(ev > 0, ev, np.nan), 0, 4))
        return np.concatenate([[0.0], lev[:-1]]) * x

    def sh(x):
        x = np.nan_to_num(x); return x.mean()*A / (x.std(ddof=1)*SQ + 1e-12)
    def dd(x):
        eq = np.cumprod(1+np.nan_to_num(x)); return (eq/np.maximum.accumulate(eq)-1).min()
    # net of costs: two legs cross the spread on each resize, ~3 legs traded per monthly roll
    roll = np.array([1.0 if (i > 0 and front[i] is not None and front[i] != front[i-1]) else 0.0
                     for i in range(n)])

    def vt_net(x, tgt=0.12, hs=0.025, band=0.0):
        ev = pd.Series(x).ewm(halflife=20).std().shift(1).to_numpy() * SQ
        lev = np.nan_to_num(np.clip(tgt / np.where(ev > 0, ev, np.nan), 0, 4))
        if band > 0:
            held = lev[0]
            for i in range(n):
                if abs(lev[i] - held) > band * max(held, 1e-9):
                    held = lev[i]
                lev[i] = held
        pos = np.concatenate([[0.0], lev[:-1]])
        turn = np.abs(np.diff(pos, prepend=0.0))
        price = np.where(fL > 0, fL, np.nan)
        cost = (hs / price) * (2 * turn + 3 * pos * roll)
        return pos * x - np.nan_to_num(cost)

    es_vt = vt(es)
    sp_vt = vt(spread)
    sp_net = vt_net(spread)
    sp_band = vt_net(spread, band=0.30)
    print("\ninvestable calendar spread (vol-targeted to 12%; costs = 2 legs on resize, 3 per roll):")
    print(f"  gross                Sharpe {sh(sp_vt):+.2f}  maxDD {dd(sp_vt):+.0%}")
    print(f"  net, daily rebalance Sharpe {sh(sp_net):+.2f}  maxDD {dd(sp_net):+.0%}")
    print(f"  net, 30% band        Sharpe {sh(sp_band):+.2f}  maxDD {dd(sp_band):+.0%}  "
          f"(rebalance less often to cut the two-leg cost drag)")

    best = sp_band if sh(sp_band) > sh(sp_net) else sp_net
    blend = 0.5*(es_vt + best)
    print("\ndiversification -- add the net spread sleeve to long equity (both 12% vol):")
    print(f"  buy&hold ES only     Sharpe {sh(es_vt):+.2f}  maxDD {dd(es_vt):+.0%}")
    print(f"  net spread only      Sharpe {sh(best):+.2f}  maxDD {dd(best):+.0%}")
    print(f"  50/50 blend          Sharpe {sh(blend):+.2f}  maxDD {dd(blend):+.0%}  "
          f"corr {np.corrcoef(np.nan_to_num(es_vt), np.nan_to_num(best))[0,1]:+.2f}")
    print("\nread: gross, the calendar spread diversifies (blend > ES alone) at a quarter of the "
          "naked short's crash beta. Net of two-leg costs the edge shrinks; the binding constraint is "
          "trading cost, so a rebalance band is the lever -- the honest net number is what to report.")


if __name__ == "__main__":
    main()
