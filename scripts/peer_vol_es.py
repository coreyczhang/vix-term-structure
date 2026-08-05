"""Does a constant-maturity VIX level help forecast ES realized volatility over HAR?

Builds the 30-day constant-maturity VIX from the pulled VX futures (front and next by expiry,
blended in variance space per ofv.peer.constant_maturity_level), as-of aligns it to ES event
times (backward-looking, no lookahead), adds it to the HAR baseline, and benchmarks the gain
the same way as the ES-only work. Same model on both sides, walk-forward, 2-SEM bands.

The constant-maturity VIX future is a forward, monthly implied-vol measure, so it enters as a
slow regime/level signal, not a horizon-matched predictor of seconds-ahead realized vol.

    uv run python scripts/peer_vol_es.py --peer-dir peer_vx --days 14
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
from ofv.peer import constant_maturity_level

NS_PER_DAY = 86_400 * 1_000_000_000


def _to_ns(s: pd.Series) -> np.ndarray:
    """datetime column (tz-aware or naive) to int64 nanoseconds since epoch (UTC)."""
    dt = pd.to_datetime(s, utc=True).dt.tz_localize(None)   # wall-clock in UTC, tz dropped
    return dt.to_numpy().astype("datetime64[ns]").astype("int64")


def load_peer(peer_dir: str):
    """Return (expiry_by_id, bbo) for the outright VX futures: expiry ns per instrument, and a
    bbo frame with ts_ns, instrument_id, mid."""
    defs = pd.read_parquet(os.path.join(peer_dir, "vx_definition.parquet"),
                           columns=["instrument_id", "instrument_class", "expiration"])
    defs = defs[defs["instrument_class"] == "F"]                      # outright futures only
    defs = defs.dropna(subset=["expiration"]).drop_duplicates("instrument_id")
    expiry_by_id = dict(zip(defs["instrument_id"], _to_ns(defs["expiration"])))

    bbo = pd.read_parquet(os.path.join(peer_dir, "vx_bbo_1s.parquet"),
                          columns=["ts_event", "instrument_id", "bid_px_00", "ask_px_00"])
    bbo = bbo[bbo["instrument_id"].isin(expiry_by_id)]
    bbo = bbo[(bbo["bid_px_00"] > 0) & (bbo["ask_px_00"] > 0)].copy()
    bbo["ts_ns"] = _to_ns(bbo["ts_event"])
    bbo["mid"] = 0.5 * (bbo["bid_px_00"] + bbo["ask_px_00"])
    bbo = bbo.sort_values("ts_ns")
    return expiry_by_id, bbo[["ts_ns", "instrument_id", "mid"]]


def cm_vix_for(es_ts_ns: np.ndarray, expiry_by_id: dict, bbo: pd.DataFrame) -> np.ndarray:
    """30-day constant-maturity VIX at each ES event time, variance-space front/next blend."""
    ids = list(expiry_by_id)
    mids = np.full((len(es_ts_ns), len(ids)), np.nan)
    for k, iid in enumerate(ids):
        g = bbo[bbo["instrument_id"] == iid]
        if len(g):
            mids[:, k] = asof_align(es_ts_ns, g["ts_ns"].to_numpy(), g["mid"].to_numpy())
    exp = np.array([expiry_by_id[i] for i in ids], dtype="float64")
    dte = (exp[None, :] - es_ts_ns[:, None].astype("float64")) / NS_PER_DAY   # days to expiry

    bad = ~np.isfinite(mids) | (dte <= 0)          # expired or no quote yet
    d = np.where(bad, np.inf, dte)
    order = np.argsort(d, axis=1)
    front, nxt = order[:, 0], order[:, 1]
    rows = np.arange(len(es_ts_ns))
    f_mid, n_mid = mids[rows, front], mids[rows, nxt]
    f_dte, n_dte = d[rows, front], d[rows, nxt]
    ok = np.isfinite(f_mid) & np.isfinite(n_mid) & (n_dte < np.inf)
    cm = np.full(len(es_ts_ns), np.nan)
    cm[ok] = constant_maturity_level(f_mid[ok], n_mid[ok], f_dte[ok], n_dte[ok], target_days=30.0)
    return cm


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--store", default=STORE_DEFAULT)
    ap.add_argument("--peer-dir", default="peer_vx")
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--cap", type=int, default=120_000)
    args = ap.parse_args()

    expiry_by_id, bbo = load_peer(args.peer_dir)
    print(f"peer: {len(expiry_by_id)} VX contracts, {len(bbo):,} bbo rows")

    files = sorted(f for f in glob.glob(os.path.join(args.store, "*.parquet"))
                   if os.path.getsize(f) > 200 * 1024**2)[:args.days]
    days, dates = [], []
    for f in files:
        d = load_day(f, cap=args.cap, keep_extra=["ts_event_utc"])
        if d is None:
            continue
        ts = d["ts_event_utc"].to_numpy("int64")
        cm = cm_vix_for(ts, expiry_by_id, bbo)
        d["cm_vix"] = cm                                              # level
        d["cm_chg"] = cm - asof_align(ts - 60_000_000_000, ts, cm)    # causal ~60s change
        days.append(d)
        dates.append(os.path.basename(f).split("_")[1])
    cov = np.mean([d["cm_vix"].notna().mean() for d in days])
    print(f"{len(days)} days, cm_vix coverage {cov:.1%}")
    print("per-day cm_vix mean (shows the cross-day level shift):")
    print("  " + ", ".join(f"{dt}:{d['cm_vix'].mean():.1f}" for dt, d in zip(dates, days)))

    # three arms: HAR, HAR + the VIX level, HAR + the causal VIX change. level is expected to
    # hurt out of sample (cross-day extrapolation); change is the stationary alternative.
    feats = {"level": ["cm_vix"], "chg": ["cm_chg"]}
    horizons = list(FWD_H)
    acc = {h: {"har": [], "level": [], "chg": []} for h in horizons}
    for i in range(1, len(days)):
        tr = pd.concat(days[:i], ignore_index=True).dropna(subset=["cm_vix", "cm_chg"])
        te = days[i].dropna(subset=["cm_vix", "cm_chg"])
        for h in horizons:
            ytr, yte = tr[h].to_numpy(), te[h].to_numpy()
            ybar = ytr.mean()
            har = HistGradientBoostingRegressor(**GBM_KW).fit(tr[HAR].to_numpy(), ytr)
            rh = oos_r2(yte, har.predict(te[HAR].to_numpy()), ybar)
            acc[h]["har"].append(rh)
            for name, cols in feats.items():
                m = HistGradientBoostingRegressor(**GBM_KW).fit(tr[HAR + cols].to_numpy(), ytr)
                acc[h][name].append(oos_r2(yte, m.predict(te[HAR + cols].to_numpy()), ybar) - rh)

    print(f"\n{'horizon':>10} {'HAR R2':>8} {'level gain':>22} {'change gain':>22}")
    for h in horizons:
        row = f"  {h:>8} {np.mean(acc[h]['har']):>+8.3f}"
        for name in ("level", "chg"):
            g = np.array(acc[h][name])
            sem = g.std(ddof=1) / np.sqrt(len(g)) if len(g) > 1 else float("nan")
            row += f"  {g.mean():>+8.4f} [{g.mean()-2*sem:>+.3f},{g.mean()+2*sem:>+.3f}]"
        print(row)
    print("\nlevel = HAR + constant-maturity VIX level; change = HAR + its causal 60s change. If "
          "level hurts but change does not, the raw level was overfitting the cross-day regime.")


if __name__ == "__main__":
    main()
