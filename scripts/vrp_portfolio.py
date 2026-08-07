"""Does the VRP carry diversify the directional books into a better PORTFOLIO than any piece alone?

Builds three daily books on the common 2018-2026 window, each vol-targeted to the same 12% so they
combine at equal risk: (1) VRP carry (short front VX, roll-aware, from the term structure), and the
directional ES books (2) buy&hold, (3) trend-200d, (4) dip-buy. Reports each book's Sharpe/maxDD,
the correlations (full-sample and in the worst-decile equity days = the tail), and equal-risk
blends. The honest question: short-vol shares its crash with long equity, but is complementary to
trend (which de-risks into crashes) -- does a blend actually help?

    uv run python scripts/vrp_portfolio.py
"""
from __future__ import annotations

import json
import os
import re

import numpy as np
import pandas as pd

A = 252; SQ = np.sqrt(A); ROLL_DAYS = 3; TARGET = 0.12; CAP = 4.0
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VXDIR = os.path.join(REPO, "vx_term")
MONTHLY = re.compile(r"^VX/[FGHJKMNQUVXZ][0-9]$")


def vol_target(base):
    """scale a daily return series to TARGET annualized vol with a causal EWMA estimate."""
    ev = pd.Series(base).ewm(halflife=20).std().shift(1).to_numpy() * SQ
    lev = np.nan_to_num(np.clip(TARGET / np.where(ev > 0, ev, np.nan), 0, CAP))
    lev = np.concatenate([[0.0], lev[:-1]])           # decided at t-1
    return lev * base


def carry_returns():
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
    sel = {}
    for d in dates:
        exps = by_date[d]
        if exps:
            dte = [(pd.Timestamp(e) - pd.Timestamp(d)).days for e in exps]
            sel[d] = next((exps[j] for j in range(len(exps)) if dte[j] > ROLL_DAYS), exps[0])
    ret = np.zeros(len(dates))
    for t in range(1, len(dates)):
        held = sel.get(dates[t-1])
        p0 = close.get((dates[t-1], held)); p1 = close.get((dates[t], held))
        if p0 and p1 and p0 > 0:
            ret[t] = -(p1 / p0 - 1.0)
    return pd.Series(ret, index=dates)


def main():
    carry = carry_returns()
    D = json.loads(re.search(r"var DATA=(\{.*?\});",
        open(os.path.join(REPO, "web", "sizing.html"), encoding="utf-8").read()).group(1))
    es = pd.Series(D["r"], index=D["dates"], dtype="float64")

    idx = sorted(set(carry.index) & set(es.index))
    r = es.reindex(idx).to_numpy(); n = len(idx)
    cum = np.concatenate([[0], np.cumsum(r)])
    trail = lambda i, m: cum[i+1] - (cum[i-m+1] if i-m+1 > 0 else 0)

    def lag(x):
        return np.concatenate([[0.0], x[:-1]])
    sign = {
        "buy&hold": np.ones(n),
        "trend":    np.array([1.0 if (i >= 199 and trail(i, 200) > 0) else 0.0 for i in range(n)]),
        "dip":      np.array([1.0 if (i >= 5 and trail(i, 5) < 0) else 0.0 for i in range(n)]),
    }
    books = {"VRP carry": vol_target(carry.reindex(idx).to_numpy())}
    for name, s in sign.items():
        books[name] = vol_target(lag(s) * r)

    def stats(x):
        mu, sd = x.mean(), x.std(ddof=1); eq = np.cumprod(1 + x)
        return mu * A, sd * SQ, (mu * A) / (sd * SQ) if sd > 0 else 0, \
            (eq / np.maximum.accumulate(eq) - 1).min()

    print(f"common window {idx[0]}..{idx[-1]}  {n} days  (all books vol-targeted to {TARGET:.0%})\n")
    print(f"{'book':<12}{'annRet':>8}{'Sharpe':>8}{'maxDD':>8}")
    for name, x in books.items():
        a, v, sh, dd = stats(x)
        print(f"{name:<12}{a:>+7.1%}{sh:>+8.2f}{dd:>+8.0%}")

    # correlations with the VRP carry, full-sample and in the worst-decile equity days (the tail)
    worst = r <= np.quantile(r, 0.10)
    print(f"\ncorrelation with VRP carry:   {'full':>8}{'tail(worst 10% ES days)':>26}")
    for name in ["buy&hold", "trend", "dip"]:
        cf = np.corrcoef(books["VRP carry"], books[name])[0, 1]
        ct = np.corrcoef(books["VRP carry"][worst], books[name][worst])[0, 1]
        print(f"  {name:<10}{cf:>+8.2f}{ct:>+26.2f}")

    # equal-risk blends
    print(f"\n{'blend (equal risk)':<26}{'Sharpe':>8}{'maxDD':>8}  vs best single")
    for name in ["buy&hold", "trend", "dip"]:
        blend = 0.5 * (books["VRP carry"] + books[name])
        a, v, sh, dd = stats(blend)
        best = max(stats(books["VRP carry"])[2], stats(books[name])[2])
        print(f"  {'VRP carry + ' + name:<24}{sh:>+8.2f}{dd:>+8.0%}   best single {best:+.2f}")
    allb = np.mean([books[k] for k in ["VRP carry", "trend", "dip"]], axis=0)
    a, v, sh, dd = stats(allb)
    print(f"  {'carry + trend + dip':<24}{sh:>+8.2f}{dd:>+8.0%}")


if __name__ == "__main__":
    main()
