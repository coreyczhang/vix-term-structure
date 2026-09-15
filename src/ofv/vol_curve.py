"""The realized-volatility term structure at packet frequency, and its noise decomposition.

Two objects, both built from a tick price path rather than from the store's precomputed
columns, so the horizon ladder is not limited to the four rungs the store happens to carry.

    rv_ladder     trailing realized vol at a ladder of horizons, per event
    curve_shape   that ladder reduced to level, slope and curvature

The reduction is the same one a yield curve gets, and the same one PC1 and PC2 give on the VIX
futures curve in the term-structure half of this repo. Level is what HAR already uses. Slope is
the part HAR does not see. Under constant volatility RV scales as the square root of the horizon,
so the slope of log-RV against log-horizon sits at 0.5. Above 0.5 the long windows hold
proportionally more movement than the short ones, meaning the market was busier a while ago than
it is now. Below 0.5 means the reverse. Those are opposite execution decisions at the same level
of volatility.

The noise decomposition uses a second price path. Realized variance of the mid is inflated at
packet frequency by bid-ask bounce, and MSP is a denoised fair value that sits inside the
spread, so RV(mid) - RV(MSP) at each horizon estimates how much of the observed volatility at
that scale is flicker rather than signal. Standard volatility signature plots make the same
measurement against sampling frequency; the MSP version is what makes it Hull's rather than
textbook.
"""
from __future__ import annotations

import numpy as np

EPS = 1e-12


def trailing_rv(ts_ns, px, horizon_s: float) -> np.ndarray:
    """Realized vol over the closed window [t-H, t] for every event.

    Squared log returns are attributed to the event that ends them, so a return counts toward
    the window that contains its endpoint. Strictly backward-looking: event i uses nothing
    after ts[i]. NaN where fewer than two events fall in the window.
    """
    ts_ns = np.asarray(ts_ns, dtype="int64")
    px = np.asarray(px, dtype="float64")
    n = len(px)

    rlog = np.zeros(n)
    good = (px[1:] > 0) & (px[:-1] > 0)
    rlog[1:][good] = np.log(px[1:][good] / px[:-1][good])
    csum = np.concatenate([[0.0], np.cumsum(rlog ** 2)])

    idx = np.arange(n)
    lo = np.searchsorted(ts_ns, ts_ns - int(horizon_s * 1e9), side="left")
    var = csum[idx + 1] - csum[lo]
    return np.where(idx - lo >= 1, np.sqrt(np.clip(var, 0.0, None)), np.nan)


def rv_ladder(ts_ns, px, horizons) -> dict[float, np.ndarray]:
    """trailing_rv at each horizon in seconds, keyed by horizon."""
    return {float(h): trailing_rv(ts_ns, px, h) for h in horizons}


def curve_shape(ladder: dict[float, np.ndarray], eps: float = EPS):
    """Reduce an RV ladder to level, slope and curvature per event.

    A quadratic is fitted across log-horizon to log-RV, one fit per event, solved in closed
    form from the design matrix rather than looped. The coefficients are

        level      log-RV at the middle of the ladder (the intercept, centred)
        slope      d log-RV / d log-horizon, so how fast vol grows with the window
        curvature  the quadratic term

    Centring log-horizon before fitting makes level and slope close to orthogonal, which
    matters because the point is to separate the shape from the level HAR already has.
    """
    hs = np.array(sorted(ladder), dtype="float64")
    y = np.column_stack([np.log(np.clip(ladder[h], eps, None)) for h in hs])

    x = np.log(hs)
    x = x - x.mean()
    A = np.column_stack([np.ones_like(x), x, x ** 2])
    coef = y @ np.linalg.pinv(A).T                      # (n, 3)

    bad = ~np.isfinite(y).all(axis=1)
    coef[bad] = np.nan
    return coef[:, 0], coef[:, 1], coef[:, 2]


def noise_ladder(ts_ns, px_obs, px_clean, horizons) -> dict[float, np.ndarray]:
    """RV(observed) - RV(denoised) at each horizon: the microstructure-noise term structure.

    Positive means the observed path carries variance the denoised path does not, which is
    bounce rather than information. Both paths are sampled on the same event grid, so the
    difference is not a sampling artefact.
    """
    a = rv_ladder(ts_ns, px_obs, horizons)
    b = rv_ladder(ts_ns, px_clean, horizons)
    return {h: a[h] - b[h] for h in a}


def pca_shares(ladder: dict[float, np.ndarray], eps: float = EPS):
    """Variance shares of the principal components of log-RV across the ladder.

    Reported to say how much of the curve's movement is level and how much is shape, the same
    way PC1 and PC2 are reported on the VIX futures curve.
    """
    hs = sorted(ladder)
    y = np.column_stack([np.log(np.clip(ladder[h], eps, None)) for h in hs])
    y = y[np.isfinite(y).all(axis=1)]
    y = y - y.mean(axis=0)
    if len(y) < len(hs) + 1:
        return np.full(len(hs), np.nan)
    ev = np.linalg.svd(y, full_matrices=False)[1] ** 2
    return ev / ev.sum()


