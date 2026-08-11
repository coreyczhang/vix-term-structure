"""Micro -> macro: does intraday realized volatility lead the VIX term structure?

The forecaster's object is intraday realized vol (from order flow). Aggregated to a day, that is
intraday realized vol built from minute bars. The bridge question: does today's intraday realized
vol LEAD tomorrow's VIX curve -- the front future and the slope -- and can it time the term-structure
trade where the (lagging) slope could not?

Micro:  daily intraday realized vol of ES, from ES_minute (sum of squared minute log-returns).
Macro:  front VX future return and the curve slope, from vx_term/.

    uv run python scripts/micro_macro_bridge.py     (reads ES minute bars; ~2-4 min)
"""
from __future__ import annotations

import glob
import json
import os
import re

import numpy as np
import pandas as pd

A = 252; SQ = np.sqrt(A); ROLL = 3
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VXDIR = os.path.join(REPO, "vx_term")
MONTHLY = re.compile(r"^VX/[FGHJKMNQUVXZ][0-9]$")


def intraday_rv(start="20181101"):
    out = {}
    for f in sorted(glob.glob(r"F:\data\databento\ES_minute\*.parquet")):
        d = os.path.basename(f).split(".")[0]
        if d < start:
            continue
        try:
            c = pd.read_parquet(f, columns=["close"])["close"].to_numpy()
        except Exception:
            continue
        c = c[c > 0]
        if len(c) > 2:
            lr = np.diff(np.log(c))
            out[d] = float(np.sqrt(np.sum(lr * lr)))
    return pd.Series(out, dtype="float64")


def vx_curve():
    dfd = pd.read_parquet(os.path.join(VXDIR, "vx_definition.parquet"),
                          columns=["instrument_id", "raw_symbol", "expiration"])
    dfd = dfd[dfd["raw_symbol"].astype(str).str.match(MONTHLY)]
    expd = pd.to_datetime(dfd.dropna(subset=["expiration"]).groupby("instrument_id")["expiration"]
                          .first()).dt.strftime("%Y%m%d").to_dict()
    dfo = pd.read_parquet(os.path.join(VXDIR, "vx_ohlcv_1d.parquet"),
                          columns=["instrument_id", "close", "volume", "symbol"])
    dfo = dfo[dfo["symbol"].astype(str).str.match(MONTHLY)].copy()
    dfo["date"] = pd.to_datetime(dfo.index).strftime("%Y%m%d")
    dfo = dfo[dfo["instrument_id"].isin(expd)]; dfo["exp"] = dfo["instrument_id"].map(expd)
    dfo = dfo.sort_values("volume").groupby(["date", "exp"], as_index=False).last()
    dates = sorted(dfo["date"].unique()); n = len(dates)
    by_date = {d: sorted([e for e in g["exp"].tolist() if e > d]) for d, g in dfo.groupby("date")}
    close = {(r.date, r.exp): r.close for r in dfo.itertuples()}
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

    def leg(held):
        r = np.zeros(n)
        for t in range(1, n):
            p0 = close.get((dates[t-1], held[t-1])); p1 = close.get((dates[t], held[t-1]))
            if p0 and p1 and p0 > 0:
                r[t] = p1 / p0 - 1.0
        return r
    return pd.DataFrame({"date": dates, "fL": fL, "nL": nL,
                         "rF": leg(front), "spread": -leg(front) + leg(nxt)}).set_index("date")


def main():
    print("building intraday realized vol from ES minute bars ...", flush=True)
    rv = intraday_rv()
    cv = vx_curve()
    idx = sorted(set(rv.index) & set(cv.index))
    rv = rv.reindex(idx).to_numpy()
    rF = cv["rF"].reindex(idx).to_numpy()
    slope = ((cv["nL"] - cv["fL"]) / cv["fL"]).reindex(idx).to_numpy()
    spread = cv["spread"].reindex(idx).to_numpy()
    n = len(idx)
    print(f"aligned {n} days {idx[0]}..{idx[-1]}")

    # [1] lead-lag: does intraday RV lead the front future?
    rvz = (rv - np.nanmean(rv)) / np.nanstd(rv)
    print("\n[1] corr(intraday RV_t, front-future return_{t+k}) -- k<0 = RV lags, k>0 = RV leads:")
    for k in (-2, -1, 0, 1, 2):
        a = rvz[:n-k] if k >= 0 else rvz[-k:]
        b = rF[k:] if k >= 0 else rF[:n+k]
        m = ~np.isnan(a) & ~np.isnan(b)
        print(f"   k={k:+d}: corr {np.corrcoef(a[m], b[m])[0,1]:+.3f}")

    # [2] does high RV today predict the front spiking tomorrow?
    rvL = np.concatenate([[np.nan], rv[:-1]])
    hi = rvL >= np.nanquantile(rvL, 2/3); lo = rvL <= np.nanquantile(rvL, 1/3)
    ok = ~np.isnan(rF)
    print("\n[2] next-day front-future return by today's intraday RV:")
    print(f"   high-RV third: mean {np.nanmean(rF[hi & ok])*100:+.2f}%   "
          f"low-RV third: mean {np.nanmean(rF[lo & ok])*100:+.2f}%")

    # [3] time the trades with the RV signal (step aside from short-vol when RV is high/rising)
    thr = pd.Series(rvL).expanding(min_periods=60).quantile(0.80).to_numpy()
    calm = np.nan_to_num(rvL <= thr).astype(float)

    def stats(x, label):
        m, s = np.nanmean(x), np.nanstd(x, ddof=1)
        eq = np.cumprod(1 + np.nan_to_num(x)); dd = (eq / np.maximum.accumulate(eq) - 1).min()
        print(f"   {label:26s} Sharpe {m*A/(s*SQ):+.2f}  maxDD {dd:+.0%}  in-mkt {np.mean(np.nan_to_num(x)!=0):.0%}")

    print("\n[3] RV as a timing filter (harvest only when intraday RV is not elevated):")
    stats(-rF, "naked short front")
    stats(np.where(calm > 0, -rF, 0.0), "naked short, RV-filtered")
    stats(spread, "calendar spread")
    stats(np.where(calm > 0, spread, 0.0), "calendar spread, RV-filtered")
    print("\nread: if RV leads the front (k>0 corr strong, high-RV days precede front spikes) and the "
          "RV filter cuts the short's drawdown, the intraday signal genuinely informs the curve trade "
          "-- the micro->macro bridge. If not, the two scales are decoupled at the daily horizon.")


if __name__ == "__main__":
    main()
