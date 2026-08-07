"""Tradable short-vol (VRP) carry backtest on the VX term structure, roll-aware.

Fixes the proxy in vrp_measure.py: instead of differencing a continuous front-month (which resets
at each roll and misses the roll-down carry), we track a REAL held contract and roll it a few days
before expiry. Holding a front future into contango means its price drifts down toward spot as it
expires -- shorting it earns that roll-down. That is the harvestable premium.

Data: vx_term/ (from scripts/pull_vix_term.py) -- daily OHLCV for the whole VX curve + a definition
schema with each contract's expiration. ES daily returns (web/sizing.html) drive the regime filter.

Convention: return of a fully-collateralized short of one front contract = minus the daily % change
of the held contract. Sharpe is invariant to notional; drawdown is in % of collateral.

    uv run python scripts/vrp_carry.py
"""
from __future__ import annotations

import json
import os
import re

import numpy as np
import pandas as pd

A = 252
SQ = np.sqrt(A)
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VXDIR = os.path.join(REPO, "vx_term")
ROLL_DAYS = 3                       # roll this many days before expiry
MONTHLY = re.compile(r"^VX/[FGHJKMNQUVXZ][0-9]$")   # standard monthly outrights, not weeklies/spreads


def load_curve():
    dfd = pd.read_parquet(os.path.join(VXDIR, "vx_definition.parquet"),
                          columns=["instrument_id", "raw_symbol", "expiration"])
    dfd = dfd[dfd["raw_symbol"].astype(str).str.match(MONTHLY)]
    exp = (dfd.dropna(subset=["expiration"]).groupby("instrument_id")["expiration"].first())
    exp = pd.to_datetime(exp).dt.strftime("%Y%m%d").to_dict()          # instrument_id -> YYYYMMDD

    dfo = pd.read_parquet(os.path.join(VXDIR, "vx_ohlcv_1d.parquet"),
                          columns=["instrument_id", "close", "symbol"])
    dfo = dfo[dfo["symbol"].astype(str).str.match(MONTHLY)].copy()
    dfo["date"] = pd.to_datetime(dfo.index).strftime("%Y%m%d")
    dfo = dfo[dfo["instrument_id"].isin(exp)]
    dfo["exp"] = dfo["instrument_id"].map(exp)
    return dfo, exp


def main():
    dfo, exp = load_curve()
    dates = sorted(dfo["date"].unique())
    # per (date): list of (expiration, instrument_id, close) for contracts not yet expired
    by_date = {d: g[["exp", "instrument_id", "close"]].values.tolist()
               for d, g in dfo.groupby("date")}
    close = {(r.date, r.instrument_id): r.close for r in dfo.itertuples()}

    # choose held contract at each date: nearest monthly with dte > ROLL_DAYS
    sel = {}
    for d in dates:
        rows = sorted([r for r in by_date[d] if r[0] > d], key=lambda x: x[0])   # exp > today
        pick = None
        for e, iid, c in rows:
            dte = (pd.Timestamp(e) - pd.Timestamp(d)).days
            if dte > ROLL_DAYS:
                pick = iid; break
        if pick is None and rows:
            pick = rows[0][1]
        sel[d] = pick

    # front & next levels (for term-structure/contango filter and a sanity check)
    front, nextm = {}, {}
    for d in dates:
        rows = sorted([r for r in by_date[d] if r[0] > d], key=lambda x: x[0])
        if rows:
            front[d] = rows[0][2]
            if len(rows) > 1:
                nextm[d] = rows[1][2]

    # short-front carry return: minus % change of the contract we held during day t (chosen at t-1)
    ret = np.full(len(dates), np.nan)
    for t in range(1, len(dates)):
        held = sel[dates[t-1]]
        p0 = close.get((dates[t-1], held)); p1 = close.get((dates[t], held))
        if p0 and p1 and p0 > 0:
            ret[t] = -(p1 / p0 - 1.0)

    fr = np.array([front.get(d, np.nan) for d in dates])
    nx = np.array([nextm.get(d, np.nan) for d in dates])
    contango = (fr < nx)                                   # positive roll when front below next
    print(f"curve days {dates[0]}..{dates[-1]}  mean front {np.nanmean(fr):.1f}  "
          f"contango {np.nanmean(contango[~np.isnan(nx)]):.0%} of days")

    # ES-based forecast-calm regime filter (causal)
    D = json.loads(re.search(r"var DATA=(\{.*?\});",
        open(os.path.join(REPO, "web", "sizing.html"), encoding="utf-8").read()).group(1))
    es = pd.Series(D["r"], index=D["dates"], dtype="float64").reindex(dates)
    sig = es.pow(2).ewm(halflife=20).mean().pow(0.5)
    sigL = sig.shift(1)
    calm = (sigL <= sigL.expanding(min_periods=60).quantile(0.70)).to_numpy()

    def stats(r):
        r = np.where(np.isnan(r), 0.0, r)
        mu, sd = r.mean(), r.std(ddof=1)
        eq = np.cumprod(1 + r); dd = (eq / np.maximum.accumulate(eq) - 1).min()
        return mu * A, sd * SQ, (mu * A) / (sd * SQ) if sd > 0 else 0, dd, eq[-1]

    contangoL = np.concatenate([[False], contango[:-1]])
    calmL = np.concatenate([[False], calm[:-1]])
    books = {
        "always short":       ret,
        "contango-only":      np.where(contangoL, ret, 0.0),
        "forecast-calm only": np.where(calmL, ret, 0.0),
        "contango + calm":    np.where(contangoL & calmL, ret, 0.0),
    }
    print(f"\n{'book':<20}{'annRet':>8}{'vol':>7}{'Sharpe':>8}{'maxDD':>8}{'x$1':>7}  in-mkt")
    for name, rr in books.items():
        a, v, sh, dd, fin = stats(rr)
        inmkt = np.mean((rr != 0)[~np.isnan(ret)])
        print(f"{name:<20}{a:>+7.1%}{v:>7.1%}{sh:>+8.2f}{dd:>+8.0%}{fin:>7.2f}  {inmkt:>4.0%}")

    order = np.argsort(np.where(np.isnan(ret), 0, ret))[:6]
    print("\nworst days for the always-short carry:")
    for i in sorted(order):
        print(f"  {dates[i]}: {ret[i]:+.1%}")


if __name__ == "__main__":
    main()
