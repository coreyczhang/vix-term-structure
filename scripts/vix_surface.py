"""Build the VIX implied-vol surface from the options daily bars, and read what it says.

For each option (date, expiry, strike, call/put) with a daily close, the forward is the VIX futures
curve interpolated to that expiry (from vx_term/). Implied vol is backed out with Black-76 (European,
forward = the future, discounting ~0). From the surface we read:
  - vol-of-vol: the ATM implied vol of VIX itself (how much the market thinks vol will move),
  - the IV term structure: ATM IV by expiry,
  - the skew: how much richer upside VIX calls (crash protection) are than at-the-money,
  - a tail-hedge cost: what an out-of-the-money VIX call costs, as a read on crash-insurance pricing.

    uv run python scripts/vix_surface.py
"""
from __future__ import annotations

import os
import re

import numpy as np
import pandas as pd
from scipy.stats import norm

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VXDIR = os.path.join(REPO, "vx_term")
OPTDIR = os.path.join(REPO, "vix_opt")
MONTHLY = re.compile(r"^VX/[FGHJKMNQUVXZ][0-9]$")
OSI = re.compile(r"(\d{6})([CP])(\d{8})\s*$")
A = 252
SQ = np.sqrt(A)


def vix_future_curve():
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
    dfo["ddays"] = (pd.to_datetime(dfo["exp"]) - pd.to_datetime(dfo["date"])).dt.days
    dfo = dfo[dfo["ddays"] > 0]
    curve = {d: (g["ddays"].to_numpy(), g["close"].to_numpy())
             for d, g in dfo.sort_values("ddays").groupby("date")}
    return curve


def implied_vol(F, K, T, price, cp):
    intrinsic = np.maximum(cp * (F - K), 0.0)
    ok = (price > intrinsic + 1e-6) & (F > 0) & (K > 0) & (T > 0) & (price < F)
    lo = np.full(len(F), 1e-3)
    hi = np.full(len(F), 8.0)
    for _ in range(70):
        mid = 0.5 * (lo + hi)
        sq = mid * np.sqrt(T)
        d1 = (np.log(F / K) + 0.5 * mid * mid * T) / sq
        d2 = d1 - sq
        val = cp * (F * norm.cdf(cp * d1) - K * norm.cdf(cp * d2))
        up = val > price
        hi = np.where(up, mid, hi)
        lo = np.where(up, lo, mid)
    iv = 0.5 * (lo + hi)
    return np.where(ok, iv, np.nan)


def main():
    o = pd.read_parquet(os.path.join(OPTDIR, "vix_opt_ohlcv_1d.parquet"),
                        columns=["close", "volume", "symbol"])
    _idx = pd.to_datetime(o.index)
    o["date"] = _idx.tz_localize(None) if _idx.tz is not None else _idx
    m = o["symbol"].astype(str).str.extract(OSI)
    o = o.assign(yymmdd=m[0], cp=m[1], strike=pd.to_numeric(m[2], errors="coerce") / 1000.0).dropna(subset=["yymmdd"])
    o["exp"] = pd.to_datetime("20" + o["yymmdd"], format="%Y%m%d")
    o["T"] = (o["exp"] - o["date"]).dt.days / 365.25
    o = o[(o["T"] > 0) & (o["strike"] > 0) & (o["close"] > 0)]

    curve = vix_future_curve()
    F = np.full(len(o), np.nan)
    ds = o["date"].dt.strftime("%Y%m%d").to_numpy()
    dd = ((o["exp"] - o["date"]).dt.days).to_numpy()
    for i, (d, dday) in enumerate(zip(ds, dd)):
        c = curve.get(d)
        if c is not None:
            F[i] = np.interp(dday, c[0], c[1])       # forward = futures curve interp'd to expiry
    o["F"] = F
    o = o[o["F"] > 0].copy()

    cp = np.where(o["cp"].to_numpy() == "C", 1.0, -1.0)
    o["iv"] = implied_vol(o["F"].to_numpy(), o["strike"].to_numpy(), o["T"].to_numpy(),
                          o["close"].to_numpy(), cp)
    o["mny"] = o["strike"] / o["F"]                  # moneyness K/F
    s = o.dropna(subset=["iv"])
    s = s[(s["iv"] > 0.05) & (s["iv"] < 6.0)]
    print(f"surface built: {len(s):,} option-day IVs, {s['date'].dt.date.nunique()} days, "
          f"{s['exp'].dt.date.nunique()} expiries\n")

    # ATM IV per (date, expiry): IV of the strike nearest the forward
    atm = (s.assign(d=(s["mny"] - 1).abs()).sort_values("d")
             .groupby(["date", "exp"], as_index=False).first())
    atm["dd"] = (atm["exp"] - atm["date"]).dt.days
    print("vol-of-vol (ATM implied vol of VIX): mean %.0f%%  median %.0f%%  range %.0f-%.0f%%"
          % (atm["iv"].mean()*100, atm["iv"].median()*100, atm["iv"].quantile(.1)*100, atm["iv"].quantile(.9)*100))

    print("\nIV term structure (mean ATM IV by expiry bucket):")
    for lo, hi, lbl in [(0, 25, "<1m"), (25, 45, "~1m"), (45, 80, "2-3m"), (80, 400, "3m+")]:
        b = atm[(atm["dd"] >= lo) & (atm["dd"] < hi)]
        if len(b):
            print(f"  {lbl:5s} ({lo:>3d}-{hi:<3d}d)  ATM IV {b['iv'].mean()*100:5.0f}%   n={len(b)}")

    print("\nskew: mean IV by moneyness bucket, near-dated (<45d), vs ATM")
    near = s[(s["exp"] - s["date"]).dt.days < 45]
    atm_near = near.assign(d=(near["mny"]-1).abs()).sort_values("d").groupby(["date","exp"]).first()["iv"].mean()
    for lo, hi, lbl in [(0.7, 0.9, "0.7-0.9F (downside puts)"), (0.9, 1.1, "~ATM"),
                        (1.2, 1.5, "1.2-1.5F (upside calls)"), (1.5, 2.5, "1.5F+ (deep OTM calls)")]:
        b = near[(near["mny"] >= lo) & (near["mny"] < hi)]
        if len(b):
            print(f"  {lbl:26s} IV {b['iv'].mean()*100:5.0f}%   ({b['iv'].mean()-atm_near:+.2f} vs ATM)")

    print("\ntail-hedge read: a ~1-month VIX call ~1.5x forward (protection against a vol spike)")
    th = near[(near["cp"] == "C") & (near["mny"].between(1.4, 1.6))]
    if len(th):
        print(f"  mean price {th['close'].mean():.2f} pts | mean IV {th['iv'].mean()*100:.0f}% | "
              f"cost ~{(th['close']/th['F']).mean()*100:.1f}% of forward, per month of cover")
    print("\nread: this is the surface the futures curve does not contain. High call skew = crash "
          "protection is richly priced (an overlay could sell it); the ATM level is vol-of-vol; the "
          "term-structure slope is a regime read. First pass, Black-76, r=0.")


if __name__ == "__main__":
    main()
