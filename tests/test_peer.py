"""Guards for the cross-asset machinery: alignment is causal, constant-maturity is correct."""
import numpy as np

from ofv.align import asof_align
from ofv.peer import constant_maturity_level


def test_asof_uses_only_the_past():
    # Peer updates at t=0,10,20. An ES event at t=15 must see the t=10 value, not t=20.
    peer_ts = np.array([0, 10, 20], dtype="int64")
    peer_val = np.array([1.0, 2.0, 3.0])
    es_ts = np.array([5, 10, 15, 25], dtype="int64")
    out = asof_align(es_ts, peer_ts, peer_val)
    assert np.array_equal(out, [1.0, 2.0, 2.0, 3.0]), out


def test_asof_is_nan_before_first_peer_event():
    peer_ts = np.array([10, 20], dtype="int64")
    out = asof_align(np.array([5], dtype="int64"), peer_ts, np.array([1.0, 2.0]))
    assert np.isnan(out[0])


def test_asof_future_peer_values_do_not_leak():
    # Changing a peer value that lies AFTER the ES time must not change the aligned result.
    peer_ts = np.array([0, 10, 20], dtype="int64")
    es_ts = np.array([15], dtype="int64")
    a = asof_align(es_ts, peer_ts, np.array([1.0, 2.0, 3.0]))
    b = asof_align(es_ts, peer_ts, np.array([1.0, 2.0, 999.0]))  # only the future value changed
    assert a[0] == b[0] == 2.0


def test_constant_maturity_interpolates_in_variance_space():
    # front 10 days, next 40 days, target 30: w_front = (40-30)/(40-10) = 1/3.
    # Interpolation is in variance: sqrt(w*front^2 + (1-w)*next^2), not the vol average.
    cm = constant_maturity_level(front=12.0, nxt=18.0, front_dte=10.0, next_dte=40.0,
                                 target_days=30.0)
    expected = (1 / 3 * 12.0**2 + 2 / 3 * 18.0**2) ** 0.5
    assert abs(cm - expected) < 1e-9


def test_constant_maturity_does_not_undershoot_the_vol_average():
    # Variance-space interpolation must sit at or above the naive vol average (concavity fix).
    cm = constant_maturity_level(front=12.0, nxt=18.0, front_dte=10.0, next_dte=40.0,
                                 target_days=30.0)
    vol_average = 1 / 3 * 12.0 + 2 / 3 * 18.0
    assert cm > vol_average


def test_constant_maturity_clips_outside_the_bracket():
    # target below both expiries: weight clips so it does not extrapolate past the front.
    cm = constant_maturity_level(front=15.0, nxt=20.0, front_dte=35.0, next_dte=60.0,
                                 target_days=30.0)
    assert cm == 15.0
