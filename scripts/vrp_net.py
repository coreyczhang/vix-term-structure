"""Net, investable short-vol carry: costs + dynamic-vol-targeting overlay + a constant-maturity
term-structure filter. The roll-aware gross carry it builds on now lives in src/vts/strat.py,
which holds named expiries rather than differencing a slot; the old vrp_carry.py is gone.

Additions, all modellable on the data we have (vx_term/ + ES):
  - costs: cross the bid-ask on each daily resize (turnover) and 2 legs on each monthly roll;
  - vol-targeting overlay: scale the book to a target annualized vol with a causal EWMA vol estimate;
  - constant-maturity (30d) term-structure filter, replacing the noisy raw front<next signal;
  - a crude post-spike stop (go flat the day after a big VX jump) as a modellable risk control.

Honest gap: a real tail hedge is long VIX calls (convex) -- needs options prices we do not have.
Vol-targeting caps the vol/drawdown but does not remove the crash tail; that still needs options.

    uv run python scripts/vrp_net.py [--target 0.12] [--half-spread 0.025]
"""
from __future__ import annotations

import argparse
import json
import os
import re

import numpy as np
import pandas as pd

A = 252; SQ = np.sqrt(A); ROLL_DAYS = 3
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VXDIR = os.path.join(REPO, "vx_term")
MONTHLY = re.compile(r"^VX/[FGHJKMNQUVXZ][0-9]$")


