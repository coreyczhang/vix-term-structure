"""Bake the term-structure series into web/term_structure.html.

Writes the daily front and next leg returns, SPY returns and a contango flag into the page as
`var TS=...;`, so the interactive builds the whole naked-short to calendar-spread continuum client
side (position = -rf + h*rn). Legs are rolled by named expiry, so a roll day is a real trade rather
than the price gap between two different contracts.

Now sourced from the free Cboe curve rather than the vendor store, which moves the futures window
from 2018-2026 to 2013-2026 and the ETF window from 2023-2026 to 2018-2026 (VXX relists Jan 2018,
so Feb-2018 is in).

    uv run python scripts/export_term.py
"""
from __future__ import annotations

import json
import os
import re

import numpy as np
import pandas as pd

from vts import curve, stats, strat

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(REPO, "data")


def leg_moves(panel: pd.DataFrame, exps: pd.Series):
    """Price change and entry price of the contract held from t-1 into t, in VIX points.

    The page needs both, not a return, so it can normalise the two legs together. A spread's
    return has to be P&L over the notional of *both* legs, otherwise the hedge slider silently
    changes the denominator and the numbers stop matching the backtest.
    """
    n = len(exps)
    d = np.zeros(n)
    p = np.zeros(n)
    idx = exps.index
    for t in range(1, n):
        e = exps.iloc[t - 1]
        if pd.isna(e) or e not in panel.columns:
            continue
        p0, p1 = panel.at[idx[t - 1], e], panel.at[idx[t], e]
        if np.isfinite(p0) and np.isfinite(p1) and p0 > 0:
            d[t] = p1 - p0
            p[t] = p0
    return d, p


def rd(a, k=6):
    return [round(float(x), k) for x in np.asarray(a)]


def main():
    long = curve.load(DATA)
    cur = curve.matrix(long)
    panel = strat.settle_panel(long)
    fn = curve.front_next(cur, buffer_days=2, cal=panel.index)

    etp = pd.read_parquet(os.path.join(DATA, "etp.parquet"))
    spy = etp[("SPY", "adjclose")].pct_change()

    # --- futures legs, as point moves plus entry prices ------------------------------------------
    pan = panel.reindex(fn.index)
    df_, pf = leg_moves(pan, fn["f_exp"])
    dn_, pn = leg_moves(pan, fn["n_exp"])
    es_f = pd.Series(np.nan_to_num(spy.reindex(fn.index).to_numpy()), index=fn.index)
    contango = np.concatenate([[0], (fn["slope"].to_numpy()[:-1] > 0).astype(int)])
    fut = {"dates": [int(d.strftime("%Y%m%d")) for d in fn.index],
           "df": rd(df_, 4), "dn": rd(dn_, 4), "pf": rd(pf, 4), "pn": rd(pn, 4),
           "es": rd(es_f.to_numpy()), "contango": [int(x) for x in contango]}

    # --- ETF wrapper ---------------------------------------------------------------------------
    syms = ["VXX", "VIXM", "VXZ"]
    px = pd.DataFrame({s: etp[(s, "adjclose")] for s in syms if s in
                       etp.columns.get_level_values(0)})
    rv = px.pct_change()
    rv = rv.mask(rv.abs() > 0.9, 0.0)                 # kill reverse-split jumps
    rv = rv.dropna(how="any")
    es_e = pd.Series(np.nan_to_num(spy.reindex(rv.index).to_numpy()), index=rv.index)
    etf = {"dates": [int(d.strftime("%Y%m%d")) for d in rv.index],
           "vxx": rd(rv["VXX"].to_numpy()),
           "mid": {m: rd(rv[m].to_numpy()) for m in ("VIXM", "VXZ") if m in rv.columns},
           "es": rd(es_e.to_numpy())}

    blob = "var TS=" + json.dumps({"fut": fut, "etf": etf}, separators=(",", ":")) + ";/*TSDATA*/"
    page = os.path.join(REPO, "web", "term_structure.html")
    with open(page, encoding="utf-8") as fh:
        html = fh.read()
    html, k = re.subn(r"var TS=.*?/\*TSDATA\*/", blob, html, flags=re.DOTALL)
    if k != 1:
        raise SystemExit("marker var TS=...;/*TSDATA*/ not found in web/term_structure.html")
    with open(page, "w", encoding="utf-8") as fh:
        fh.write(html)

    # same formula the page uses, so the tiles cannot drift from the backtest
    def sleeve(h):
        den = pf + h * pn
        return pd.Series(np.where(den > 0, (-df_ + h * dn_) / np.where(den > 0, den, 1), 0.0),
                         index=fn.index)

    print(f"futures {fn.index[0].date()}..{fn.index[-1].date()}  {len(fn):,} days  "
          f"contango {(fn['slope'] > 0).mean():.0%}")
    for label, h in (("naked short front", 0.0), ("calendar spread", 1.0)):
        s = sleeve(h)
        ruin = stats.ruin_days(s)
        print(f"  {label:20s} Sharpe {stats.sharpe(s):+.2f} +/-{2 * stats.sharpe_se(s):.2f}  "
              f"maxDD {stats.max_drawdown_add(s):+.0%}  beta {stats.beta(s, es_f):+.2f}  "
              f"crash beta {stats.downside_beta(s, es_f):+.2f}"
              + (f"  WIPED OUT x{ruin}" if ruin else ""))
    print(f"ETFs    {rv.index[0].date()}..{rv.index[-1].date()}  {len(rv):,} days")
    for mid in [m for m in ("VIXM", "VXZ") if m in rv.columns]:
        s = pd.Series((-rv["VXX"].to_numpy() + rv[mid].to_numpy()) / 2.0, index=rv.index)
        print(f"  {'short VXX / +1 ' + mid:20s} Sharpe {stats.sharpe(s):+.2f} "
              f"+/-{2 * stats.sharpe_se(s):.2f}  maxDD {stats.max_drawdown_add(s):+.0%}  "
              f"crash beta {stats.downside_beta(s, es_e):+.2f}")


if __name__ == "__main__":
    main()
