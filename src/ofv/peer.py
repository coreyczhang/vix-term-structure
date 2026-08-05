"""Peer-instrument features for the cross-asset step.

Two peer signals, per the plan discussed with Petri:
  1. A constant-maturity VIX level, interpolated from the two VIX futures that bracket a fixed
     horizon (30 days by default).
  2. Peer order-flow features, for example VX order flow, reused from the same flow block.

Both are meant to be aligned onto ES event times with a backward-looking as-of join (align.py),
so an ES prediction at time t only uses peer data available at or before t. This module holds
the math; the Databento field mapping is a thin adapter to add once the feed format is known.
"""
from __future__ import annotations

import numpy as np

from .align import asof_align


def constant_maturity_level(front, nxt, front_dte, next_dte, target_days: float = 30.0):
    """Blend the two bracketing futures into a constant-maturity level, in VARIANCE space.

    The volatility term structure is concave, so averaging the two vols directly undershoots
    the true level (the reverse of Jensen's inequality). Variance is additive, so interpolate
    in variance and convert back to volatility:
        w_front = (next_dte - target_days) / (next_dte - front_dte)
        cm      = sqrt(w_front * front**2 + (1 - w_front) * next**2)
    The weight sets the blended days-to-expiry to target_days, and clips to [0, 1] when
    target_days falls outside the two expiries (for example right after a roll). See Carr and
    Wu, "A Tale of Two Indices".
    """
    front = np.asarray(front, "float64")
    nxt = np.asarray(nxt, "float64")
    fd = np.asarray(front_dte, "float64")
    nd = np.asarray(next_dte, "float64")
    denom = nd - fd
    w = np.where(denom != 0, (nd - target_days) / denom, 1.0)
    w = np.clip(w, 0.0, 1.0)
    return np.sqrt(w * front**2 + (1.0 - w) * nxt**2)


def align_peer_to_es(es_ts_ns, peer_ts_ns, peer_values):
    """As-of align peer values onto ES event times (backward-looking, no lookahead)."""
    return asof_align(es_ts_ns, peer_ts_ns, peer_values)