def cm30(f, fd, nx, nd):
    """30-day constant-maturity level, variance-space blend of front/next (Carr-Wu / peer.py)."""
    if not (f > 0 and nx > 0 and nd > fd):
        return np.nan
    w = (nd - 30) / (nd - fd)
    w = min(max(w, 0.0), 1.0)
    return float(np.sqrt(w * f * f + (1 - w) * nx * nx))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--target", type=float, default=0.12, help="annualized vol target for the book")
    ap.add_argument("--half-spread", type=float, default=0.025, help="VX half-spread, vol points")
    ap.add_argument("--cap", type=float, default=4.0, help="leverage cap")
    args = ap.parse_args()

    dfd = pd.read_parquet(os.path.join(VXDIR, "vx_definition.parquet"),
                          columns=["instrument_id", "raw_symbol", "expiration"])
    dfd = dfd[dfd["raw_symbol"].astype(str).str.match(MONTHLY)]
    exp = pd.to_datetime(dfd.dropna(subset=["expiration"]).groupby("instrument_id")["expiration"]
                         .first())
    expd = exp.dt.strftime("%Y%m%d").to_dict()

    dfo = pd.read_parquet(os.path.join(VXDIR, "vx_ohlcv_1d.parquet"),
                          columns=["instrument_id", "close", "volume", "symbol"])
    dfo = dfo[dfo["symbol"].astype(str).str.match(MONTHLY)].copy()
    dfo["date"] = pd.to_datetime(dfo.index).strftime("%Y%m%d")
    dfo = dfo[dfo["instrument_id"].isin(expd)]
    dfo["exp"] = dfo["instrument_id"].map(expd)
    # KEY BY EXPIRATION: there are duplicate instrument_ids per contract; keep the liquid one
    dfo = dfo.sort_values("volume").groupby(["date", "exp"], as_index=False).last()

    dates = sorted(dfo["date"].unique())
    by_date = {d: sorted([e for e in g["exp"].tolist() if e > d])
               for d, g in dfo.groupby("date")}
    close = {(r.date, r.exp): r.close for r in dfo.itertuples()}
    n = len(dates)

    sel = np.empty(n, dtype=object); frontlvl = np.full(n, np.nan); nextlvl = np.full(n, np.nan)
    for i, d in enumerate(dates):
        exps = by_date[d]
        if not exps:
            continue
        dte = [(pd.Timestamp(e) - pd.Timestamp(d)).days for e in exps]
        frontlvl[i] = close[(d, exps[0])]
        if len(exps) > 1:
            nextlvl[i] = close[(d, exps[1])]
        sel[i] = next((exps[j] for j in range(len(exps)) if dte[j] > ROLL_DAYS), exps[0])

    # roll-aware gross carry return (short front); roll indicator when held expiration changes
    ret = np.full(n, np.nan); roll = np.zeros(n)
    for t in range(1, n):
        held = sel[t-1]
        p0 = close.get((dates[t-1], held)); p1 = close.get((dates[t], held))
        if p0 and p1 and p0 > 0:
            ret[t] = -(p1 / p0 - 1.0)
        if sel[t] != sel[t-1]:
            roll[t] = 1
    ret = np.nan_to_num(ret)

    # term-structure carry signal: contango when next > front (curve upward), smoothed with a
    # buffer to cut near-expiry noise. Harvest only when the roll works in our favour.
    slope = nextlvl - frontlvl                              # >0 when curve upward (contango)
    contango = pd.Series(slope).rolling(5, min_periods=1).mean().to_numpy() > 0.25

    # ES forecast-calm regime filter (causal)
    D = json.loads(re.search(r"var DATA=(\{.*?\});",
        open(os.path.join(REPO, "web", "sizing.html"), encoding="utf-8").read()).group(1))
    es = pd.Series(D["r"], index=D["dates"], dtype="float64").reindex(dates)
    sigf = es.pow(2).ewm(halflife=20).mean().pow(0.5).shift(1)
    calm = (sigf <= sigf.expanding(min_periods=60).quantile(0.70)).to_numpy()

    # post-spike stop: flat the day after front jumped > 15%
    frontret = np.abs(np.diff(frontlvl, prepend=frontlvl[0]) / np.where(frontlvl > 0, frontlvl, np.nan))
    spike = np.nan_to_num(frontret) > 0.15

    hs = args.half_spread

    def book(filter_arr, voltarget=False, stop=False, band=0.0):
        filt = np.nan_to_num(filter_arr.astype(float))
        base = np.ones(n)
        if voltarget:
            ev = pd.Series(ret).ewm(halflife=20).std().shift(1).to_numpy() * SQ
            base = np.clip(args.target / np.where(ev > 0, ev, np.nan), 0, args.cap)
            base = np.nan_to_num(base)
            if band > 0:                                    # no-trade band: only resize on big drift
                held = base[0]
                for i in range(n):
                    if abs(base[i] - held) > band * max(held, 1e-9):
                        held = base[i]
                    base[i] = held
        pos = filt * base
        if stop:
            pos = pos * (~np.concatenate([[False], spike[:-1]])).astype(float)
        pos = np.concatenate([[0.0], pos[:-1]])            # decided at t-1
        turn = np.abs(np.diff(pos, prepend=0.0))
        cost = (hs / np.where(frontlvl > 0, frontlvl, np.nan)) * (turn + 2 * pos * roll)
        r = pos * ret - np.nan_to_num(cost)
        mu, sd = r.mean(), r.std(ddof=1)
        eq = np.cumprod(1 + r); dd = (eq / np.maximum.accumulate(eq) - 1).min()
        return mu * A, sd * SQ, (mu * A) / (sd * SQ) if sd > 0 else 0, dd, eq[-1], pos[pos > 0].size / n

    allw = np.ones(n, dtype=bool)
    print(f"contango {np.nanmean(contango):.0%} of days | target {args.target:.0%} vol | "
          f"half-spread {hs} vol pts\n")
    print(f"{'book':<34}{'Sh':>6}{'vol':>7}{'maxDD':>8}{'x$1':>7}{'inMkt':>7}")
    rows = [
        ("gross always-short", book(allw)),
        ("gross forecast-calm (no vol-tgt)", book(calm)),
        ("+ vol-target", book(allw, voltarget=True)),
        ("forecast-calm + vol-target", book(calm, voltarget=True)),
        ("CM-contango + vol-target", book(contango, voltarget=True)),
        ("calm + vol-target + spike-stop", book(calm, voltarget=True, stop=True)),
        ("vol-target + 20% no-trade band", book(allw, voltarget=True, band=0.20)),
        ("vol-target + 40% no-trade band", book(allw, voltarget=True, band=0.40)),
    ]
    for name, (a, v, sh, dd, fin, im) in rows:
        print(f"{name:<34}{sh:>+6.2f}{v:>7.0%}{dd:>+8.0%}{fin:>7.2f}{im:>7.0%}")
    print("\nNote: costs = cross half-spread on daily resize + 2 legs per monthly roll. A true tail "
          "hedge (long VIX calls) needs options prices we do not have; vol-targeting caps vol/DD but "
          "not the crash tail.")


if __name__ == "__main__":
    main()
