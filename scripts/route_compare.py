"""Compare the two next-step directions with data in hand.

Route 1 (feature): do the VIX term-structure features (front level, slope, premium) improve a forecast
of forward ES realized vol OVER a trailing-vol baseline? Out-of-sample incremental R2 is the test a
new feature has to pass.

Route 2 (strategy): is the calendar spread's edge stable across years, net of a 1-tick roll cost? A
sleeve is only worth pursuing if the Sharpe is not one or two lucky years.

    uv run python scripts/route_compare.py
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


def r2_oos(X, y, split=0.6):
    n = len(y)
    k = int(n * split)
    Xtr = np.column_stack([np.ones(k), X[:k]])
    b = np.linalg.lstsq(Xtr, y[:k], rcond=None)[0]
    Xte = np.column_stack([np.ones(n - k), X[k:]])
    pred = Xte @ b
    ss_res = ((y[k:] - pred) ** 2).sum()
    ss_tot = ((y[k:] - y[k:].mean()) ** 2).sum()
    return 1 - ss_res / ss_tot


def main():
    dates, by_date, close = load_curve()
    n = len(dates)
    front = [None] * n
    nxt = [None] * n
    fL = np.full(n, np.nan)
    nL = np.full(n, np.nan)
    for i, d in enumerate(dates):
        exps = by_date[d]
        if not exps:
            continue
        dte = [(pd.Timestamp(e) - pd.Timestamp(d)).days for e in exps]
        fi = next((j for j in range(len(exps)) if dte[j] > ROLL), 0)
        front[i] = exps[fi]; fL[i] = close[(d, exps[fi])]
        if fi + 1 < len(exps):
            nxt[i] = exps[fi + 1]; nL[i] = close[(d, exps[fi + 1])]
    idx = pd.to_datetime(dates)
    vix = pd.Series(fL, index=idx)
    slope = pd.Series(nL - fL, index=idx)

    D = json.loads(re.search(r"var DATA=(\{.*?\});",
        open(os.path.join(REPO, "web", "sizing.html"), encoding="utf-8").read()).group(1))
    es = pd.Series(D["r"], index=pd.to_datetime(D["dates"], format="%Y%m%d"), dtype="float64").sort_index()

    # ---- Route 1: does the curve improve a forward-realized-vol forecast? ----
    rv = es.rolling(21).std() * SQ * 100.0          # trailing 21d realized vol, in vol points
    fwd = rv.shift(-21)                              # forward 21d realized vol
    df = pd.DataFrame({"rv": rv, "fwd": fwd}).join(pd.DataFrame({"vix": vix, "slope": slope}), how="inner")
    df["vrp"] = df["vix"] - df["rv"]
    df = df.dropna()
    df = df[df["rv"] > 0]
    y = np.log(df["fwd"].to_numpy())
    base = np.log(df["rv"].to_numpy()).reshape(-1, 1)
    print("ROUTE 1  feature: predict forward 21d ES realized vol (out-of-sample R2, 60/40 split)")
    print(f"  n={len(df)} days, {df.index[0].date()}..{df.index[-1].date()}")
    r_base = r2_oos(base, y)
    print(f"  trailing vol only (baseline)      R2 {r_base:+.3f}")
    for name, extra in [("+ VIX front level", df["vix"]), ("+ curve slope", df["slope"]),
                        ("+ premium (VIX - realized)", df["vrp"]),
                        ("+ VIX level & slope", df[["vix", "slope"]])]:
        X = np.column_stack([np.log(df["rv"].to_numpy()), np.asarray(extra)])
        r = r2_oos(X, y)
        print(f"  {name:33s} R2 {r:+.3f}   (adds {r - r_base:+.3f})")

    # ---- Route 2: is the spread's edge stable across years? ----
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
    spread_net = spread - np.nan_to_num((2 * 0.05 / np.where(fL > 0, fL, np.nan)) * roll)   # 1 tick/leg roll
    s = pd.Series(spread_net, index=idx)
    print("\nROUTE 2  strategy: calendar spread Sharpe by year (net of 1-tick roll cost)")
    yrs = []
    for yr, g in s.groupby(s.index.year):
        if len(g) < 60:
            continue
        sh = g.mean() * A / (g.std(ddof=1) * SQ)
        yrs.append(sh)
        bar = "#" * int(max(0, sh) * 10)
        print(f"  {yr}  Sharpe {sh:+.2f}  {bar}")
    yrs = np.array(yrs)
    print(f"  full sample net Sharpe {s.mean()*A/(s.std(ddof=1)*SQ):+.2f}  |  "
          f"positive years {int((yrs>0).sum())}/{len(yrs)}  |  worst year {yrs.min():+.2f}")


if __name__ == "__main__":
    main()