def trailing_bipower(ts_ns, px, horizon_s: float) -> np.ndarray:
    """Bipower variation over [t-H, t]: a jump-robust stand-in for realized variance.

    BV = (pi/2) * sum |r_i| * |r_{i-1}| over the window. Products of adjacent absolute
    returns are insensitive to a single large move, where squaring is not, so BV estimates the
    continuous part of the variation and RV minus BV estimates the jump part.

    Needed here because realized variance on this store is jump-dominated: on 2026-04-08 the ten
    largest of about four million one-event returns carry 59% of the session's RV. A ladder built
    on RV alone is partly a jump detector, and jumps are much less persistent than continuous
    volatility, so the two are worth separating before forecasting.
    """
    ts_ns = np.asarray(ts_ns, dtype="int64")
    px = np.asarray(px, dtype="float64")
    n = len(px)

    rabs = np.zeros(n)
    good = (px[1:] > 0) & (px[:-1] > 0)
    rabs[1:][good] = np.abs(np.log(px[1:][good] / px[:-1][good]))
    prod = np.zeros(n)
    prod[1:] = rabs[1:] * rabs[:-1]
    csum = np.concatenate([[0.0], np.cumsum(prod)])

    idx = np.arange(n)
    lo = np.searchsorted(ts_ns, ts_ns - int(horizon_s * 1e9), side="left")
    bv = (np.pi / 2.0) * (csum[idx + 1] - csum[lo])
    return np.where(idx - lo >= 2, np.sqrt(np.clip(bv, 0.0, None)), np.nan)


def jump_split(ts_ns, px, horizon_s: float, eps: float = EPS):
    """(continuous, jump) parts of the variation over [t-H, t], both as vols.

    continuous is bipower variation; jump is the positive part of RV squared minus BV squared.
    """
    rv = trailing_rv(ts_ns, px, horizon_s)
    bv = trailing_bipower(ts_ns, px, horizon_s)
    jump = np.sqrt(np.clip(rv ** 2 - bv ** 2, 0.0, None))
    return bv, jump

def _window_bounds(ts_ns, horizon_s: float):
    """Start index of the trailing window [t-H, t] for every event, and the event index."""
    idx = np.arange(len(ts_ns))
    lo = np.searchsorted(ts_ns, ts_ns - int(horizon_s * 1e9), side="left")
    return idx, lo


def _log_returns(px):
    px = np.asarray(px, dtype="float64")
    r = np.zeros(len(px))
    good = (px[1:] > 0) & (px[:-1] > 0)
    r[1:][good] = np.log(px[1:][good] / px[:-1][good])
    return r


def trailing_semivar(ts_ns, px, horizon_s: float):
    """(downside, upside) realized vol over [t-H, t], split by the sign of each return.

    Total realized variance throws away the sign. Downside and upside variation are not
    interchangeable: falling markets and rising markets of the same size predict different
    amounts of future movement, and the asymmetry is one of the more replicated results in the
    realized-volatility literature. The ladder in the store carries only the total, so this is
    information it cannot express at any horizon.
    """
    ts_ns = np.asarray(ts_ns, dtype="int64")
    r = _log_returns(px)
    neg = np.where(r < 0, r ** 2, 0.0)
    pos = np.where(r > 0, r ** 2, 0.0)
    cn = np.concatenate([[0.0], np.cumsum(neg)])
    cp = np.concatenate([[0.0], np.cumsum(pos)])
    idx, lo = _window_bounds(ts_ns, horizon_s)
    ok = idx - lo >= 1
    return (np.where(ok, np.sqrt(np.clip(cn[idx + 1] - cn[lo], 0.0, None)), np.nan),
            np.where(ok, np.sqrt(np.clip(cp[idx + 1] - cp[lo], 0.0, None)), np.nan))


def trailing_quarticity(ts_ns, px, horizon_s: float) -> np.ndarray:
    """Realized quarticity over [t-H, t], returned in volatility units as RQ ** 0.25.

    RQ = (n / 3) * sum r ** 4 estimates the variance of the realized-variance estimate itself.
    A realized vol computed off few events, or off one large move, is measured imprecisely, and
    a forecaster that treats a noisy reading the same as a clean one attenuates its own
    coefficient. HAR-Q is the standard fix and it scales the RV term by the square root of RQ,
    so the product below is supplied alongside the level for a tree to use directly.
    """
    ts_ns = np.asarray(ts_ns, dtype="int64")
    r = _log_returns(px)
    c = np.concatenate([[0.0], np.cumsum(r ** 4)])
    idx, lo = _window_bounds(ts_ns, horizon_s)
    n = idx - lo
    rq = np.where(n >= 1, (n / 3.0) * (c[idx + 1] - c[lo]), np.nan)
    return np.clip(rq, 0.0, None) ** 0.25


def trailing_intensity(ts_ns, horizon_s: float) -> np.ndarray:
    """Number of events in [t-H, t].

    The clock the store runs on is the packet, not the second, so the same wall-clock window
    holds very different amounts of trading at different times. Event intensity is the only
    feature here that does not come off the price path at all, which makes it the useful test of
    whether the ladder result is about volatility or about activity.
    """
    ts_ns = np.asarray(ts_ns, dtype="int64")
    idx, lo = _window_bounds(ts_ns, horizon_s)
    return (idx - lo).astype("float64")
