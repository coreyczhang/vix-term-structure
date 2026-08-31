"""Rebuild the point-in-time VX term structure from per-contract settlements.

Everything downstream reads the curve through here, so the point-in-time discipline lives in one
place: on date d we only ever look at contracts that were still live on d, priced at that day's
official settlement, and any decision for d+1 uses d's values.

Two method notes that matter:

*Variance space.* A VIX future is a forward on the 30-day implied *variance* of the S&P, quoted in
vol points. Interpolating two vols linearly to get a constant-maturity vol is therefore slightly
wrong -- the additive quantity is variance x time. `constant_maturity` interpolates total variance
and converts back, which is the convention the firm uses for anything vol-related.

*Roll buffer.* The last few days of a VIX contract's life are a poor thing to trade: the settlement
converges to a single SPX-options print and liquidity migrates to the next month. `front_next`
takes a buffer (default: skip a contract with 2 or fewer trading days left) so the backtest is not
harvesting a convergence artifact it could never have executed.
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

MULT = 1000.0        # VX futures: $1,000 per VIX point
A = 252              # trading days a year
MAXK = 9             # contracts out along the chain we keep


def load(data_dir: str) -> pd.DataFrame:
    return pd.read_parquet(os.path.join(data_dir, "vx_curve.parquet"))


def matrix(long: pd.DataFrame, maxk: int = MAXK, min_oi: int = 0) -> dict[str, pd.DataFrame]:
    """Long contract-days -> aligned matrices, column k = the k-th nearest live contract.

    Returns settle / dte / oi / volume / expiry, all indexed by trade date with columns 0..maxk-1.
    A contract counts as live on d if its expiry is on or after d.
    """
    df = long.copy()
    df = df[df["settle"] > 0]
    if min_oi:
        df = df[df["open_interest"] >= min_oi]
    df["dte"] = (df["expiry"] - df["date"]).dt.days
    df = df[df["dte"] >= 0]
    # A contract-day can appear twice if Cboe reposts; keep the later-written row.
    df = df.drop_duplicates(subset=["date", "expiry"], keep="last")
    df["k"] = df.groupby("date")["expiry"].rank(method="first").astype(int) - 1
    df = df[df["k"] < maxk]

    out = {}
    for field in ("settle", "dte", "open_interest", "volume"):
        out[field] = df.pivot(index="date", columns="k", values=field).sort_index()
    out["expiry"] = df.pivot(index="date", columns="k", values="expiry").sort_index()
    for v in out.values():
        v.columns = [int(c) for c in v.columns]
    out["oi"] = out.pop("open_interest")
    return out


def trading_dte(dte: pd.DataFrame, expiry: pd.DataFrame, cal: pd.DatetimeIndex) -> pd.DataFrame:
    """Business days to expiry on the actual trading calendar (not calendar days)."""
    pos = pd.Series(np.arange(len(cal)), index=cal)
    out = pd.DataFrame(index=dte.index, columns=dte.columns, dtype="float64")
    here = pos.reindex(dte.index).to_numpy()
    for k in dte.columns:
        e = expiry[k]
        # expiry itself may not be in cal (holiday-shifted); searchsorted gives the next index
        ei = np.searchsorted(cal.to_numpy(), e.to_numpy(), side="left").astype("float64")
        ei[pd.isna(e).to_numpy()] = np.nan
        out[k] = ei - here
    return out


def constant_maturity(settle: pd.DataFrame, dte: pd.DataFrame, target: int = 30) -> pd.Series:
    """Constant-maturity VIX future at `target` calendar days, interpolated in variance space.

    Finds the bracketing pair of contracts and interpolates total variance (v^2 * t) linearly in
    t, then converts back to a vol. Extrapolates from the nearest pair when the target sits
    outside the live chain (rare: only when the front has more than `target` days left).
    """
    S, D = settle.to_numpy(dtype="float64"), dte.to_numpy(dtype="float64")
    n = len(settle)
    out = np.full(n, np.nan)
    for i in range(n):
        s, d = S[i], D[i]
        m = ~np.isnan(s) & ~np.isnan(d) & (d > 0)
        if m.sum() < 2:
            continue
        s, d = s[m], d[m]
        o = np.argsort(d)
        s, d = s[o], d[o]
        j = int(np.searchsorted(d, target))
        j = min(max(j, 1), len(d) - 1)          # bracket, clamped to a valid adjacent pair
        t0, t1, v0, v1 = d[j - 1], d[j], s[j - 1], s[j]
        w0, w1 = (v0 ** 2) * t0, (v1 ** 2) * t1  # total variance
        w = w0 + (w1 - w0) * (target - t0) / (t1 - t0)
        out[i] = np.sqrt(max(w, 0.0) / target)
    return pd.Series(out, index=settle.index, name=f"cm{target}")


def front_next(cur: dict[str, pd.DataFrame], buffer_days: int = 2, cal=None) -> pd.DataFrame:
    """Pick the tradable front and next contract on each date, respecting a roll buffer.

    The front is the nearest contract with more than `buffer_days` trading days left; the next is
    the one after it. Returns settle/dte/oi/volume/expiry for both legs plus the roll flag: True on
    a date where the chosen front expiry differs from the prior date's, i.e. the day we roll.
    """
    settle, dte, expiry = cur["settle"], cur["dte"], cur["expiry"]
    tdte = trading_dte(dte, expiry, cal if cal is not None else settle.index)
    ks = list(settle.columns)
    rows = []
    for d in settle.index:
        avail = [k for k in ks if not pd.isna(settle.at[d, k]) and tdte.at[d, k] > buffer_days]
        if len(avail) < 2:
            rows.append({})
            continue
        f, n = avail[0], avail[1]
        rows.append({
            "f_settle": settle.at[d, f], "n_settle": settle.at[d, n],
            "f_dte": dte.at[d, f], "n_dte": dte.at[d, n],
            "f_tdte": tdte.at[d, f], "n_tdte": tdte.at[d, n],
            "f_oi": cur["oi"].at[d, f], "n_oi": cur["oi"].at[d, n],
            "f_vol": cur["volume"].at[d, f], "n_vol": cur["volume"].at[d, n],
            "f_exp": expiry.at[d, f], "n_exp": expiry.at[d, n],
        })
    out = pd.DataFrame(rows, index=settle.index).dropna(subset=["f_settle", "n_settle"])
    out["roll"] = out["f_exp"] != out["f_exp"].shift(1)
    out.loc[out.index[0], "roll"] = False
    out["slope"] = out["n_settle"] - out["f_settle"]
    out["slope_pct"] = out["slope"] / out["f_settle"]
    return out


def select(cur: dict[str, pd.DataFrame], slots, buffer_days: int = 2, cal=None) -> pd.DataFrame:
    """Tradable contracts at the requested chain positions, after the roll buffer.

    "Tradable slot j" means the j-th contract that still has more than `buffer_days` trading days
    left, so slot 0 is the front we would actually trade rather than whichever contract expires
    tomorrow. Returns settle/dte/oi/volume/expiry per requested slot, suffixed by slot number, so a
    caller can build any pair of legs off one call. `front_next` is the (0, 1) special case.
    """
    settle, dte, expiry = cur["settle"], cur["dte"], cur["expiry"]
    tdte = trading_dte(dte, expiry, cal if cal is not None else settle.index)
    ks = list(settle.columns)
    slots = list(slots)
    rows = []
    for d in settle.index:
        avail = [k for k in ks if not pd.isna(settle.at[d, k]) and tdte.at[d, k] > buffer_days]
        if len(avail) <= max(slots):
            rows.append({})
            continue
        r = {}
        for j in slots:
            k = avail[j]
            r[f"settle_{j}"] = settle.at[d, k]
            r[f"dte_{j}"] = dte.at[d, k]
            r[f"tdte_{j}"] = tdte.at[d, k]
            r[f"oi_{j}"] = cur["oi"].at[d, k]
            r[f"vol_{j}"] = cur["volume"].at[d, k]
            r[f"exp_{j}"] = expiry.at[d, k]
        rows.append(r)
    out = pd.DataFrame(rows, index=settle.index)
    return out.dropna(subset=[f"settle_{j}" for j in slots])


def rolling_index(cur: dict[str, pd.DataFrame], lo: int, rungs: int,
                  cal: pd.DatetimeIndex | None = None) -> pd.DataFrame:
    """Synthetic constant-maturity futures index -- the ETP replica.

    This is the S&P VIX futures index construction the vol ETPs track: hold a ladder of `rungs`
    consecutive contracts starting at slot `lo`, and each business day roll a slice of the nearest
    rung out to the far end so the basket's maturity stays put.

    The weights fall out of one self-consistency requirement. Let f be the fraction of the current
    roll period still remaining, where the period ends when the *front month* expires and the whole
    chain re-indexes down by one. Hold rungs+1 contracts, slots lo..lo+rungs, with

        w[lo] = f/rungs,   w[lo+1 .. lo+rungs-1] = 1/rungs,   w[lo+rungs] = (1-f)/rungs

    At f=0 the chain shifts and the far rung's (1-f)/rungs = 1/rungs becomes an interior rung while
    the new nearest rung inherits weight 1/rungs, which is what f=1 asks for. So the ladder is
    continuous across the roll, which is the property that makes it a constant-maturity index.
    VXX is (lo=0, rungs=1) -- exactly the published front/second-month rule. VXZ and VIXM are
    (lo=3, rungs=4), the 4th through 7th month.

    Why bother when we can just download VXX? Because the traded ETP only exists from 2018 (VXX)
    or 2011 (VIXM), and both sit mostly inside the calm window that was this project's biggest
    caveat. The synthetic runs from 2013 on the same curve every other result uses, so the ETP
    sleeve can finally be tested through Feb-2018 and Mar-2020 on a consistent basis. `curve_build.py`
    validates it against the real prices where they overlap.

    Returns the daily excess return of the basket and its weighted days-to-expiry.
    """
    settle, dte, expiry = cur["settle"], cur["dte"], cur["expiry"]
    cal = settle.index if cal is None else cal
    tdte = trading_dte(dte, expiry, cal)
    idx = settle.index
    ks = [k for k in range(lo, lo + rungs + 1) if k in settle.columns]
    if len(ks) < rungs + 1:
        raise ValueError(f"chain too short for a {rungs}-rung ladder at slot {lo}")

    ret = np.full(len(idx), np.nan)
    wdte = np.full(len(idx), np.nan)
    prev_w = prev_exp = prev_s = None
    for i, d in enumerate(idx):
        s = {k: settle.at[d, k] for k in ks if not pd.isna(settle.at[d, k])}
        # the roll clock is the front month's remaining life, since that is what re-indexes the
        # chain -- not the nearest rung of this particular ladder
        dr, nx = tdte.at[d, 0], tdte.at[d, 1] if 1 in tdte.columns else np.nan
        period = nx - dr
        if len(s) < len(ks) or pd.isna(dr) or pd.isna(period) or period <= 0:
            prev_w = None
            continue
        f = min(max(dr / period, 0.0), 1.0)
        w = {k: 1.0 / rungs for k in ks}
        w[ks[0]] = f / rungs
        w[ks[-1]] = (1.0 - f) / rungs

        if prev_w is not None:
            # value yesterday's basket at today's prices, matching legs on expiry so that a chain
            # re-index is handled as the same contracts rather than the same slots
            byexp = {expiry.at[d, k]: settle.at[d, k] for k in settle.columns
                     if not pd.isna(settle.at[d, k])}
            num = den = 0.0
            ok = True
            for k, wk in prev_w.items():
                e = prev_exp[k]
                if wk <= 0:
                    continue
                if e not in byexp or pd.isna(prev_s.get(k)):
                    ok = False
                    break
                num += wk * byexp[e]
                den += wk * prev_s[k]
            if ok and den > 0:
                ret[i] = num / den - 1.0
        wdte[i] = sum(w[k] * dte.at[d, k] for k in ks)
        prev_w, prev_exp, prev_s = w, {k: expiry.at[d, k] for k in ks}, dict(s)

    return pd.DataFrame({"ret": ret, "wdte": wdte}, index=idx)
