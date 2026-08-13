"""Validate the VIX curve-curvature (butterfly) mean-reversion trade honestly.

The gross first pass was Sharpe 1.37, market-neutral. This checks whether it survives:
  - cost: a per-leg tick charged on signal turnover and monthly rolls (a butterfly is 3 legs);
  - turnover: how hard it trades (a sign-flip rule churns);
  - parameter robustness: z-score window and position rule, not one lucky setting;
  - stability: year by year, since the outright spread decayed after 2023.

Butterfly = long month 1, short 2x month 2, long month 3. Signal z = (fly - roll mean)/roll std;
fade it. Everything causal (position from prior-day z). First pass, futures legs only.

    uv run python scripts/butterfly_validate.py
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
WEIGHT = 4.0                                         # |+1| + |-2| + |+1| leg notional per fly unit


def load():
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
    held = [[None] * 3 for _ in range(n)]
    lvl = np.full((n, 3), np.nan)
    for i, d in enumerate(dates):
        exps = by_date[d]
        if not exps:
            continue
        dte = [(pd.Timestamp(e) - pd.Timestamp(d)).days for e in exps]
        fi = next((j for j in range(len(exps)) if dte[j] > ROLL), 0)
        for k in range(3):
            if fi + k < len(exps):
                held[i][k] = exps[fi + k]; lvl[i, k] = close[(d, exps[fi + k])]
    r = np.zeros((n, 3))
    for k in range(3):
        for t in range(1, n):
            h = held[t - 1][k]
            p0, p1 = close.get((dates[t - 1], h)), close.get((dates[t], h))
            if p0 and p1 and p0 > 0:
                r[t, k] = p1 / p0 - 1.0
    roll = np.array([1.0 if (i > 0 and held[i][0] and held[i][0] != held[i - 1][0]) else 0.0 for i in range(n)])
    return pd.to_datetime(dates), lvl, r, roll


def sharpe(x):
    x = np.nan_to_num(x)
    return x.mean() * A / (x.std(ddof=1) * SQ + 1e-12)


def build(idx, lvl, r, w, rule):
    fly_lv = pd.Series(lvl[:, 0] - 2 * lvl[:, 1] + lvl[:, 2], index=idx)
    fly_r = pd.Series(r[:, 0] - 2 * r[:, 1] + r[:, 2], index=idx)
    z = (fly_lv - fly_lv.rolling(w).mean()) / fly_lv.rolling(w).std()
    if rule == "sign":
        pos = -np.sign(z)
    elif rule == "thresh":
        pos = -np.sign(z) * (z.abs() > 1.0)
    else:                                            # scaled, capped
        pos = -z.clip(-2, 2) / 2.0
    return fly_r, pos.shift(1).fillna(0.0)           # causal


def net_ret(fly_r, pos, roll, front, tick):
    turn = pos.diff().abs().fillna(pos.abs())
    cost = WEIGHT * tick / front * (turn + pos.abs() * pd.Series(roll, index=pos.index))
    return pos * fly_r - cost.fillna(0.0)


def main():
    idx, lvl, r, roll = load()
    front = pd.Series(lvl[:, 0], index=idx).replace(0, np.nan).ffill()
    D = json.loads(re.search(r"var DATA=(\{.*?\});",
        open(os.path.join(REPO, "web", "sizing.html"), encoding="utf-8").read()).group(1))
    es = pd.Series(D["r"], index=pd.to_datetime(D["dates"], format="%Y%m%d"), dtype="float64").reindex(idx)

    print("1) cost and turnover (rule = fade the sign, 63-day window)")
    fly_r, pos = build(idx, lvl, r, 63, "sign")
    turns = pos.diff().abs().mean() * A / 2          # round-trip book turns per year
    print(f"   gross Sharpe {sharpe((pos*fly_r).to_numpy()):+.2f}   book turns ~{turns:.0f}x/yr")
    for tick in (0.02, 0.05, 0.10):
        nr = net_ret(fly_r, pos, roll, front, tick)
        print(f"   net @ {tick:.2f}pt/leg   Sharpe {sharpe(nr.to_numpy()):+.2f}")

    print("\n2) smoother rules (less churn), net @ 0.05pt/leg")
    for rule in ("sign", "thresh", "scaled"):
        fr, ps = build(idx, lvl, r, 63, rule)
        t = ps.diff().abs().mean() * A / 2
        g = sharpe((ps * fr).to_numpy()); nt = sharpe(net_ret(fr, ps, roll, front, 0.05).to_numpy())
        print(f"   {rule:8s} turns ~{t:>4.0f}x/yr   gross {g:+.2f}   net {nt:+.2f}")

    print("\n3) parameter robustness: window sweep (scaled rule, net @ 0.05)")
    for w in (21, 42, 63, 126):
        fr, ps = build(idx, lvl, r, w, "scaled")
        print(f"   window {w:>3d}d   gross {sharpe((ps*fr).to_numpy()):+.2f}   net {sharpe(net_ret(fr, ps, roll, front, 0.05).to_numpy()):+.2f}")

    print("\n4) stability by year (scaled rule, net @ 0.05)")
    fr, ps = build(idx, lvl, r, 63, "scaled")
    nr = net_ret(fr, ps, roll, front, 0.05)
    for yr, g in nr.groupby(nr.index.year):
        if len(g) < 60:
            continue
        print(f"   {yr}  net Sharpe {sharpe(g.to_numpy()):+.2f}")
    beta = np.polyfit(np.nan_to_num(es.to_numpy()), np.nan_to_num(nr.to_numpy()), 1)[0]
    print(f"   full net Sharpe {sharpe(nr.to_numpy()):+.2f}   ES-beta {beta:+.2f}")


if __name__ == "__main__":
    main()
