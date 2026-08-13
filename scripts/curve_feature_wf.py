"""Route 1, proper version: does the VIX curve improve a forward-vol forecast, walk-forward?

Baseline is a HAR ladder (trailing 5/21/63-day realized vol). The test is whether the curve features
(front level, slope, premium) add out-of-sample over that baseline, on an expanding window refit
monthly, at 5/10/21-day forward-realized-vol horizons. This is the bar a new feature has to clear.

    uv run python scripts/curve_feature_wf.py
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
    n = len(dates)
    fL = np.full(n, np.nan); nL = np.full(n, np.nan)
    for i, d in enumerate(dates):
        exps = by_date[d]
        if not exps:
            continue
        dte = [(pd.Timestamp(e) - pd.Timestamp(d)).days for e in exps]
        fi = next((j for j in range(len(exps)) if dte[j] > ROLL), 0)
        fL[i] = close[(d, exps[fi])]
        if fi + 1 < len(exps):
            nL[i] = close[(d, exps[fi + 1])]
    return pd.DataFrame({"vix": fL, "nxt": nL}, index=pd.to_datetime(dates))


def wf_r2(X, y, refit=21, min_train=252):
    n = len(y)
    pred = np.full(n, np.nan)
    b = None
    for t in range(min_train, n):
        if b is None or (t - min_train) % refit == 0:
            Xtr = np.column_stack([np.ones(t), X[:t]])
            b = np.linalg.lstsq(Xtr, y[:t], rcond=None)[0]
        pred[t] = np.concatenate([[1.0], X[t]]) @ b
    m = ~np.isnan(pred)
    return 1 - ((y[m] - pred[m]) ** 2).sum() / ((y[m] - y[m].mean()) ** 2).sum()


def main():
    cur = load_curve()
    cur["slope"] = cur["nxt"] - cur["vix"]
    D = json.loads(re.search(r"var DATA=(\{.*?\});",
        open(os.path.join(REPO, "web", "sizing.html"), encoding="utf-8").read()).group(1))
    es = pd.Series(D["r"], index=pd.to_datetime(D["dates"], format="%Y%m%d"), dtype="float64").sort_index()
    rv = {w: es.rolling(w).std() * SQ * 100 for w in (5, 21, 63)}   # trailing realized vol, vol points

    df = pd.DataFrame({"rv5": rv[5], "rv21": rv[21], "rv63": rv[63]}).join(cur[["vix", "slope"]], how="inner")
    df["prem"] = df["vix"] - df["rv21"]
    df = df.dropna()
    df = df[(df[["rv5", "rv21", "rv63", "vix"]] > 0).all(axis=1)]

    print("Route 1 feature: forward ES realized vol, walk-forward OOS R2 (expanding, refit monthly)")
    print(f"  {df.index[0].date()}..{df.index[-1].date()}, n={len(df)}\n")
    print(f"  {'horizon':8s} {'HAR baseline':>13s} {'+ curve':>10s} {'adds':>8s}")
    for h in (5, 10, 21):
        fwd = (es.rolling(h).std() * SQ * 100).shift(-h).reindex(df.index)
        d = df.assign(fwd=fwd).dropna()
        d = d[d["fwd"] > 0]
        y = np.log(d["fwd"].to_numpy())
        base = np.log(d[["rv5", "rv21", "rv63"]].to_numpy())
        full = np.column_stack([base, d["vix"].to_numpy(), d["slope"].to_numpy(), d["prem"].to_numpy()])
        rb, rf = wf_r2(base, y), wf_r2(full, y)
        print(f"  {h:>3d}-day  {rb:>+13.3f} {rf:>+10.3f} {rf - rb:>+8.3f}")
    print("\nread: HAR baseline is the standard trailing-vol forecast; '+ curve' adds the VIX front level, "
          "slope, and premium. A positive 'adds' out-of-sample is the feature earning its place.")


if __name__ == "__main__":
    main()
