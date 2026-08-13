"""Relative-value / arbitrage scan across the VIX term structure (first pass, daily data).

Two questions:
  1. Carry per unit risk by curve segment. The front/next spread is one of several. Is a deferred
     segment (2nd/3rd, 3rd/4th) a better risk-adjusted carry, or does it just have less of everything?
  2. Curvature (butterfly) mean-reversion. Does the curve's bend revert, and does fading the extreme
     pay? A curve-shape trade that is closer to market-neutral than the outright carry.

Nothing here is riskless arbitrage; it is relative value. The point is to see which structure has the
best risk-adjusted edge before spending two weeks on one.

    uv run python scripts/term_structure_rv.py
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
K = 4                                              # nearest contracts to track


def load_legs():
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
    n = len(dates)
    held = [[None] * K for _ in range(n)]
    lvl = np.full((n, K), np.nan)
    for i, d in enumerate(dates):
        exps = by_date[d]
        if not exps:
            continue
        dte = [(pd.Timestamp(e) - pd.Timestamp(d)).days for e in exps]
        fi = next((j for j in range(len(exps)) if dte[j] > ROLL), 0)
        for k in range(K):
            if fi + k < len(exps):
                held[i][k] = exps[fi + k]
                lvl[i, k] = close[(d, exps[fi + k])]
    # leg returns: hold the contract that was k-th nearest yesterday, close-to-close
    r = np.zeros((n, K))
    for k in range(K):
        for t in range(1, n):
            h = held[t - 1][k]
            p0, p1 = close.get((dates[t - 1], h)), close.get((dates[t], h))
            if p0 and p1 and p0 > 0:
                r[t, k] = p1 / p0 - 1.0
    return pd.to_datetime(dates), lvl, r


def stats(x, es):
    x = np.nan_to_num(x); m, s = x.mean(), x.std(ddof=1)
    eq = np.cumprod(1 + x); dd = (eq / np.maximum.accumulate(eq) - 1).min()
    ok = ~np.isnan(es)
    beta = np.polyfit(es[ok], x[ok], 1)[0]
    return m * A, m * A / (s * SQ), dd, beta


def main():
    idx, lvl, r = load_legs()
    D = json.loads(re.search(r"var DATA=(\{.*?\});",
        open(os.path.join(REPO, "web", "sizing.html"), encoding="utf-8").read()).group(1))
    es = pd.Series(D["r"], index=pd.to_datetime(D["dates"], format="%Y%m%d"), dtype="float64").reindex(idx).to_numpy()

    print("1) carry per risk by curve segment (short nearer / long farther, always-on, gross)")
    print(f"   {'segment':14s} {'annRet':>7s} {'Sharpe':>7s} {'maxDD':>7s} {'ES-beta':>8s}")
    for k in range(K - 1):
        sp = -r[:, k] + r[:, k + 1]
        ar, sh, dd, b = stats(sp, es)
        print(f"   {'m%d / m%d' % (k + 1, k + 2):14s} {ar:+6.0%} {sh:+7.2f} {dd:+6.0%} {b:+8.2f}")

    print("\n2) curvature (butterfly m1 - 2*m2 + m3) mean-reversion")
    fly = pd.Series(lvl[:, 0] - 2 * lvl[:, 1] + lvl[:, 2], index=idx).dropna()
    x0, x1 = fly.values[:-1], fly.values[1:]
    phi = np.polyfit(x0, x1, 1)[0]
    hl = -np.log(2) / np.log(phi) if 0 < phi < 1 else np.nan
    print(f"   AR(1) coefficient {phi:+.3f}  ->  half-life {hl:.1f} days" if phi == phi else "   n/a")
    # fade-the-extreme backtest on the butterfly (long m1, short 2 m2, long m3)
    z = (fly - fly.rolling(63).mean()) / fly.rolling(63).std()
    fly_ret = pd.Series(r[:, 0] - 2 * r[:, 1] + r[:, 2], index=idx)
    pos = -np.sign(z).shift(1)                       # fade: short the butterfly when it is rich
    bt = (pos * fly_ret).dropna()
    esb = pd.Series(es, index=idx).reindex(bt.index).to_numpy()
    ar, sh, dd, b = stats(bt.to_numpy(), esb)
    print(f"   fade-the-extreme butterfly:  annRet {ar:+.0%}  Sharpe {sh:+.2f}  maxDD {dd:+.0%}  ES-beta {b:+.2f}")
    print("\nread: segment scan shows where the carry-per-risk is richest; the butterfly test shows "
          "whether the curve's shape mean-reverts enough to trade market-neutrally. First pass, gross, "
          "no roll-cost model.")


if __name__ == "__main__":
    main()
