"""Backtest a defined-risk VIX skew harvest: systematic short OTM call spread.

The surface shows OTM VIX calls are richly priced (149-197% IV vs ~98% ATM). This tests the trade that
exploits that with a capped tail: each monthly cycle, sell the ~1.2x-forward call and buy the ~1.5x
call as the cap, enter ~30 days out, hold to settlement, repeat. Max loss per cycle is capped at the
strike width minus the credit, so a spike cannot blow it up the way the naked futures short did.

Prices are daily closes (no bid-ask), so cost is swept as a per-leg haircut in VIX points. Settlement
is the matching VIX future converging to spot at expiry. The window includes the Aug-2024 spike, so a
short-vol structure is stress-tested inside the sample.

    uv run python scripts/skew_harvest.py
"""
from __future__ import annotations

import os
import re

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VXDIR = os.path.join(REPO, "vx_term")
OPTDIR = os.path.join(REPO, "vix_opt")
MONTHLY = re.compile(r"^VX/[FGHJKMNQUVXZ][0-9]$")
OSI = re.compile(r"(\d{6})([CP])(\d{8})\s*$")


def future_close_by_exp():
    dfd = pd.read_parquet(os.path.join(VXDIR, "vx_definition.parquet"),
                          columns=["instrument_id", "raw_symbol", "expiration"])
    dfd = dfd[dfd["raw_symbol"].astype(str).str.match(MONTHLY)]
    expd = pd.to_datetime(dfd.dropna(subset=["expiration"]).groupby("instrument_id")["expiration"]
                          .first()).dt.strftime("%Y%m%d").to_dict()
    dfo = pd.read_parquet(os.path.join(VXDIR, "vx_ohlcv_1d.parquet"),
                          columns=["instrument_id", "close", "volume", "symbol"])
    dfo = dfo[dfo["symbol"].astype(str).str.match(MONTHLY)].copy()
    dfo["date"] = pd.to_datetime(pd.to_datetime(dfo.index).strftime("%Y%m%d"))
    dfo = dfo[dfo["instrument_id"].isin(expd)]
    dfo["exp"] = pd.to_datetime(dfo["instrument_id"].map(expd))
    dfo = dfo.sort_values("volume").groupby(["date", "exp"], as_index=False).last()
    fwd = {(r.date, r.exp): r.close for r in dfo.itertuples()}          # forward on a given date
    settle = dfo.sort_values("date").groupby("exp")["close"].last().to_dict()  # last close ~ settlement
    return fwd, settle, sorted(dfo["exp"].unique())


def load_opts():
    o = pd.read_parquet(os.path.join(OPTDIR, "vix_opt_ohlcv_1d.parquet"),
                        columns=["close", "volume", "symbol"])
    idx = pd.to_datetime(o.index)
    o["date"] = (idx.tz_localize(None) if idx.tz is not None else idx).normalize()
    m = o["symbol"].astype(str).str.extract(OSI)
    o = o.assign(cp=m[1], strike=pd.to_numeric(m[2], errors="coerce") / 1000.0,
                 exp=pd.to_datetime("20" + m[0], format="%Y%m%d", errors="coerce")).dropna(subset=["exp"])
    return o[(o["close"] > 0) & (o["strike"] > 0)]


def pick(calls, F, target):
    calls = calls.assign(m=(calls["strike"] / F - target).abs()).sort_values("m")
    return calls.iloc[0] if len(calls) else None


def main():
    fwd, settle, fexps = future_close_by_exp()
    opts = load_opts()
    fexp_set = set(pd.to_datetime(fexps))
    rows = []
    for E in sorted(opts["exp"].unique()):
        if E not in fexp_set or E not in settle:
            continue                                       # need a matching monthly future
        cyc = opts[(opts["exp"] == E) & (opts["cp"] == "C")]
        if cyc.empty:
            continue
        cyc = cyc.assign(dte=(E - cyc["date"]).dt.days)
        near = cyc[(cyc["dte"] >= 22) & (cyc["dte"] <= 38)]
        if near.empty:
            continue
        entry = near["date"].iloc[(near["dte"] - 30).abs().argmin()]
        F = fwd.get((entry, E))
        if not F or F <= 0:
            continue
        day = cyc[cyc["date"] == entry]
        short = pick(day[day["strike"] / F >= 1.12], F, 1.2)
        longc = pick(day[day["strike"] / F >= 1.40], F, 1.5)
        if short is None or longc is None or longc["strike"] <= short["strike"]:
            continue
        K1, K2 = short["strike"], longc["strike"]
        credit = short["close"] - longc["close"]
        if credit <= 0:
            continue
        S = settle[E]
        terminal = max(S - K1, 0) - max(S - K2, 0)         # what the spread is worth at settlement
        rows.append(dict(exp=E.date(), entry=entry.date(), dte=(E - entry).days, F=F, K1=K1, K2=K2,
                         credit=credit, S=S, width=K2 - K1, gross=credit - terminal))
    r = pd.DataFrame(rows)
    if r.empty:
        raise SystemExit("no cycles built -- check strike/forward coverage")

    print(f"defined-risk short call spread (~1.2x / ~1.5x forward), {len(r)} monthly cycles "
          f"{r['exp'].min()}..{r['exp'].max()}\n")
    show = r.copy()
    show["moneyK1"] = (show["K1"] / show["F"]).round(2)
    show["moneyK2"] = (show["K2"] / show["F"]).round(2)
    print(show[["exp", "entry", "F", "K1", "K2", "credit", "S", "gross"]].to_string(
        index=False, float_format=lambda x: f"{x:6.2f}"))
    spike = r.loc[r["S"] == r["S"].max()]
    print(f"\nbiggest settlement (spike stress): exp {spike['exp'].iloc[0]}  S={spike['S'].iloc[0]:.1f}  "
          f"gross P&L {spike['gross'].iloc[0]:+.2f} pts (max loss capped at {-(spike['width'].iloc[0]-spike['credit'].iloc[0]):+.2f})")

    print("\nnet of a per-leg cost (2 legs at entry, held to settlement):")
    print(f"  {'cost/leg':9s} {'total P&L':>10s} {'avg/cycle':>10s} {'win rate':>9s} {'ret on risk':>12s}")
    risk = (r["width"] - r["credit"]).clip(lower=0.1).sum()
    for h in (0.0, 0.05, 0.10, 0.20):
        net = r["gross"] - 2 * h
        print(f"  {h:>5.2f}pt  {net.sum():>+10.2f} {net.mean():>+10.2f} {100*(net>0).mean():>8.0f}% "
              f"{100*net.sum()/risk:>11.1f}%")
    print("\nread: gross P&L is credit minus what the spread pays at settlement; the tail is capped by "
          "the long wing (see the spike row). 'ret on risk' = total P&L over summed max-loss capital. "
          "Small sample (monthly cycles, 1 year), close prices only -- a survivable net result would "
          "need real option bid-ask to confirm.")


if __name__ == "__main__":
    main()
