"""Guards: the target is genuinely forward-looking, and the arms detect a real flow signal."""
import numpy as np

from ofv.arms import run_arms
from ofv.forward_rv import forward_rv


def test_forward_rv_only_sees_the_future():
    # Two paths identical from index i onward but different before it. Forward RV at i must
    # be identical: the target cannot depend on the past.
    ts = (np.arange(50) * 1_000_000).astype("int64")  # 1ms spacing
    base = np.full(50, 100.0)
    a = base.copy(); a[:10] += np.array([0.5, -0.5] * 5)   # noisy past
    b = base.copy()                                        # calm past
    a[20:] = b[20:] = 100.0 + np.cumsum(np.full(30, 0.01))  # shared future
    ra = forward_rv(ts, a, horizon_s=0.03)
    rb = forward_rv(ts, b, horizon_s=0.03)
    assert np.allclose(ra[20], rb[20]), "forward RV at i changed when only the past changed"


def test_forward_rv_tracks_future_movement():
    # A calm stretch followed by a volatile stretch: forward RV just before the burst is
    # larger than deep inside the calm stretch.
    ts = (np.arange(200) * 1_000_000).astype("int64")
    mid = np.full(200, 100.0)
    rng = np.random.default_rng(0)
    mid[100:] = 100.0 + np.cumsum(rng.normal(0, 0.05, 100))
    rv = forward_rv(ts, mid, horizon_s=0.05)
    assert rv[95] > rv[10], "forward RV did not rise ahead of a volatility burst"


def test_flow_gain_positive_when_flow_predicts_vol():
    # Synthetic: HAR carries a weak signal, a flow feature carries a strong one. The
    # same-model flow gain must be clearly positive.
    rng = np.random.default_rng(1)
    n = 4000
    har = rng.normal(size=(n, 4))
    flow = rng.normal(size=(n, 15))
    y = 0.2 * har[:, 0] + 1.5 * flow[:, 0] + 0.3 * flow[:, 1] ** 2 + rng.normal(0, 0.3, n)
    tr, va = slice(0, 3000), slice(3000, n)
    Xh_tr, Xh_va = har[tr], har[va]
    Xf_tr, Xf_va = np.column_stack([har, flow])[tr], np.column_stack([har, flow])[va]
    res = run_arms(Xh_tr, Xh_va, Xf_tr, Xf_va, {"h": y[tr]}, {"h": y[va]})
    assert res[0].flow_gain > 0.1, f"flow gain not detected: {res[0].flow_gain}"
