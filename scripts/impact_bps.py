"""Turn the execution-timing result into basis points under an impact model.

execution_value.py shows that trading in the forecast-calm third of windows cuts the realized
volatility traded through by ~29%. This script translates that into cost, honestly:

  1. Timing risk (model-free). Implementation-shortfall timing risk is proportional to the
     volatility traded through, so a 29% cut in that vol is a 29% cut in timing-risk cost. We
     report the volatility traded through in basis points, uniform vs calm, with the bps saved.

  2. Market impact (square-root law). Temporary impact per child order is ~ Y * sigma * sqrt(q/V):
     it scales with volatility sigma AND inversely with sqrt(volume V). Calm windows have lower
     sigma (good) but may also be THINNER (lower V), which offsets the benefit. We measure both
     and report the NET impact ratio calm/uniform = (sigma_calm/sigma_uni) * sqrt(V_uni/V_calm),
     per fold, with 2-SEM bands. Only if that ratio is below 1 does timing genuinely cut impact.

Absolute impact bps use an illustrative participation rate and Almgren coefficient (both args),
clearly labelled — the robust output is the RATIO, which is model-parameter-free.

    uv run python scripts/impact_bps.py --days 14 --participation 0.1
"""
from __future__ import annotations

import argparse
import glob
import os

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from ofv.arms import GBM_KW
from ofv.features import EPS, FLOW, HAR, STORE_DEFAULT, load_day

HZ = "rv_fwd_10s"
TICK_PTS = 0.25
Q = 1 / 3                # calmest third of the session


def band(x):
    x = np.asarray(x, dtype="float64")
    m = x.mean()
    sem = x.std(ddof=1) / np.sqrt(len(x)) if len(x) > 1 else float("nan")
    return m, m - 2 * sem, m + 2 * sem


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--store", default=STORE_DEFAULT)
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--cap", type=int, default=120_000)
    ap.add_argument("--participation", type=float, default=0.10,
                    help="child order size as a fraction of a typical 1s window volume")
    ap.add_argument("--almgren", type=float, default=1.0, help="impact coefficient Y (illustrative)")
    args = ap.parse_args()

    files = sorted(f for f in glob.glob(os.path.join(args.store, "*.parquet"))
                   if os.path.getsize(f) > 200 * 1024**2)[:args.days]
    days = [d for d in (load_day(f, cap=args.cap, keep_extra=["mid", "spread_ticks"]) for f in files)
            if d is not None]
    scale = 1e9 if np.median(days[0]["mid"]) > 1e6 else 1.0
    print(f"{len(days)} days, {len(days) - 1} folds, participation {args.participation:.0%}, "
          f"Almgren Y={args.almgren:g}")

    groups = ["uniform", "calm_HAR", "calm_flow"]
    volbps = {g: [] for g in groups}     # realized fwd vol traded through, bps
    V = {g: [] for g in groups}          # trade volume proxy (contracts/s)
    depth = {g: [] for g in groups}      # top-of-book size (contracts)
    for i in range(1, len(days)):
        tr = pd.concat(days[:i], ignore_index=True)
        te = days[i]
        ytr = tr[HZ].to_numpy()
        har = HistGradientBoostingRegressor(**GBM_KW).fit(tr[HAR].to_numpy(), ytr)
        flw = HistGradientBoostingRegressor(**GBM_KW).fit(tr[HAR + FLOW].to_numpy(), ytr)
        p_har = har.predict(te[HAR].to_numpy())
        p_flow = flw.predict(te[HAR + FLOW].to_numpy())

        vol_bps = (np.exp(te[HZ].to_numpy()) - EPS) * 1e4           # 10s RV in bps
        vol_contracts = te["trade_volume_1s"].to_numpy()
        tob = np.exp(te["log_bid_sz"].to_numpy()) + np.exp(te["log_ask_sz"].to_numpy())
        sel = {
            "uniform": np.ones(len(te), dtype=bool),
            "calm_HAR": p_har <= np.quantile(p_har, Q),
            "calm_flow": p_flow <= np.quantile(p_flow, Q),
        }
        for g in groups:
            m = sel[g]
            volbps[g].append(float(np.mean(vol_bps[m])))
            V[g].append(float(np.mean(vol_contracts[m])))
            depth[g].append(float(np.mean(tob[m])))

    def mean(d, g):
        return float(np.mean(d[g]))

    print(f"\n{'selection':>10} {'vol traded (bps)':>17} {'volume/s':>10} {'top-book':>10}")
    for g in groups:
        print(f"  {g:>8} {mean(volbps, g):>17.3f} {mean(V, g):>10.1f} {mean(depth, g):>10.1f}")

    # 1) timing risk: model-free, per fold
    uv = np.array(volbps["uniform"])
    print("\n--- timing risk (model-free): volatility traded through ---")
    for g in ("calm_HAR", "calm_flow"):
        gv = np.array(volbps[g])
        rel = band((gv / uv - 1) * 100)
        saved = band(uv - gv)
        print(f"  {g}: {rel[0]:+.1f}% [{rel[1]:+.1f}%, {rel[2]:+.1f}%]  "
              f"= {saved[0]:.3f} bps saved [{saved[1]:.3f}, {saved[2]:.3f}] per window")

    # 2) market impact: sigma falls in calm windows, but so does volume. The conclusion flips
    #    on execution style, so report both.
    print("\n--- market impact (square-root law), calm vs uniform ---")
    for g in ("calm_HAR", "calm_flow"):
        sig_ratio = np.array(volbps[g]) / uv                       # sigma_calm / sigma_uni
        v_ratio = np.array(V["uniform"]) / np.array(V[g])          # >1 if calm is thinner
        fixed = sig_ratio * np.sqrt(v_ratio)                       # fixed child size (q constant)
        pov = sig_ratio                                            # constant participation (q ~ V)
        f_, p_ = band(fixed), band(pov)
        thin = mean(V, "uniform") / mean(V, g)
        fv = "lower" if f_[2] < 1 else "higher" if f_[1] > 1 else "flat"
        pv = "lower" if p_[2] < 1 else "higher" if p_[1] > 1 else "flat"
        print(f"  {g}: calm windows are ~{thin:.1f}x thinner")
        print(f"    fixed child size : net impact x{f_[0]:.3f} [{f_[1]:.3f}, {f_[2]:.3f}]  ({fv}) "
              f"- thinness offsets the lower sigma")
        print(f"    constant partic. : net impact x{p_[0]:.3f} [{p_[1]:.3f}, {p_[2]:.3f}]  ({pv}) "
              f"- size scales with volume, so only sigma matters")

    # absolute illustrative impact under both styles (q = participation of a typical uniform window)
    q = args.participation * mean(V, "uniform")
    print(f"\n--- illustrative absolute impact bps (participation {args.participation:.0%}, "
          f"Y={args.almgren:g}) ---")
    print(f"{'selection':>10} {'fixed clip':>12} {'POV (const %)':>14}")
    for g in groups:
        fixed = args.almgren * mean(volbps, g) * np.sqrt(q / mean(V, g))
        pov = args.almgren * mean(volbps, g) * np.sqrt(args.participation)
        print(f"  {g:>8} {fixed:>12.3f} {pov:>14.3f}")
    print("\nRead: timing risk falls ~29% either way. Market impact falls with it ONLY if you size "
          "child orders to the (thinner) volume; dumping a fixed clip into calm windows raises "
          "impact. Caveats: 14 calm days, seconds horizon; V is a 1s trade-volume proxy, not full "
          "depth; impact params illustrative — the RATIO is the parameter-free result.")


if __name__ == "__main__":
    main()
