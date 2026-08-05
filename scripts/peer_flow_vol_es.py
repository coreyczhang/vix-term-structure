"""Does VX front-month order flow help forecast ES realized volatility over HAR?

Uses the local front-month VIX futures top-of-book (VIX_bbo_1s = VX.n.0, already the front
contract). Builds stationary flow features - spread, book imbalance, top-of-book order count,
VX's own trailing move and realized vol, and quote-update intensity - as-of aligns them to ES
event times without lookahead, and benchmarks the same-model marginal R2 over HAR.

Unlike the constant-maturity level, these are stationary, so they do not carry the cross-day
level that made the raw level extrapolate and hurt out of sample.

    uv run python scripts/peer_flow_vol_es.py --days 14
"""
from __future__ import annotations

import argparse
import glob
import os

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from ofv.align import asof_align
from ofv.arms import GBM_KW, oos_r2
from ofv.features import FWD_H, HAR, STORE_DEFAULT, load_day

VIX_DIR = r"F:\data\databento\VIX_bbo_1s"
VXFLOW = ["vx_spread", "vx_imb", "vx_ct", "vx_ret_10s", "vx_rv_10s", "vx_upd_10s"]


def _ns(s):
    dt = pd.to_datetime(s, utc=True).dt.tz_localize(None)
    return dt.to_numpy().astype("datetime64[ns]").astype("int64")


def vx_features(vx: pd.DataFrame):
    """Return (ts_ns, {name: array}) of stationary VX front-month flow features."""
    vx = vx[(vx["bid_px_00"] > 0) & (vx["ask_px_00"] > 0)].sort_values("ts_event")
    ts = _ns(vx["ts_event"])
    bid, ask = vx["bid_px_00"].to_numpy(), vx["ask_px_00"].to_numpy()
    bsz, asz = vx["bid_sz_00"].to_numpy("float64"), vx["ask_sz_00"].to_numpy("float64")
    mid = 0.5 * (bid + ask)

    idx = pd.to_datetime(ts)
    s = pd.Series(mid, index=idx)
    logret = np.log(s / s.shift(1)).fillna(0.0)
    rv10 = np.sqrt((logret**2).rolling("10s").sum()).to_numpy()
    upd10 = pd.Series(1.0, index=idx).rolling("10s").sum().to_numpy()
    mid_10ago = asof_align(ts - 10_000_000_000, ts, mid)
    feats = {
        "vx_spread": ask - bid,
        "vx_imb": (bsz - asz) / (bsz + asz + 1e-9),
        "vx_ct": vx["bid_ct_00"].to_numpy("float64") + vx["ask_ct_00"].to_numpy("float64"),
        "vx_ret_10s": mid - mid_10ago,
        "vx_rv_10s": rv10,
        "vx_upd_10s": upd10,
    }
    return ts, feats


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--store", default=STORE_DEFAULT)
    ap.add_argument("--vix-dir", default=VIX_DIR)
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--cap", type=int, default=120_000)
    args = ap.parse_args()

    files = sorted(f for f in glob.glob(os.path.join(args.store, "*.parquet"))
                   if os.path.getsize(f) > 200 * 1024**2)[:args.days]
    days = []
    for f in files:
        d = load_day(f, cap=args.cap, keep_extra=["ts_event_utc"])
        if d is None:
            continue
        date = os.path.basename(f).split("_")[1].replace("-", "")
        vfile = os.path.join(args.vix_dir, f"{date}.parquet")
        if not os.path.exists(vfile):
            continue
        es_ts = d["ts_event_utc"].to_numpy("int64")
        vts, feats = vx_features(pd.read_parquet(vfile))
        for name, arr in feats.items():
            d[name] = asof_align(es_ts, vts, arr)
        days.append(d)
    cov = np.mean([d[VXFLOW].notna().all(axis=1).mean() for d in days])
    print(f"{len(days)} days, VX flow coverage {cov:.1%}")

    horizons = list(FWD_H)
    acc = {h: {"har": [], "gain": []} for h in horizons}
    for i in range(1, len(days)):
        tr = pd.concat(days[:i], ignore_index=True).dropna(subset=VXFLOW)
        te = days[i].dropna(subset=VXFLOW)
        for h in horizons:
            ytr, yte = tr[h].to_numpy(), te[h].to_numpy()
            ybar = ytr.mean()
            har = HistGradientBoostingRegressor(**GBM_KW).fit(tr[HAR].to_numpy(), ytr)
            vxf = HistGradientBoostingRegressor(**GBM_KW).fit(tr[HAR + VXFLOW].to_numpy(), ytr)
            rh = oos_r2(yte, har.predict(te[HAR].to_numpy()), ybar)
            rv = oos_r2(yte, vxf.predict(te[HAR + VXFLOW].to_numpy()), ybar)
            acc[h]["har"].append(rh)
            acc[h]["gain"].append(rv - rh)

    print(f"\n{'horizon':>10} {'HAR R2':>8} {'VX-flow gain':>13} {'2 SEM band':>18} verdict")
    for h in horizons:
        g = np.array(acc[h]["gain"])
        m = g.mean()
        sem = g.std(ddof=1) / np.sqrt(len(g)) if len(g) > 1 else float("nan")
        lo, hi = m - 2 * sem, m + 2 * sem
        verdict = "clears 0" if lo > 0 else ("hurts" if hi < 0 else "within noise")
        print(f"  {h:>8} {np.mean(acc[h]['har']):>+8.3f} {m:>+13.4f} [{lo:>+.4f}, {hi:>+.4f}] "
              f"{verdict}")
    print("\nVX-flow gain is the same-model marginal R2 of front-month VX order flow over HAR, "
          "stationary features only. Walk-forward, 2-SEM across folds.")


if __name__ == "__main__":
    main()
