"""Execution-price robustness for the front/next calendar spread.

The main backtest trades at the daily CLOSE, which you only know at the close. This re-runs the same
spread executing at the NEXT DAY'S OPEN instead (fully tradeable: the signal is known at the prior
close, the order fills at the open), and adds a roll-day slippage, to check the headline result does
not lean on the close assumption. If Sharpe and drawdown survive, the close price was not doing the
work.

    uv run python scripts/exec_robustness.py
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
ROLL = 3
A = 252
SQ = np.sqrt(A)


def load_curve():
    dfd = pd.read_parquet(os.path.join(VXDIR, "vx_definition.parquet"),
                          columns=["instrument_id", "raw_symbol", "expiration"])
    dfd = dfd[dfd["raw_symbol"].astype(str).str.match(MONTHLY)]
    expd = pd.to_datetime(dfd.dropna(subset=["expiration"]).groupby("instrument_id")["expiration"]
                          .first()).dt.strftime("%Y%m%d").to_dict()
    dfo = pd.read_parquet(os.path.join(VXDIR, "vx_ohlcv_1d.parquet"),
                          columns=["instrument_id", "open", "close", "volume", "symbol"])
    dfo = dfo[dfo["symbol"].astype(str).str.match(MONTHLY)].copy()
    dfo["date"] = pd.to_datetime(dfo.index).strftime("%Y%m%d")
    dfo = dfo[dfo["instrument_id"].isin(expd)]
    dfo["exp"] = dfo["instrument_id"].map(expd)
    dfo = dfo.sort_values("volume").groupby(["date", "exp"], as_index=False).last()
    dates = sorted(dfo["date"].unique())
    by_date = {d: sorted([e for e in g["exp"].tolist() if e > d]) for d, g in dfo.groupby("date")}
    close = {(r.date, r.exp): r.close for r in dfo.itertuples()}
    opn = {(r.date, r.exp): r.open for r in dfo.itertuples()}
    return dates, by_date, close, opn


def stats(x, es):
    x = np.nan_to_num(np.asarray(x, float))
    m, s = x.mean(), x.std(ddof=1)
    eq = np.cumprod(1 + x)
    dd = (eq / np.maximum.accumulate(eq) - 1).min()
    ok = es == es
    beta = np.polyfit(es[ok], x[ok], 1)[0]
    return m * A, m * A / (s * SQ), dd, beta


def main():
    dates, by_date, close, opn = load_curve()
    n = len(dates)
    front = [None] * n
    nxt = [None] * n
    for i, d in enumerate(dates):
        exps = by_date[d]
        if not exps:
            continue
        dte = [(pd.Timestamp(e) - pd.Timestamp(d)).days for e in exps]
        fi = next((j for j in range(len(exps)) if dte[j] > ROLL), 0)
        front[i] = exps[fi]
        if fi + 1 < len(exps):
            nxt[i] = exps[fi + 1]

    def leg_cc(held):
        r = np.zeros(n)
        for t in range(1, n):
            h = held[t - 1]
            p0, p1 = close.get((dates[t - 1], h)), close.get((dates[t], h))
            if p0 and p1 and p0 > 0:
                r[t] = p1 / p0 - 1.0
        return r

    def leg_oo(held):                       # decide at close t-1, fill at open t, mark to open t+1
        r = np.zeros(n)
        for t in range(1, n - 1):
            h = held[t - 1]
            p0, p1 = opn.get((dates[t], h)), opn.get((dates[t + 1], h))
            if p0 and p1 and p0 > 0:
                r[t] = p1 / p0 - 1.0
        return r

    es = np.nan_to_num(pd.Series(json.loads(re.search(r"var DATA=(\{.*?\});",
        open(os.path.join(REPO, "web", "sizing.html"), encoding="utf-8").read()).group(1))["r"],
        index=json.loads(re.search(r"var DATA=(\{.*?\});",
        open(os.path.join(REPO, "web", "sizing.html"), encoding="utf-8").read()).group(1))["dates"])
        .reindex(dates).to_numpy())

    spread_cc = -leg_cc(front) + leg_cc(nxt)
    spread_oo = -leg_oo(front) + leg_oo(nxt)

    # roll-day slippage: the spread holds a fixed 1 short / 1 long, so the only turnover is the monthly
    # roll, when both legs trade. charge `tick` VIX points per leg (2 legs) on roll days.
    roll = np.array([1.0 if (i > 0 and front[i] is not None and front[i] != front[i - 1]) else 0.0
                     for i in range(n)])
    fL = np.array([close.get((dates[i], front[i]), np.nan) for i in range(n)])
    spread_oo_slip = {}
    for tick in (0.05, 0.10):               # 1 and 2 VIX ticks per leg per roll
        cost = (2 * tick / np.where(fL > 0, fL, np.nan)) * roll
        spread_oo_slip[tick] = spread_oo - np.nan_to_num(cost)

    print(f"front/next calendar spread, {dates[0]}..{dates[-1]}  {n} days\n")
    print(f"  {'execution':32s} {'annRet':>7s} {'Sharpe':>7s} {'maxDD':>7s} {'ES-beta':>8s}")
    def row(label, x):
        ar, sh, dd, b = stats(x, es)
        print(f"  {label:32s} {ar:+6.0%} {sh:+7.2f} {dd:+6.0%} {b:+8.2f}")
    row("close-to-close (baseline)", spread_cc)
    row("next open (tradeable)", spread_oo)
    for tick in (0.05, 0.10):
        row(f"next open + {tick:.2f}pt/leg roll slip", spread_oo_slip[tick])
    print("\nread: if next-open Sharpe and drawdown track the close baseline, the close assumption was "
          "not doing the work. Roll slippage is charged only on roll days (fixed 1:1 spread has no other "
          "turnover). ES-beta on the open series is approximate (ES here is close-to-close).")


if __name__ == "__main__":
    main()
