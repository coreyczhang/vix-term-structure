"""Align a peer instrument onto ES event times, backward-looking only.

To use a peer feature (VIX level, VX order flow) as an input for an ES prediction at time t,
we need the peer's state as of t, using only peer data with a timestamp at or before t. ES and
the peer tick at different, irregular times on different venue clocks, so this is an as-of join:
for each ES event, take the most recent peer value at or before it. Anything later would be a
lookahead, which is the failure mode that makes results fall apart out of sample.
"""
from __future__ import annotations

import numpy as np


def asof_align(es_ts_ns: np.ndarray, peer_ts_ns: np.ndarray, peer_values: np.ndarray):
    """As-of join: for each ES timestamp, the peer value from the latest peer event at or before.

    es_ts_ns     ES event timestamps in nanoseconds.
    peer_ts_ns   peer event timestamps in nanoseconds, sorted ascending.
    peer_values  peer values, shape (n_peer,) or (n_peer, k).

    Returns the aligned peer values, shape (len(es_ts), ) or (len(es_ts), k). Rows with no peer
    event at or before the ES time are NaN. The result never uses a peer event after the ES time.
    """
    es_ts_ns = np.asarray(es_ts_ns, dtype="int64")
    peer_ts_ns = np.asarray(peer_ts_ns, dtype="int64")
    peer_values = np.asarray(peer_values, dtype="float64")

    # index of the last peer event with peer_ts <= es_ts; -1 means none yet
    pos = np.searchsorted(peer_ts_ns, es_ts_ns, side="right") - 1
    valid = pos >= 0

    out_shape = (len(es_ts_ns),) if peer_values.ndim == 1 else (len(es_ts_ns), peer_values.shape[1])
    out = np.full(out_shape, np.nan)
    out[valid] = peer_values[pos[valid]]
    return out
