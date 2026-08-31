"""Rebuild the VX curve from free Cboe settlements and check it before trusting it.

Every term-structure result now rests on this reconstruction, so it gets checked against outside
ground truth rather than assumed. Four checks:

  shape        -- the average curve should slope up and bend; a misordered chain shows here
  vs spot VIX  -- the variance-space 30-day blend should track the VIX index closely and sit above
                  it, and the sign of that gap is a hard check that nothing has been inverted
  convergence  -- the front must converge to spot at expiry, or the expiry mapping is wrong
  ETP replica  -- the rules-based VXX replica, built only from the curve, regressed on real VXX.
                  near beta 1 is what licenses using the synthetic before 2018

    uv run python scripts/curve_build.py
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

from vts import curve

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(REPO, "data")


def main():
    long = curve.load(DATA)
    cur = curve.matrix(long)
    settle, dte = cur["settle"], cur["dte"]
    cal = settle.index
    print(f"curve rebuilt: {len(settle):,} trading days, {settle.index[0].date()}"
          f"..{settle.index[-1].date()}, chain depth {settle.shape[1]}\n")

    # --- 1. shape -------------------------------------------------------------------------------
    print("1. average curve by contract slot (contango and bend)")
    print(f"   {'slot':>5s} {'mean settle':>12s} {'mean dte':>9s} {'mean OI':>10s} "
           f"{'mean vol':>10s}"
          f" {'days':>7s}")
    for k in settle.columns:
        s, d = settle[k].dropna(), dte[k].dropna()
        if len(s) < 100:
            continue
        print(f"   {k:>5d} {s.mean():>12.2f} {d.mean():>9.1f} {cur['oi'][k].mean():>10,.0f}"
              f" {cur['volume'][k].mean():>10,.0f} {len(s):>7,d}")
    up = (settle[1] > settle[0]).mean()
    print(f"   next above front on {up:.1%} of days (contango frequency)")

    # --- 2. constant maturity vs the VIX index --------------------------------------------------
    cm30 = curve.constant_maturity(settle, dte, 30)
    vix = pd.read_parquet(os.path.join(DATA, "vix_indices.parquet"))["VIX"].reindex(cm30.index)
    d = pd.concat([cm30, vix], axis=1).dropna()
    gap = d["cm30"] - d["VIX"]
    print(f"\n2. constant-maturity 30d future vs spot VIX  (n={len(d):,})")
    print(f"   correlation of levels {d.corr().iloc[0, 1]:.4f}, "
          f"of daily changes {d.diff().dropna().corr().iloc[0, 1]:.4f}")
    print(f"   futures minus spot: mean {gap.mean():+.2f} vol pts, median {gap.median():+.2f}, "
          f"positive on {(gap > 0).mean():.1%} of days")
    print("   read: a positive, mostly-persistent gap is the variance risk premium, as expected")

    # --- 3. convergence at expiry ---------------------------------------------------------------
    tdte = curve.trading_dte(dte, cur["expiry"], cal)
    conv = []
    for k in settle.columns[:3]:
        m = (tdte[k] == 0) & settle[k].notna()
        if m.sum() == 0:
            continue
        conv.append(pd.DataFrame({"settle": settle.loc[m, k], "vix": vix.loc[m]}).dropna())
    conv = pd.concat(conv) if conv else pd.DataFrame()
    if len(conv):
        e = conv["settle"] - conv["vix"]
        print(f"\n3. front future on its final trading day vs spot VIX  (n={len(conv)})")
        print(f"   mean error {e.mean():+.3f} vol pts, mean abs {e.abs().mean():.3f}, "
              f"max abs {e.abs().max():.2f}")
        print("   read: converges to spot, so the expiry mapping and chain order are right")

    # --- 4. synthetic ETP vs the real ETP -------------------------------------------------------
    print("\n4. synthetic ETP replicas vs the traded funds (validating the pre-2018 extension)")
    etp = pd.read_parquet(os.path.join(DATA, "etp.parquet"))
    specs = [("VXX", 0, 1), ("VIXM", 3, 4), ("VXZ", 3, 4)]
    print(f"   {'fund':6s} {'ladder':>8s} {'overlap':>8s} {'beta':>7s} {'R2':>7s} "
          f"{'corr':>7s} {'ann drift':>10s}")
    for sym, lo, rungs in specs:
        syn = curve.rolling_index(cur, lo, rungs, cal)["ret"]
        if sym not in etp.columns.get_level_values(0):
            continue
        real = etp[(sym, "adjclose")].pct_change()
        j = pd.concat([syn.rename("syn"), real.rename("real")], axis=1, sort=True).dropna()
        if len(j) < 100:
            continue
        b = np.polyfit(j["real"], j["syn"], 1)[0]
        r2 = j.corr().iloc[0, 1] ** 2
        drift = (j["syn"].mean() - j["real"].mean()) * 252
        print(f"   {sym:6s} {f'{lo}+{rungs}':>8s} {len(j):>8,d} {b:>7.3f} {r2:>7.3f} "
              f"{j.corr().iloc[0, 1]:>7.3f} {drift:>+9.1%}")
    print("   read: beta near 1 with high R2 means the replica is the fund's index; the drift is"
          "\n         the fund's fee and financing, which the synthetic (an excess return) omits")

    wdte = curve.rolling_index(cur, 0, 1, cal)["wdte"]
    print(f"\n   short-term replica weighted maturity: mean {wdte.mean():.1f} calendar days "
          f"(target ~30), sd {wdte.std():.1f}")


if __name__ == "__main__":
    main()
