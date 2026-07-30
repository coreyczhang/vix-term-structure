"""Forward realized-volatility target, built from the tick mid path.

The target is strictly forward-looking: for an event at time t, RV over the open interval
(t, t+H] is the root of the summed squared log-mid returns of the events that fall inside
that window. Returns *into* t are excluded, so the target never sees the present or past. This
is the object we forecast; every predictor feature is backward-looking as of t.
"""
from __future__ import annotations

import numpy as np


def forward_rv(ts_ns: np.ndarray, mid: np.ndarray, horizon_s: float) -> np.ndarray:
    """Realized volatility over (t, t+H] for every event, from the tick mid path.

    ts_ns    event timestamps in nanoseconds, sorted ascending.
    mid      mid price per event (any positive scale; log returns are scale-free).
    horizon_s  forward window length in seconds.

    Returns an array of RV values; NaN where fewer than one event falls in the window
    (nothing to measure yet).
    """
    ts_ns = np.asarray(ts_ns, dtype="int64")
    mid = np.asarray(mid, dtype="float64")
    n = len(mid)

    rlog = np.zeros(n)
    good = (mid[1:] > 0) & (mid[:-1] > 0)
    rlog[1:][good] = np.log(mid[1:][good] / mid[:-1][good])
    rv2 = rlog ** 2

    csum = np.concatenate([[0.0], np.cumsum(rv2)])         # csum[k] = sum of rv2[:k]
    end = ts_ns + int(horizon_s * 1e9)
    j = np.searchsorted(ts_ns, end, side="right") - 1      # last event within the window
    idx = np.arange(n)
    fvar = csum[j + 1] - csum[idx + 1]                     # sum of rv2 over events (i, j]
    fvar = np.where(j > idx, fvar, np.nan)                 # need at least one event ahead
    return np.sqrt(np.clip(fvar, 0, None))


def log_rv_target(ts_ns, mid, horizon_s, seconds_until_close=None, eps=1e-9):
    """log(RV + eps) over (t, t+H], masked to rows whose full forward window is inside RTH."""
    rv = forward_rv(ts_ns, mid, horizon_s)
    if seconds_until_close is not None:
        rv = np.where(np.asarray(seconds_until_close) > horizon_s, rv, np.nan)
    return np.log(rv + eps)
