"""Bake the VIX term-structure backtest series into web/term_structure.html.

Writes the daily front-month and next-month return series, plus ES returns and the contango flag
(2018-2026), into the page as `var TS=...;`, so the interactive can build the whole
naked-short -> calendar-spread continuum client-side (position = -rf + h*rn). Reuses the exact
roll-aware curve construction from scripts/vx_term_structure.py.

    uv run python scripts/export_term.py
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
        front[i] = exps[fi]
        fL[i] = close[(d, exps[fi])]
        if fi + 1 < len(exps):
            nxt[i] = exps[fi + 1]
            nL[i] = close[(d, exps[fi + 1])]

    def leg_ret(held):
        r = np.zeros(n)
        for t in range(1, n):
            h = held[t - 1]
            p0 = close.get((dates[t - 1], h))
            p1 = close.get((dates[t], h))
            if p0 and p1 and p0 > 0:
                r[t] = p1 / p0 - 1.0
        return r

    rf = leg_ret(front)
    rn = leg_ret(nxt)
    slope = nL - fL
    contango = np.concatenate([[False], (slope[:-1] > 0)]).astype(int)

    D = json.loads(re.search(r"var DATA=(\{.*?\});",
        open(os.path.join(REPO, "web", "sizing.html"), encoding="utf-8").read()).group(1))
    esser = pd.Series(D["r"], index=D["dates"], dtype="float64")
    es_fut = np.nan_to_num(esser.reindex(dates).to_numpy())

    def rd(a, k=6):
        return [round(float(x), k) for x in np.asarray(a)]

    fut = {"dates": [int(x) for x in dates], "rf": rd(rf), "rn": rd(rn), "es": rd(es_fut),
           "contango": [int(x) for x in contango]}

    # ETF wrapper: short VXX (front ~1-2mo) vs long VIXM or VXZ (mid ~4-7mo), 2023-2026.
    ed = pd.read_parquet(os.path.join(REPO, "etp", "etp_ohlcv_1d.parquet"),
                         columns=["close", "volume", "symbol"])
    ed["date"] = pd.to_datetime(ed.index).strftime("%Y%m%d")
    ed = ed.sort_values("volume").groupby(["symbol", "date"], as_index=False).last()
    piv = ed.pivot(index="date", columns="symbol", values="close").sort_index()
    rv = piv.pct_change()
    rv = rv.mask(rv.abs() > 0.9, 0.0).fillna(0.0)          # zero reverse-split jumps + first row
    edates = list(piv.index)
    es_etf = np.nan_to_num(esser.reindex(edates).to_numpy())
    etf = {"dates": [int(x) for x in edates], "vxx": rd(rv["VXX"].to_numpy()),
           "mid": {"VIXM": rd(rv["VIXM"].to_numpy()), "VXZ": rd(rv["VXZ"].to_numpy())},
           "es": rd(es_etf)}

    TS = {"fut": fut, "etf": etf}
    blob = "var TS=" + json.dumps(TS, separators=(",", ":")) + ";/*TSDATA*/"
    page = os.path.join(REPO, "web", "term_structure.html")
    html = open(page, encoding="utf-8").read()
    html, k = re.subn(r"var TS=.*?/\*TSDATA\*/", blob, html, flags=re.S)
    if k != 1:
        raise SystemExit("marker var TS=...;/*TSDATA*/ not found in web/term_structure.html")
    open(page, "w", encoding="utf-8").write(html)

    def stats(x, esv):
        x = np.asarray(x, dtype="float64")
        m, s = np.nanmean(x), np.nanstd(x, ddof=1)
        eq = np.cumprod(1 + np.nan_to_num(x))
        dd = (eq / np.maximum.accumulate(eq) - 1).min()
        beta = np.polyfit(esv, x, 1)[0]
        return m * A / (s * SQ), dd, beta

    print(f"FUTURES {dates[0]}..{dates[-1]}  {n} days  contango {np.mean(slope[~np.isnan(slope)] > 0):.0%}")
    for label, x in [("naked short front", -rf), ("calendar spread", -rf + rn)]:
        sh, dd, beta = stats(x, es_fut)
        print(f"  {label:20s} Sharpe {sh:+.2f}  maxDD {dd:+.0%}  ES-beta {beta:+.2f}")
    vxx = rv["VXX"].to_numpy()
    print(f"ETFs    {edates[0]}..{edates[-1]}  {len(edates)} days")
    for mid in ["VIXM", "VXZ"]:
        mr = rv[mid].to_numpy()
        for label, x in [("short VXX", -vxx), (f"short VXX / +1 {mid}", -vxx + mr)]:
            sh, dd, beta = stats(x, es_etf)
            print(f"  {label:20s} Sharpe {sh:+.2f}  maxDD {dd:+.0%}  ES-beta {beta:+.2f}")


if __name__ == "__main__":
    main()
