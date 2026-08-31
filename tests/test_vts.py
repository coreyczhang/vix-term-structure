"""Unit tests for the vol term-structure engine.

These target the two places a VIX backtest usually goes wrong quietly: the roll (differencing a
contract slot instead of holding a named expiry, which manufactures carry that was never there) and
the constant-maturity blend (interpolating vols instead of variances). Both are tested against hand
-computed answers rather than against the pipeline's own output.
"""
from __future__ import annotations

import datetime as dt
import os
import sys

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from vts import cboe, curve, stats, strat


def test_vx_expiry_matches_known_dates():
    # VIX futures settle the Wednesday 30 days before the following month's third Friday.
    assert cboe.vx_expiry(2019, 1) == dt.date(2019, 1, 16)
    assert cboe.vx_expiry(2020, 3) == dt.date(2020, 3, 18)
    assert cboe.vx_expiry(2018, 2) == dt.date(2018, 2, 14)   # Volmageddon's contract
    assert cboe.third_friday(2018, 3) == dt.date(2018, 3, 16)


def test_constant_maturity_interpolates_in_variance_not_vol():
    # two contracts at 10 and 50 days, 20 and 30 vol. At 30 days the variance-space answer is
    # sqrt((v0^2*t0 + (v1^2*t1 - v0^2*t0) * (30-10)/(50-10)) / 30), which is NOT the vol midpoint 25.
    settle = pd.DataFrame({0: [20.0], 1: [30.0]}, index=[pd.Timestamp("2020-01-02")])
    dte = pd.DataFrame({0: [10.0], 1: [50.0]}, index=[pd.Timestamp("2020-01-02")])
    got = curve.constant_maturity(settle, dte, 30).iloc[0]
    w0, w1 = 400 * 10, 900 * 50
    want = np.sqrt((w0 + (w1 - w0) * 0.5) / 30)
    assert got == pytest.approx(want, rel=1e-12)
    assert got != pytest.approx(25.0, rel=1e-3)


def _toy():
    """Two contracts, a roll in the middle, prices chosen so the right answer is obvious."""
    days = pd.date_range("2020-01-01", periods=4, freq="D")
    eA, eB = pd.Timestamp("2020-01-03"), pd.Timestamp("2020-02-03")
    panel = pd.DataFrame({eA: [20.0, 21.0, np.nan, np.nan],
                          eB: [22.0, 22.0, 23.0, 24.0]}, index=days)
    return days, eA, eB, panel


def test_roll_does_not_manufacture_pnl():
    """A slot-differencing backtest books the A-to-B price gap as P&L. This one must not."""
    days, eA, eB, panel = _toy()
    # hold -1 of A for the first two days, then -1 of B (the roll happens at the day-2 close)
    T = pd.DataFrame(0.0, index=days, columns=[eA, eB])
    T.loc[days[0], eA] = -1.0
    T.loc[days[1], eB] = -1.0
    T.loc[days[2], eB] = -1.0
    res = strat.run(panel, T)
    # day 1: short A from 20 to 21, lose 1 point on 20 of notional
    assert res.at[days[1], "pnl"] == pytest.approx(-1.0 * strat.MULT)
    assert res.at[days[1], "ret"] == pytest.approx(-1.0 / 20.0)
    # day 2: we held B (22 -> 23), so lose 1 point. A naive slot backtest would instead see the
    # "front" go 21 -> 23 and book -2, which is the bug this test exists to catch.
    assert res.at[days[2], "pnl"] == pytest.approx(-1.0 * strat.MULT)


def test_cost_is_charged_on_contracts_traded():
    days, eA, eB, panel = _toy()
    T = pd.DataFrame(0.0, index=days, columns=[eA, eB])
    T.loc[days[0], eA] = -1.0
    T.loc[days[1], eB] = -1.0
    T.loc[days[2], eB] = -1.0
    free = strat.run(panel, T, cost=0.0)
    paid = strat.run(panel, T, cost=0.01)
    # on the roll day we trade out of A and into B: two contracts
    assert paid.at[days[1], "traded"] == pytest.approx(2.0)
    assert paid.at[days[1], "cost"] == pytest.approx(2.0 * 0.01 * strat.MULT)
    assert paid.at[days[1], "pnl"] < free.at[days[1], "pnl"]


def test_return_uses_a_constant_capital_base_so_scaling_bites():
    """Halving the book must halve the return. It would not if we divided by deployed notional."""
    days, eA, eB, panel = _toy()
    T = pd.DataFrame(0.0, index=days, columns=[eA, eB])
    T.loc[days[0], eA] = -1.0
    T.loc[days[1], eB] = -1.0
    T.loc[days[2], eB] = -1.0
    full = strat.run(panel, T)["ret"]
    half = strat.run(panel, T, scale=pd.Series(0.5, index=days))["ret"]
    assert half.loc[days[1]] == pytest.approx(0.5 * full.loc[days[1]])
    off = strat.run(panel, T, scale=pd.Series(0.0, index=days))["ret"]
    assert off.abs().sum() == pytest.approx(0.0)


def test_ruin_is_flagged_and_compounded_drawdown_refuses_to_lie():
    r = pd.Series([0.01, -1.2, 0.01])
    assert stats.ruin_days(r) == 1
    assert np.isnan(stats.max_drawdown(r))          # undefined once equity goes negative
    assert stats.max_drawdown_add(r) < -1.0          # constant-notional stays meaningful


def test_sharpe_error_bars_shrink_with_sample_size():
    rng = np.random.default_rng(0)
    short = pd.Series(rng.normal(0.0004, 0.01, 300))
    long_ = pd.Series(rng.normal(0.0004, 0.01, 3000))
    assert stats.sharpe_se(short) > stats.sharpe_se(long_)
    assert stats.sharpe_se_nw(long_) > 0


def test_paired_diff_finds_no_difference_between_a_series_and_itself():
    rng = np.random.default_rng(1)
    r = pd.Series(rng.normal(0.0003, 0.01, 800),
                  index=pd.date_range("2020-01-01", periods=800, freq="B"))
    d = stats.paired_diff(r, r, n_boot=200)
    assert d["diff"] == pytest.approx(0.0, abs=1e-12)
    assert d["p"] > 0.5
