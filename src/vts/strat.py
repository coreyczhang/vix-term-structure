"""A roll-aware backtester for positions in named VX contracts.

The one thing a VIX term-structure backtest has to get right is the roll. A naive backtest reads a
"front month" price series and differences it; on roll day that difference is not a P&L, it is the
gap between two different contracts, and it silently manufactures (or destroys) most of the
apparent carry. So this engine never differences a slot. It holds *named expiries*, prices those
same expiries the next day, and only then rolls -- charging a cost when it does.

Conventions, stated once so every number downstream is unambiguous:

- Positions are in contracts. A VX contract is $1,000 per VIX point.
- Positions for day t are chosen from information available at t-1's settlement. There is no
  same-bar decision anywhere in here.
- Return is P&L over the gross notional of the *unscaled* book, i.e. a constant capital allocation:
  r_t = PnL_t / sum_i |q0_i| P_i,t-1 M. A two-leg spread therefore has to earn its second leg's
  balance sheet, which is the honest comparison against a one-leg naked short rather than a
  flattering one. Using the unscaled book as the base is what makes a risk filter measurable: see
  the note in `run`.
- Costs are charged in VIX points per contract traded, on the actual turnover.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

MULT = 1000.0
A = 252

# Cost per contract in VIX points, one way. The outright VX bid-ask is one tick (0.05) wide and
# you cross half of it; the exchange-listed calendar spread quotes in 0.01 ticks and trades ~13% of
# outright volume, so rolling a spread as one ticket is genuinely cheaper than two legs.
COST_OUTRIGHT = 0.025
COST_SPREAD_LEG = 0.005


def settle_panel(long: pd.DataFrame) -> pd.DataFrame:
    """Dates x expiry settlement panel: the price lookup the engine trades against."""
    df = long[long["settle"] > 0].drop_duplicates(subset=["date", "expiry"], keep="last")
    return df.pivot(index="date", columns="expiry", values="settle").sort_index()


def oi_panel(long: pd.DataFrame, field: str = "open_interest") -> pd.DataFrame:
    df = long.drop_duplicates(subset=["date", "expiry"], keep="last")
    return df.pivot(index="date", columns="expiry", values=field).sort_index()


def run(panel: pd.DataFrame, target: pd.DataFrame, cost: float = 0.0,
        scale: pd.Series | None = None) -> pd.DataFrame:
    """Backtest a target book.

    `target` is a dates x expiry frame of desired contract counts, read as *the position to hold
    from that date's close into the next day*. `scale` optionally multiplies the whole book each day
    (for vol targeting or a risk filter); it too is applied as of the decision date.

    Return is P&L over the gross notional of the *unscaled* book -- a constant capital allocation,
    not the notional actually deployed. That distinction matters: normalising by deployed notional
    would make any uniform scale cancel out exactly (halve the position, halve the P&L, halve the
    denominator, same return), so a half-size risk filter would look identical to a full-size one.
    Against a fixed allocation, sizing down does what it should, and being gated flat earns zero
    rather than being dropped from the series.

    Returns a frame with the daily return, P&L in dollars, gross notional, contracts traded, and
    the cost paid.
    """
    panel = panel.reindex(target.index)
    T0 = target.reindex(columns=panel.columns).fillna(0.0)
    T = T0.mul(scale.reindex(T0.index).fillna(0.0), axis=0) if scale is not None else T0

    P = panel.to_numpy(dtype="float64")
    Q = T.to_numpy(dtype="float64")
    Q0 = T0.to_numpy(dtype="float64")
    n, _m = Q.shape
    ret = np.zeros(n)
    pnl = np.zeros(n)
    gross = np.zeros(n)
    traded = np.zeros(n)
    paid = np.zeros(n)

    for t in range(1, n):
        q = Q[t - 1]                                  # held from t-1 close into t
        p0, p1 = P[t - 1], P[t]
        # the capital base: the full-size book's notional at the same prices, so a scaled-down or
        # gated-off day is measured against the same allocation
        ref = (Q0[t - 1] != 0) & np.isfinite(p0)
        base = float((np.abs(Q0[t - 1][ref]) * p0[ref]).sum() * MULT)
        live = (q != 0) & np.isfinite(p0)
        if base <= 0:
            continue
        if live.any():
            # A leg whose contract has no print today has expired: mark it at its last known price,
            # i.e. no further P&L. That is what happens in practice -- final settlement is the last
            # mark and the buffer rule means we were never still holding it into expiry anyway.
            d = np.where(np.isfinite(p1) & live, p1 - p0, 0.0)
            pnl[t] = float((q[live] * d[live]).sum() * MULT)
            gross[t] = float((np.abs(q[live]) * p0[live]).sum() * MULT)
        dq = np.abs(Q[t] - q)
        dq[~np.isfinite(P[t])] = 0.0                  # cannot trade what does not print
        traded[t] = float(dq.sum())
        if cost:
            paid[t] = float(dq.sum() * cost * MULT)
            pnl[t] -= paid[t]
        ret[t] = pnl[t] / base

    out = pd.DataFrame({"ret": ret, "pnl": pnl, "gross": gross, "traded": traded, "cost": paid},
                       index=target.index)
    return out.iloc[1:]


def _empty_target(panel: pd.DataFrame, index) -> pd.DataFrame:
    return pd.DataFrame(0.0, index=index, columns=panel.columns)


def naked_short(panel: pd.DataFrame, fn: pd.DataFrame) -> pd.DataFrame:
    """Short one front contract, rolled on the buffer rule. The trade to beat."""
    T = _empty_target(panel, fn.index)
    for d, r in fn.iterrows():
        T.at[d, r["f_exp"]] = -1.0
    return T


def calendar(panel: pd.DataFrame, fn: pd.DataFrame, ratio: float | pd.Series = 1.0
             ) -> pd.DataFrame:
    """Short the front, long `ratio` of the next against it.

    ratio=1.0 is the exchange-listed calendar spread (one contract each way). A ratio below 1 leaves
    residual short-vol exposure; above 1 leaves residual long.
    """
    T = _empty_target(panel, fn.index)
    rr = (pd.Series(ratio, index=fn.index) if np.isscalar(ratio)
          else pd.Series(ratio).reindex(fn.index))
    for d, r in fn.iterrows():
        T.at[d, r["f_exp"]] = -1.0
        T.at[d, r["n_exp"]] = float(rr.at[d])
    return T


def pair_spread(panel: pd.DataFrame, sel: pd.DataFrame, near: int, far: int,
                ratio: float = 1.0) -> pd.DataFrame:
    """Short `near`, long `ratio` of `far`, on the tradable slots from `curve.select`."""
    T = _empty_target(panel, sel.index)
    for d, r in sel.iterrows():
        T.at[d, r[f"exp_{near}"]] = T.at[d, r[f"exp_{near}"]] - 1.0
        T.at[d, r[f"exp_{far}"]] = T.at[d, r[f"exp_{far}"]] + ratio
    return T


def level_scale(level: pd.Series, lo_pct: float = 0.5, min_hist: int = 500,
                off: float = 0.0) -> pd.Series:
    """Position scale from where the vol level sits in its OWN trailing history.

    Motivation: the calendar spread keeps residual short-exposure to the vol level (it is not
    beta-zero), so it profits when vol falls. Vol mean-reverts, so an elevated level is the state in
    which being short it pays. Selling vol when vol is already cheap is the bad state, and that is
    what an always-on sleeve does half the time.

    Deliberately crude: an expanding-window percentile with a fixed threshold, no fitted
    coefficients, so there is nothing here to overfit but the threshold itself. `off` is the scale
    applied when the level is below the threshold (0 steps fully aside).
    """
    pct = level.expanding(min_periods=min_hist).apply(
        lambda w: float((w[:-1] < w[-1]).mean()), raw=True)
    sc = pd.Series(np.where(pct >= lo_pct, 1.0, off), index=level.index)
    sc[pct.isna()] = 1.0                     # before there is history, run always-on
    return sc.shift(1)                        # decided at the prior close


def vol_target(ret: pd.Series, target: float = 0.12, win: int = 63, cap: float = 3.0,
               floor_vol: float = 0.02) -> pd.Series:
    """Leverage that aims the sleeve at `target` annual vol, using only past returns.

    Lagged by a day on purpose: the scale for tomorrow is computed from returns through today.
    """
    rv = ret.rolling(win, min_periods=max(20, win // 3)).std() * np.sqrt(A)
    lev = (target / rv.clip(lower=floor_vol)).clip(upper=cap)
    return lev.shift(1)


def crisis_windows() -> dict[str, tuple[str, str]]:
    """The episodes a short-vol sleeve has to survive. Any of these can end a career."""
    return {
        "Aug 2015 (China devaluation)": ("2015-08-17", "2015-09-04"),
        "Feb 2018 (Volmageddon)": ("2018-01-26", "2018-02-14"),
        "Q4 2018": ("2018-10-01", "2018-12-31"),
        "Mar 2020 (COVID)": ("2020-02-19", "2020-03-31"),
        "Feb 2021 (rates/meme)": ("2021-01-25", "2021-02-05"),
        "Jan 2022 (repricing)": ("2022-01-01", "2022-03-08"),
        "Aug 2024 (yen carry)": ("2024-07-31", "2024-08-09"),
        "Apr 2025 (tariff)": ("2025-04-02", "2025-04-30"),
    }
