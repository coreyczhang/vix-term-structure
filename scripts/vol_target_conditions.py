"""When does volatility targeting beat fixed sizing at the same average risk, why, and how to
sustain it? Tested on equity index futures (ES default; NQ, RTY for breadth), daily 2010-2026.

Sharpe is scale-invariant, so "beats fixed at the same average risk" == higher Sharpe. Everything
is causal: the vol forecast and the signals are lagged one day. Findings (see FINDINGS.md, sec 11):

  - The Sharpe result is governed by the volatility->return relationship. Vol targeting lifts
    Sharpe only when high vol predicts LOW future returns (Moreira & Muir 2017; the leverage effect
    in Harvey et al. 2018). On post-2010 equity futures the relationship is POSITIVE (high-vol
    states paid a premium via V-recoveries), so blanket vol targeting sells the winning days and
    does NOT beat fixed on Sharpe for a long-only signal.
  - It does help signals that bleed in high vol (trend, momentum), but small and within noise
    (Cederburg et al. 2020: the Sharpe gains are fragile out of sample).
  - The robust, all-conditions benefit is risk control: it cuts the worst (tail) drawdowns a lot,
    across every signal and all three markets.
  - How to sustain a Sharpe-neutral-or-better version: CONDITIONAL vol targeting (de-risk only in
    down-trends / bear states) keeps fixed's Sharpe while capturing most of the drawdown cut.

    ES:  uv run python scripts/vol_target_conditions.py
    NQ:  uv run python scripts/vol_target_conditions.py --asset nq   (builds from F: minute data)
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re

import numpy as np
import pandas as pd

A = 252
SQ = np.sqrt(A)
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MINUTE = {"nq": r"F:\data\databento\NQ_minute", "rty": r"F:\data\databento\RTY_minute",
          "es": r"F:\data\databento\ES_minute"}


def load(asset):
    """ES uses the data baked into web/sizing.html (fast, no external data). NQ/RTY build from raw."""
    if asset == "es":
        html = open(os.path.join(REPO, "web", "sizing.html"), encoding="utf-8").read()
        m = re.search(r"var DATA=(\{.*?\});", html)
        d = json.loads(m.group(1))
        return np.array(d["r"]), np.array(d["sigma"]), d["dates"]
    fs = sorted(glob.glob(os.path.join(MINUTE[asset], "*.parquet")))
    closes, dates = [], []
    for f in fs:
        c = pd.read_parquet(f, columns=["close"])["close"]
        if len(c):
            closes.append(float(c.iloc[-1])); dates.append(os.path.basename(f).split(".")[0])
    close = pd.Series(closes, index=dates, dtype="float64")
    r = np.log(close / close.shift(1)).dropna()
    sigma = np.sqrt((r**2).ewm(halflife=20).mean())
    return r.to_numpy(), sigma.to_numpy(), r.index.tolist()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--asset", default="es", choices=["es", "nq", "rty"])
    args = ap.parse_args()
    r, sigma, dates = load(args.asset)
    n = len(r)
    yr = np.array([int(x[:4]) for x in dates])

    def lag(x, f):
        y = np.roll(x, 1); y[0] = f; return y

    cum = np.concatenate([[0], np.cumsum(r)])

    def trail(m):
        out = np.zeros(n)
        for i in range(n):
            j = i - m + 1
            out[i] = cum[i+1] - (cum[j] if j > 0 else 0)
        return out

    sga = lag(sigma, sigma[0]) * SQ                       # lagged annualized vol forecast

    def stats(s):
        s = s[~np.isnan(s)]
        mu, sd = s.mean(), s.std(ddof=1)
        eq = np.cumprod(1 + s); dd = (eq / np.maximum.accumulate(eq) - 1).min()
        return mu * A, sd * SQ, (mu * A) / (sd * SQ) if sd > 0 else 0.0, dd

    print(f"===== {args.asset.upper()}  {dates[0]}..{dates[-1]}  {n} days =====")

    print("\n[1] risk-return tradeoff by forecast-vol tercile (long, next-day return):")
    q1, q2 = np.quantile(sga, [1/3, 2/3])
    for lbl, m in [("low vol", sga <= q1), ("mid vol", (sga > q1) & (sga <= q2)),
                   ("high vol", sga > q2)]:
        mu, vol, sh, _ = stats(r[m])
        print(f"   {lbl:9s}: mean ann ret {mu:+6.1%}   ann vol {vol:5.1%}   Sharpe {sh:+.2f}")
    print(f"   corr(forecast vol, next-day return) = {np.corrcoef(sga, r)[0,1]:+.3f}  "
          f"(positive => high-vol days paid; blanket de-risking costs return)")

    print("\n[2] vol-targeted vs fixed Sharpe (same avg risk), by signal:")
    sig = {"buy&hold": np.ones(n), "trend200": np.sign(trail(200)), "mom50": np.sign(trail(50))}
    lev = np.nan_to_num(np.clip(0.10 / np.where(sga > 0, sga, np.nan), 0, 3.0))
    for name, s in sig.items():
        sl = lag(s, 0)
        _, _, shf, ddf = stats(sl * r)
        _, _, shv, ddv = stats(sl * lev * r)
        print(f"   {name:9s}: fixed {shf:+.2f}  vol-tgt {shv:+.2f}  (d {shv-shf:+.2f})  "
              f"maxDD {ddf:+.0%} -> {ddv:+.0%}")

    print("\n[3] rolling 252-day Sharpe diff (vol-tgt minus fixed), buy&hold:")
    fx, vt = r.copy(), lev * r
    diffs = []
    for i in range(A, n):
        a, b = vt[i-A:i], fx[i-A:i]
        diffs.append(a.mean()*A/(a.std(ddof=1)*SQ+1e-12) - b.mean()*A/(b.std(ddof=1)*SQ+1e-12))
    diffs = np.array(diffs)
    print(f"   vol-tgt wins {np.mean(diffs > 0):.0%} of rolling years  (mean diff {diffs.mean():+.2f})")

    print("\n[4] within-year max drawdown, fixed(same avg risk) vs vol-tgt, buy&hold:")
    k = lev.mean(); wins = 0; yrs = sorted(set(yr))
    for y in yrs:
        m = yr == y
        _, _, _, ddf = stats((k * r)[m])
        _, _, _, ddv = stats((lev * r)[m])
        wins += ddv > ddf
    print(f"   vol-tgt drawdown smaller in {wins}/{len(yrs)} years "
          f"(concentrated in crisis years; can be worse in calm grinds from over-levering)")

    print("\n[5] how to sustain -- conditional de-risking (vol-target only in down-trend):")
    bear = lag((trail(200) < 0).astype(float), 0)
    cond = np.where(bear > 0, lev, k)
    for name, pos in [("fixed", k*np.ones(n)), ("always vol-tgt", lev), ("conditional", cond)]:
        _, _, sh, dd = stats(pos * r)
        print(f"   {name:15s}: Sharpe {sh:+.2f}  maxDD {dd:+.0%}")


if __name__ == "__main__":
    main()
